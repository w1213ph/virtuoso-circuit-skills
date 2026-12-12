"""Measure sampled settling and separate even and odd common-mode errors."""
import math
from bisect import bisect_left
from itertools import chain


SETTLING_TIME_UNITS = {"s": 1, "ms": 1e3, "us": 1e6, "ns": 1e9, "ps": 1e12}


def sampled_settling(path, spec, unit):
    """Measure the last entry into the band from an ngspice wrdata transient."""
    trigger = spec.get("trigger")
    names = ["time", spec["signal"]]
    if trigger:
        names.append(trigger["column"])
    with path.open(encoding="ascii") as stream:
        header = stream.readline().split()
        if not header or header[0] != "time" or any(header.count(name) != 1 for name in names):
            raise ValueError("Expected distinct time, signal and trigger columns in the transient")
        indices = [header.index(name) for name in names]
        rows = []
        for line in stream:
            fields = line.split()
            if fields:
                if len(fields) != len(header):
                    raise ValueError("Incomplete transient row")
                rows.append(tuple(float(fields[i]) for i in indices))
    if len(rows) < 2 or not all(math.isfinite(value) for row in rows for value in row):
        raise ValueError("Expected at least two finite transient rows")
    times, values, *trigger_values = zip(*rows)
    start = spec.get("start_s")
    if trigger:
        level = trigger["threshold"]
        polarity = 1 if trigger["direction"] == "rising" else -1
        control = trigger_values[0]
        right = next((i for i, (a, b) in enumerate(zip(control, control[1:]), 1)
                      if polarity*(a-level) < 0 <= polarity*(b-level)), None)
        if right is None:
            raise ValueError("Transient does not contain the specified trigger crossing")
        left = right - 1
        start = times[left] + (times[right]-times[left]) * (level-control[left]) / (control[right]-control[left])
    stop = spec["stop_s"]
    detail = settling_window(times, values, spec["target"], spec["tolerance"], start, stop, spec["max_step_s"])
    elapsed = detail["permanent_entry_s"]
    return (None if elapsed is None else elapsed * SETTLING_TIME_UNITS[unit],
            {"start_s": start, "stop_s": stop, **detail})


def settling_window(times, values, target, tolerance, start, stop, max_sample_interval=None, *, deadline_s=None):
    """Return seconds relative to the edge, with optional sampled excursions after a relative deadline."""
    if (len(times)!=len(values) or len(times)<2 or not all(math.isfinite(n) for n in (start,stop,target,tolerance))
            or not start<stop or tolerance<=0 or not all(math.isfinite(n) for n in chain(times,values))
            or any(b<=a for a,b in zip(times,times[1:]))):
        raise ValueError("Expected finite, strictly ordered samples and a positive tolerance")
    # 1 fs accounts for rounding of Spectre time stamps at the ends of a requested window.
    if times[0]>start+1e-15 or times[-1]<stop-1e-15:
        raise ValueError("Waveform does not cover the requested observation window")
    window = [(max(0,t-start),abs(v-target)) for t,v in zip(times,values) if start-1e-15<=t<=stop+1e-15]
    if len(window)<2:
        raise ValueError("Too few samples in the observation window")
    if max_sample_interval is not None:
        if not math.isfinite(max_sample_interval) or max_sample_interval<=0:
            raise ValueError("Maximum sample interval must be finite and positive")
        stamps = [0]+[t for t,_ in window]+[stop-start]
        if any(b-a>max_sample_interval for a,b in zip(stamps,stamps[1:])):
            raise ValueError("Observation window contains a sampling gap")
    first = next((i for i,(_,error) in enumerate(window) if error<=tolerance),None)
    last_out = next((i for i in range(len(window)-1,-1,-1) if window[i][1]>tolerance),-1)
    exits = sum(a<=tolerance<b for (_,a),(_,b) in zip(window,window[1:]))
    result = dict(first_entry_s=None if first is None else window[first][0],
                  permanent_entry_s=None if last_out+1==len(window) else window[last_out+1][0],
                  exits_after_entry=exits,
                  max_error_after_first=None if first is None else max(error for _,error in window[first:]))
    if deadline_s is not None:
        if not math.isfinite(deadline_s) or not 0 < deadline_s < stop-start:
            raise ValueError("Deadline must be inside the observation window, relative to the edge")
        edge_time = start+deadline_s
        right = bisect_left(times,edge_time)
        if not 0 < right < len(times):
            raise ValueError("Samples must bracket the deadline")
        fraction = (edge_time-times[right-1])/(times[right]-times[right-1])
        signed = values[right-1]+fraction*(values[right]-values[right-1])-target
        tail = [(deadline_s,abs(signed))]
        tail.extend((elapsed,error) for elapsed,error in window if elapsed>deadline_s)
        peak_time, peak_error = max(tail,key=lambda sample:sample[1])
        result["deadline"] = dict(time_s=deadline_s, signed_error=signed, in_band=abs(signed)<=tolerance,
                                  exit_times_s=[t for (_,a),(t,b) in zip(tail,tail[1:]) if a<=tolerance<b],
                                  peak_time_s=peak_time, max_abs_error=peak_error)
    return result


def sampled_margin(times, values, target, tolerance, start, release, stop, max_interval):
    """Stable time before a receiving edge. Indices span a bounded waveform slice.

    A negative value means the final entry was late. None means that the signal
    never settled through the stop sample. A signal stable from the first sample
    has a lower bound on its lead time, not an extrapolated transition.
    """
    if len(times) != len(values) or not 0 <= start < release < stop < len(times):
        raise ValueError("The receiving edge must be bracketed by observed samples")
    lo, hi = times[start], times[stop]
    report = settling_window(times[start:stop+1], values[start:stop+1], target, tolerance,
                             lo, hi, max_interval, deadline_s=times[release]-lo)
    entry = report["permanent_entry_s"]
    return None if entry is None else times[release]-lo-entry


def rail_overlap(times, a, b, start, stop, active):
    """Return the strongest simultaneous level of two active-high requests and its time.

    A sampled peak is a lower bound. Inspect it even if the requests separate by capture.
    """
    if len(a) != len(times) or len(b) != len(times) or not 0 <= start < stop < len(times):
        raise ValueError("Both pulse rails must span the observed window")
    peak, at = -math.inf, start
    for i in range(start, stop+1):
        if (not all(map(math.isfinite, (times[i], a[i], b[i], active))) or
                (i > start and times[i] <= times[i-1])):
            raise ValueError("Expected finite synchronous samples on increasing time points")
        level = min(a[i], b[i])
        if level > peak:
            peak, at = level, i
    return dict(peak_V=peak, at_s=times[at], both_active=peak >= active)


def common_components(commands,errors):
    """Split common-mode error at symmetric commands into zero, odd and even terms."""
    if (len(commands)!=3 or len(errors)!=3 or not all(math.isfinite(v) for v in (*commands,*errors))
            or not commands[0]<0<commands[2] or abs(commands[1])>1e-9
            or not math.isclose(-commands[0],commands[2],rel_tol=1e-7,abs_tol=1e-12)):
        raise ValueError("Three equally spaced negative, zero and positive commands are required")
    minus,zero,plus=errors
    return dict(zero=zero,odd=(plus-minus)/2,even=(plus+minus)/2-zero)
