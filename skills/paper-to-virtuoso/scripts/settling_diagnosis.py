"""Measure sampled settling and separate even and odd common-mode errors."""
import math
from bisect import bisect_left
from itertools import chain


SETTLING_TIME_UNITS = {"s": 1, "ms": 1e3, "us": 1e6, "ns": 1e9, "ps": 1e12}


def drive_response(times_s, load_A, resistance_ohm, capacitance_F, *, initial_drop_V=0.):
    """Replay signed pin current into a Thevenin source with one shunt C.

    Positive current leaves the driver. Integrate piecewise linear current
    exactly on the original time grid, carrying state across frame boundaries.
    Positive drop means a low pin voltage. Current can change under a real
    load, so compare against a coupled simulation at the actual read times.
    """
    r, c = resistance_ohm, capacitance_F
    if (len(times_s) != len(load_A) or len(times_s) < 2 or min(r, c) < 0
            or not all(math.isfinite(x) for x in chain(times_s, load_A, (r, c, r*c, initial_drop_V)))
            or (not r*c and initial_drop_V)):
        raise ValueError("Check times, signed currents and the RC initial condition")
    drops = [initial_drop_V if r*c else r*load_A[0]]
    charge = [0.]
    for j in range(1, len(times_s)):
        dt = times_s[j]-times_s[j-1]
        if dt <= 0:
            raise ValueError("Expected strictly increasing times")
        a, b = load_A[j-1], load_A[j]
        charge.append(charge[-1]+dt*(a+b)*.5)
        if r*c:
            x = dt/(r*c)
            step = -math.expm1(-x)
            ramp = 1-step/x if x > 1e-4 else x*(.5+x*(-1/6+x/24))
            drops.append(drops[-1]+(r*a-drops[-1])*step+r*(b-a)*ramp)
        else:
            drops.append(r*b)
    return dict(drop_V=drops, charge_C=charge, source_A=max(0., max(load_A)),
                sink_A=max(0., -min(load_A)), tau_s=r*c)


def clock_load(times_s, load_A, period_s, harmonics, drop_V):
    """Measure the clock-coherent part of a signed load over complete periods.

    Use a uniform strobe including both endpoints. The phase origin is the
    first sample. Changing data leave sidebands outside this projection.
    Each impedance limit spends the entire peak voltage allowance on one
    line. Verify the combined response in time at the actual decision edges.
    """
    n = len(times_s)-1
    orders = list(harmonics)
    if (n < 2 or len(load_A) != n+1 or period_s <= 0 or drop_V <= 0 or not orders
            or not all(math.isfinite(x) for x in chain(times_s, load_A, (period_s, drop_V)))
            or any(type(k) is not int or k < 1 for k in orders) or len(set(orders)) != len(orders)):
        raise ValueError("Supply signed samples, positive period and budget, and distinct positive orders")
    span = times_s[-1]-times_s[0]
    cycles = round(span/period_s)
    dt = span/n
    if (cycles < 1 or not math.isclose(span, cycles*period_s, rel_tol=1e-8)
            or any(not math.isclose(times_s[j+1]-times_s[j], dt, rel_tol=1e-6) for j in range(n))
            or 2*max(orders)*cycles >= n):
        raise ValueError("Use a uniform, whole-period record and stay below Nyquist")
    # Trapezoid endpoint weights. Preserve sign and phase for complex Z(f).
    samples = [(load_A[0]+load_A[-1])/2, *load_A[1:-1]]
    mean = math.fsum(samples)/n
    rms = math.sqrt((math.fsum(x*x for x in load_A[1:-1]) + (load_A[0]**2+load_A[-1]**2)/2)/n)
    tones = []
    for k in orders:
        step = math.tau*k*cycles/n
        x = 2*math.fsum(a*math.cos(step*j) for j, a in enumerate(samples))/n
        y = -2*math.fsum(a*math.sin(step*j) for j, a in enumerate(samples))/n
        peak = math.hypot(x, y)
        tones.append(dict(order=k, frequency_Hz=k/period_s, real_A=x, imag_A=y, peak_A=peak,
                          single_tone_ohm=drop_V/peak if peak > 1e-12*rms else None))
    return dict(periods=cycles, mean_A=mean, rms_A=rms, tones=tones)


def plate_residue(weights, measured, targets):
    """Project every driven plate's settling error onto one floating node.

    Use voltage weights from capacitive_tree, including fixed plates. Take
    every voltage at the same instant. For a balanced pair, differential
    measurements and targets project directly onto the differential output.
    """
    if not weights or set(weights) != set(measured) or set(weights) != set(targets):
        raise ValueError("Include each plate exactly once, including the unswitched ones")
    if (any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v)
            for table in (weights, measured, targets) for v in table.values())
            or min(weights.values()) < 0 or not math.isclose(math.fsum(weights.values()), 1., abs_tol=1e-9)):
        raise ValueError("Need finite plate voltages and nonnegative weights summing to one")
    contributions = {k: w*(measured[k]-targets[k]) for k, w in weights.items()}
    return dict(projected_V=math.fsum(contributions.values()), contributions_V=contributions)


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


def differential_step(low, high, reference):
    """Residual of a complementary step from (ref, ref) to (0, ref).

    Order by the commanded transition, even if the measured rails cross.
    A missing step gives +1, an overshoot a negative residual. Both rails
    dropping to zero gives +1 even when the selected side looks settled.
    """
    if not all(map(math.isfinite, (low, high, reference))) or reference <= 0:
        raise ValueError("Expected two finite samples and a positive step")
    return dict(missing_fraction=(low+(reference-high))/reference,
                common_error_V=(low+high-reference)/2)


def common_components(commands,errors):
    """Split common-mode error at symmetric commands into zero, odd and even terms."""
    if (len(commands)!=3 or len(errors)!=3 or not all(math.isfinite(v) for v in (*commands,*errors))
            or not commands[0]<0<commands[2] or abs(commands[1])>1e-9
            or not math.isclose(-commands[0],commands[2],rel_tol=1e-7,abs_tol=1e-12)):
        raise ValueError("Three equally spaced negative, zero and positive commands are required")
    minus,zero,plus=errors
    return dict(zero=zero,odd=(plus-minus)/2,even=(plus+minus)/2-zero)
