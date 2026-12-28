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


def settling_window(times, values, target, tolerance, start, stop, max_sample_interval=None, *,
                    deadline_s=None, direction=None, initial=None):
    """Return times relative to the edge. A rising/falling direction adds a one-sided
    peak in signal units over the whole window, even when the band was skipped.
    Supply a measured pre-step level to capture motion opposite the command."""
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
    if initial is not None and direction is None:
        raise ValueError("Reverse excursion requires the commanded direction")
    if direction is not None:
        if direction not in ("rising", "falling"):
            raise ValueError("Specify the commanded direction as rising or falling")
        sign = 1 if direction == "rising" else -1
        def excursion(key, level, polarity):
            peak, at = max(((polarity*(v-level), max(0., t-start)) for t,v in zip(times,values)
                            if start-1e-15 <= t <= stop+1e-15), key=lambda item: item[0])
            result[key] = max(0., peak)
            result[key+"_time_s"] = at if peak > 0 else None
        excursion("overshoot", target, sign)
        if initial is not None:
            if not math.isfinite(initial) or sign*(target-initial) <= 0:
                raise ValueError("Initial level and target must agree with the commanded direction")
            excursion("reverse_excursion", initial, -sign)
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



def power_cycles(times, supply, response, *, rail, target, tolerance, deadline_s,
                 max_sample_interval, rail_tolerance, cycles, injection=None):
    """Measure each complete supply plateau against an independent loaded target.

    Use absolute tolerances, and specify the expected count so a missing restart
    cannot disappear. Report the pre-rise residual separately from settling.
    A plateau ends at the first departure from the specified supply band.
    """
    if (type(cycles) is not int or cycles < 1 or
            not 0 < rail_tolerance < rail/2 or not math.isfinite(rail) or
            not math.isfinite(deadline_s) or deadline_s <= 0 or
            not math.isfinite(max_sample_interval) or max_sample_interval <= 0):
        raise ValueError("Specify the supply, plateau count, deadline and sampling bound")
    columns = [times, supply, response] + ([] if injection is None else [injection])
    if (not len(times) or any(len(c) != len(times) or not all(map(math.isfinite, c)) for c in columns)
            or any(not 0 < b-a <= max_sample_interval for a,b in zip(times,times[1:]))):
        raise ValueError("Expected aligned finite traces with bounded sample spacing")
    results = []
    off = None
    i = 0
    while i < len(times):
        if abs(supply[i]) <= rail_tolerance:
            off = i
        if abs(supply[i]-rail) > rail_tolerance:
            i += 1
            continue
        if off is None:
            raise ValueError("Missing measured supply-off interval before rise")
        first = i
        while i < len(times) and abs(supply[i]-rail) <= rail_tolerance:
            i += 1
        start, stop = times[first], times[i-1]
        result = settling_window(times[first:i], response[first:i], target, tolerance,
                                 start, stop, max_sample_interval, deadline_s=deadline_s)
        result.update(rail_time_s=start, end_time_s=stop, pre_rise=response[off],
                      peak=max(response[off:i]), minimum=min(response[off:i]),
                      final=response[i-1], target=target)
        if injection is not None:
            tail = bisect_left(times, start+deadline_s, first, i)
            result.update(peak_injection_A=max(map(abs, injection[off:i])),
                          residual_injection_A=max(map(abs, injection[tail:i])))
        results.append(result)
        off = None
    if len(results) != cycles:
        raise ValueError("Expected {} powered plateaus, measured {}".format(cycles, len(results)))
    return results

def enabled_periods(times, signal, enable, *, threshold, enable_threshold,
                    max_interval, tail_cycles=3, disable_guard=0.):
    """Preserve first-cycle and quiet-window evidence for active-high bursts.

    Inputs are seconds and volts on a common time grid, starting disabled.
    Tail statistics use the last N complete rise-to-rise periods per burst.
    The trace may end enabled. A partial pulse at shutdown is reported apart.
    A quiet window is measured only after the specified turn-off guard.
    """
    if (len(times) < 4 or len(signal) != len(times) or len(enable) != len(times)
            or type(tail_cycles) is not int or tail_cycles < 1
            or not all(map(math.isfinite, chain(times, signal, enable,
                       [threshold, enable_threshold, max_interval, disable_guard])))
            or disable_guard < 0 or max_interval <= 0 or enable[0] >= enable_threshold
            or any(not 0 < times[i]-times[i-1] <= max_interval*(1+1e-9)
                   for i in range(1, len(times)))):
        raise ValueError("Need aligned, finite, sufficiently sampled traces starting disabled")

    def events(values, level):
        for i in range(1, len(times)):
            a, b = values[i-1], values[i]
            if (a < level) != (b < level):
                yield times[i-1]+(times[i]-times[i-1])*(level-a)/(b-a), b > a

    gates = [t for t, _ in events(enable, enable_threshold)]
    if not gates:
        raise ValueError("No enable edge")
    rises, falls = [], []
    for t, up in events(signal, threshold):
        (rises if up else falls).append(t)
    bursts, quiet = [], []
    for j, start in enumerate([times[0]] + gates):
        end = gates[j] if j < len(gates) else times[-1]
        if j % 2 == 0:
            a = start + (disable_guard if j else 0.)
            if a >= end:
                raise ValueError("Insufficient off-time after turn-off guard")
            first, last = bisect_left(times, a), bisect_left(times, end)
            if first >= last:
                raise ValueError("No quiet samples")
            high = ((signal[0] >= threshold) + bisect_left(rises, a)
                    - bisect_left(falls, a))
            count = bisect_left(rises, end)-bisect_left(rises, a)
            quiet.append(dict(start_s=a, end_s=end, rises=count,
                              high_seen=bool(high or count or max(signal[first:last]) >= threshold)))
            continue
        r = rises[bisect_left(rises, start):bisect_left(rises, end)]
        if len(r) <= tail_cycles:
            raise ValueError("Too few complete periods in enabled burst {}".format(len(bursts)+1))
        periods = [b-a for a,b in zip(r,r[1:])]
        tail = sum(periods[-tail_cycles:])/tail_cycles
        duty = [(falls[bisect_left(falls,a)]-a)/p for a,p in zip(r,periods)]
        bursts.append(dict(start_s=start, end_s=end, latency_s=r[0]-start,
                           periods_s=periods, duty=duty, first_s=periods[0],
                           tail_s=tail, first_error=periods[0]/tail-1,
                           tail_frequency_Hz=1/tail, open_high=bisect_left(falls,end)==bisect_left(falls,r[-1])))
    return dict(bursts=bursts, quiet=quiet)

def phase_averages(times, a, b, traces, *, threshold, cycles, max_interval, trim=.25):
    """Measure the last complete nonoverlapping A/B periods, on measured edges.

    Phase means exclude trim on each side of each high pulse. The whole-cycle
    mean includes the edges and dead time. Odd and even use equal weights.
    """
    if (len(times)<5 or not traces or type(cycles) is not int or cycles<1
            or not 0<=trim<.5 or not math.isfinite(threshold)
            or not math.isfinite(max_interval) or max_interval<=0
            or any(len(v)!=len(times) or not all(map(math.isfinite,v))
                   for v in (times,a,b,*traces.values()))
            or any(not 0<times[i]-times[i-1]<=max_interval*(1+1e-9)
                   for i in range(1,len(times)))):
        raise ValueError("Need aligned finite traces and a resolved clock")

    def crossings(values,name):
        for i in range(1,len(times)):
            v,w=values[i-1],values[i]
            if (v<threshold)!=(w<threshold):
                yield (times[i-1]+(times[i]-times[i-1])*(threshold-v)/(w-v),
                       name+("+" if w>v else "-"))

    events=sorted(chain(crossings(a,"A"),crossings(b,"B")))
    starts=[i for i,(_,kind) in enumerate(events) if kind=="A+"]
    if len(starts)<=cycles:
        raise ValueError("Too few complete phase pairs")
    rows=[]
    for i in starts[-cycles-1:-1]:
        block=events[i:i+5]
        if [kind for t,kind in block]!=["A+","A-","B+","B-","A+"]:
            raise ValueError("Missing phase, overlap or extra edge in period")
        x,u,y,v,z=[t for t,_ in block]
        if not x<u<y<v<z:
            raise ValueError("Need distinct, ordered phase transitions")
        rows.append((x,u,y,v,z))

    def integrate(signal,lo,hi):
        i,j=bisect_left(times,lo),bisect_left(times,hi)
        if i==j:
            raise ValueError("No samples inside phase window")
        def at(t,k):
            if not k:return signal[0]
            r=(t-times[k-1])/(times[k]-times[k-1])
            return signal[k-1]+r*(signal[k]-signal[k-1])
        total=0.
        left,value=lo,at(lo,i)
        for k in range(i,j):
            total+=(value+signal[k])*(times[k]-left)
            left,value=times[k],signal[k]
        return (total+(value+at(hi,j))*(hi-left))*.5

    def portion(signal,offset):
        area,width=0.,0.
        for row in rows:
            lo,hi=row[offset:offset+2]
            pad=(hi-lo)*trim
            area+=integrate(signal,lo+pad,hi-pad)
            width+=hi-lo-2*pad
        return area/width

    first,last=rows[0][0],rows[-1][-1]
    values={}
    for name,signal in traces.items():
        p,n=portion(signal,0),portion(signal,2)
        values[name]=dict(a=p,b=n,odd=(p-n)*.5,even=(p+n)*.5,
                          mean=integrate(signal,first,last)/(last-first))
    return dict(start_s=first,end_s=last,period_s=(last-first)/cycles,
                active_a_s=sum(u-x for x,u,y,v,z in rows)/cycles,
                active_b_s=sum(v-y for x,u,y,v,z in rows)/cycles,
                dead_s=[t for x,u,y,v,z in rows for t in (y-u,z-v)],values=values)

def step_transfer(before, read, *, reference, min_step):
    """Signed two-instant transfer for a level-shifting or AC-coupled path.

    Each tuple contains measured (drive, input pin, output) in volts at one
    instant. Use a pre-step baseline and the actual read time. A silent
    input pin leaves local gain undefined, even if the output moves.
    """
    if (len(before) != 3 or len(read) != 3 or
            not all(math.isfinite(v) for v in (*before, *read, reference, min_step))
            or min_step <= 0):
        raise ValueError("Expected finite port triples and positive step floor")
    drive, pin, out = (b-a for a, b in zip(before, read))
    if abs(drive) < min_step:
        raise ValueError("Insufficient measured drive between baseline and read")
    return dict(offset_V=before[2]-reference, drive_V=drive, pin_V=pin, output_V=out,
                source_fraction=pin/drive, pin_gain=out/pin if abs(pin)>=min_step else None,
                transfer=out/drive)


def _track_window(times, drive, pin, held, clock, threshold, guard_s, read_s,
                  stop_s, max_interval, complement):
    traces = [drive, pin, held, clock]
    if complement is not None:
        traces.append(complement)
    if (len(times)<4 or any(len(v)!=len(times) for v in traces)
            or not all(map(math.isfinite,chain(times,*traces,
                    (threshold,guard_s,read_s,max_interval))))
            or min(read_s,guard_s,max_interval)<=0
            or (stop_s is not None and (not math.isfinite(stop_s) or stop_s<=read_s))
            or any(not 0 < b-a <= max_interval+1e-15 for a,b in zip(times,times[1:]))):
        raise ValueError("Check synchronous waveforms, sampling gaps and hold timing")

    def edges(values, active_high):
        state = [v>=threshold if active_high else v<threshold for v in values]
        if state[0] or state[-1]:
            raise ValueError("Clock pulse needs an inactive sample on both sides")
        events = [times[i]+(threshold-values[i])*(times[i+1]-times[i])/(values[i+1]-values[i])
                  for i in range(len(times)-1) if state[i]!=state[i+1]]
        if len(events)!=2:
            raise ValueError("Expected exactly one clock pulse per measurement window")
        return events

    def at(values, stamp):
        if stamp < times[0]-1e-15 or stamp > times[-1]+1e-15:
            raise ValueError("Missing observation time")
        i = min(len(times)-1,max(1,bisect_left(times,stamp)))
        t = (stamp-times[i-1])/(times[i]-times[i-1])
        return values[i-1]+max(0.,min(t,1.))*(values[i]-values[i-1])

    begin, end = edges(clock,True)
    before, read = end-guard_s, end+read_s
    stop = times[-1] if stop_s is None else end+stop_s
    track = begin
    if complement is not None:
        opened, closed = edges(complement,False)
        track = max(track,opened)
        if closed >= read or closed <= before:
            raise ValueError("Complementary gate does not bracket the planned release")
    if before <= track or stop <= read or stop > times[-1]+1e-15:
        raise ValueError("Incomplete track or hold window")
    return track, before, end, read, stop, at


def sampled_transfer(times, reference, pin, held, clock, *, threshold, guard_s,
                     read_s, stop_s, max_interval, complement=None):
    """Compare a changing signal with a synchronized unswitched reference.

    Use matching loads and the same drive. Each trace can be single-ended,
    differential or common-mode. The reference at the falling threshold
    is the target, without a fitted delay. Pin disturbance + tracking error
    + edge change - reference motion equals the signed read error.
    This measures the full interface, not physical charge injection alone.
    """
    track, before, end, read, stop, at = _track_window(
        times, reference, pin, held, clock, threshold, guard_s, read_s,
        stop_s, max_interval, complement)
    base, target = at(reference, before), at(reference, end)
    vin, pre, final = at(pin, before), at(held, before), at(held, read)
    tail = [at(held, stop)] + [v for t,v in zip(times,held) if read < t < stop]
    return dict(track_start_s=track, release_s=end, read_time_s=read,
                target_V=target, read_V=final, pin_disturbance_V=vin-base,
                tracking_error_V=pre-vin, edge_change_V=final-pre,
                reference_motion_V=target-base, read_error_V=final-target,
                hold_drift_V=max(abs(v-final) for v in tail))


def track_hold(times, drive, pin, held, clock, *, threshold, guard_s, read_s, stop_s,
               max_interval, tolerance, complement=None, target=None):
    """One active-high pulse with a flat source plateau and a complete hold window.

    Times in seconds, voltages in volts. Use one slice per acquisition.
    The falling threshold is a repeatable timing reference, not a physical
    aperture estimate. Edge change includes residual tracking and feedthrough.
    read_s and stop_s are relative to that edge. Use None for the end of the slice.
    """
    if not math.isfinite(tolerance) or tolerance <= 0:
        raise ValueError("Expected a positive acquisition tolerance")
    track, before, end, read, stop, at = _track_window(
        times, drive, pin, held, clock, threshold, guard_s, read_s,
        stop_s, max_interval, complement)
    ref = at(drive,before) if target is None else target
    if (not math.isfinite(ref) or any(abs(v-ref)>tolerance for t,v in zip(times,drive)
                                      if track<=t<=end) or abs(at(drive,end)-ref)>tolerance):
        raise ValueError("Expected a stable commanded level during acquisition")
    # Same 1 fs timestamp rounding allowance as the grid check above.
    timing = settling_window(times,held,ref,tolerance,track,before,max_interval+1e-15)
    pre, vin, final = at(held,before),at(pin,before),at(held,read)
    src = at(drive,before)
    tail = [final, at(held,stop)]+[v for t,v in zip(times,held) if read<t<stop]
    return dict(track_start_s=track, release_s=end, read_time_s=read, target_V=ref,
                source_error_V=src-ref, pin_drop_V=vin-src, tracking_error_V=pre-vin,
                pre_error_V=pre-ref, edge_change_V=final-pre, read_error_V=final-ref,
                hold_drift_V=max(abs(v-final) for v in tail),
                worst_hold_error_V=max(abs(v-ref) for v in tail),
                acquisition_s=timing["permanent_entry_s"])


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


def paired_settling(times, plus, minus, *, mode, target, quiet_target, tolerance,
                    start, stop, max_sample_interval, direction, initial=None):
    """Settle one output mode and retain disturbance in the other.

    Use absolute targets in the same units as the outputs. Differential is
    the positive output less the negative output, common is the half sum. The quiet target is independent
    of the observed plateau, so a shifted operating point remains visible.
    """
    if (len(times)!=len(plus) or len(times)!=len(minus) or mode not in ("dm","cm")
            or not math.isfinite(quiet_target)):
        raise ValueError("Supply simultaneous outputs, a quiet reference and dm or cm")
    dm = [p-n for p,n in zip(plus,minus)]
    cm = [(p+n)/2 for p,n in zip(plus,minus)]
    active, quiet = (dm,cm) if mode=="dm" else (cm,dm)
    if not all(math.isfinite(q) for q in quiet):
        raise ValueError("Nonfinite quiet output")
    result = settling_window(times,active,target,tolerance,start,stop,max_sample_interval,
                             direction=direction,initial=initial)
    signed, at = max(((q-quiet_target,t) for t,q in zip(times,quiet)
                      if start-1e-15<=t<=stop+1e-15),key=lambda pair:abs(pair[0]))
    result.update(quiet_peak=abs(signed),quiet_error=signed,quiet_peak_s=max(0.,at-start))
    return result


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
