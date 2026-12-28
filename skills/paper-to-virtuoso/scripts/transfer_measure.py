"""Low-pass transfer referred to the applied drive, with separate fixture evidence."""
import math


def lowpass(frequency_Hz, response, drive, *, passband_Hz=None, stopband_Hz=None):
    """Divide complex port differences by measured drive before measuring gain or bandwidth.

    Use the first point as the low-frequency reference. All downward half-power
    crossings are returned. No crossing means the bandwidth was not resolved.
    Optional edges interpolate relative dB on log frequency. Passband
    includes the first sample through its edge. A stopband point says
    nothing about rejection elsewhere. Resolve narrow features separately.
    """
    if len(frequency_Hz) != len(response) or len(response) != len(drive) or len(drive) < 2:
        raise ValueError("Supply a common frequency grid and complete input and output phasors")
    if (not all(math.isfinite(f) and f > 0 for f in frequency_Hz)
            or any(b <= a for a,b in zip(frequency_Hz,frequency_Hz[1:]))):
        raise ValueError("Expected positive, strictly increasing frequencies")
    ratios = []
    for v,u in zip(response, drive):
        if not math.isfinite(abs(v)) or not math.isfinite(abs(u)) or not abs(u):
            raise ValueError("Undefined transfer at a missing, zero or nonfinite drive")
        h = v/u
        if not math.isfinite(abs(h)):
            raise ValueError("Nonfinite transfer")
        ratios.append(h)
    mags = list(map(abs, ratios))
    if not mags[0]:
        raise ValueError("A low-pass reference requires nonzero initial gain")
    threshold = mags[0]/math.sqrt(2)
    crossings = []
    for i,(a,b) in enumerate(zip(mags,mags[1:])):
        if a > threshold >= b:
            t = (a-threshold)/(a-b)
            f0, f1 = frequency_Hz[i:i+2]
            crossings.append(f0*(f1/f0)**t)
    peak = max(range(len(mags)), key=mags.__getitem__)
    result = dict(reference_Hz=frequency_Hz[0], real=ratios[0].real, imag=ratios[0].imag,
                peak_dB=20*math.log10(mags[peak]/mags[0]), peak_Hz=frequency_Hz[peak],
                falling_half_power_Hz=crossings)
    if passband_Hz is not None or stopband_Hz is not None:
        if passband_Hz is not None and stopband_Hz is not None and passband_Hz >= stopband_Hz:
            raise ValueError("Stopband point must follow passband")
        def relative_db(i):
            if not mags[i]:
                raise ValueError("Cannot interpolate dB through a zero. Refine the sweep")
            return 20 * (math.log10(mags[i]) - math.log10(mags[0]))

        def at(edge):
            if not frequency_Hz[0] <= edge <= frequency_Hz[-1]:
                raise ValueError("Sweep must cover the requested band edge")
            i = next(k for k, f in enumerate(frequency_Hz) if f >= edge)
            if frequency_Hz[i] == edge:
                return relative_db(i)
            lo, hi = frequency_Hz[i-1:i+1]
            t = math.log(edge / lo) / math.log(hi / lo)
            return (1-t)*relative_db(i-1) + t*relative_db(i)

        if passband_Hz is not None:
            end = at(passband_Hz)
            result.update(passband_Hz=passband_Hz, passband_end_dB=end,
                          passband_max_abs_dB=max([abs(end)] + [abs(relative_db(i))
                              for i, f in enumerate(frequency_Hz) if f < passband_Hz]))
        if stopband_Hz is not None:
            result.update(stopband_Hz=stopband_Hz, stopband_point_dB=at(stopband_Hz))
    return result


def paired_transfer(drive_a, output_a, drive_b, output_b):
    """Resolve small-signal gain from two independent AC trials at one frequency.

    Each pair is (plus, minus), including phase. Keep bias, hardware and
    terminations identical. The two rows map differential and common drive
    to differential and common response, using full difference and half sum.
    A single mixed trial cannot separate conversion from differential gain.
    """
    def modes(pair):
        p,n = pair
        if not all(math.isfinite(abs(x)) for x in (p,n)):
            raise ValueError("Expected finite phasors on both sides")
        return p-n, (p+n)/2

    da,ca = modes(drive_a)
    db,cb = modes(drive_b)
    det = da*cb-db*ca
    scale = math.hypot(abs(da),abs(ca))*math.hypot(abs(db),abs(cb))
    if not math.isfinite(scale) or abs(det) <= 1e-9*scale:
        raise ValueError("Need independent AC drives, e.g. one-sided and common")
    def row(a,b):
        return ((a*cb-b*ca)/det, (da*b-db*a)/det)
    return tuple(row(a,b) for a,b in zip(modes(output_a),modes(output_b)))


def current_planes(frequency_Hz, response, source, pin, *, bypass, rtol=1e-4, atol=0.0):
    """Compare the system and pin transfers on a common phasor grid.

    Use consistent current units and directions: source = pin + bypass.
    Obtain bypass independently from branch currents or the fixture's
    admittance and measured voltage. Keep phase, including probe polarity.
    The two results answer different specifications. Neither substitutes
    for the other, even if their low-frequency gains agree.
    """
    if (len(bypass) != len(frequency_Hz) or not all(math.isfinite(v) and v >= 0
                                                   for v in (rtol, atol))):
        raise ValueError("Check bypass grid and current tolerances")
    system = lowpass(frequency_Hz, response, source)
    device = lowpass(frequency_Hz, response, pin)
    errors = []
    for f, s, p, b in zip(frequency_Hz, source, pin, bypass):
        residual = abs(s - p - b)
        if not math.isfinite(residual) or residual > atol + rtol * max(abs(s), abs(p), abs(b)):
            raise ValueError(f"Current balance failed at {f:g} Hz. Check signs, units and branches")
        errors.append(residual)
    ratio = pin[0] / source[0]
    return dict(system=system, device=device, max_current_error=max(errors),
                pin_over_source_at_reference=dict(real=ratio.real, imag=ratio.imag))


def refer_gain(output_change, actual_drive, report_divisor):
    """Explain how much of a gain error comes from the denominator alone.

    Use the same output and units for the two calculations. A corrected
    denominator cannot compensate for a physically incorrect applied waveform.
    """
    if (not all(math.isfinite(v) for v in (output_change,actual_drive,report_divisor))
            or actual_drive == 0 or report_divisor == 0):
        raise ValueError("Expected a finite change, nonzero drive and nonzero divisor")
    return dict(reported=output_change/report_divisor, at_port=output_change/actual_drive,
                scale=actual_drive/report_divisor)

def sampled_loop(rows, *, sign=1, expected_range=None, max_step_decades=None):
    """Resolve a return-ratio sweep of (Hz, real, imag) from its low-frequency branch.

    A single lag crossing can have a negative signed margin. Positive phase
    at crossover or another full turn needs loop review before acceptance.
    """
    if sign not in (-1,1) or isinstance(sign,bool):
        raise ValueError("Specify return sign +1 or -1")
    if max_step_decades is not None and not (math.isfinite(max_step_decades) and max_step_decades>0):
        raise ValueError("Specify positive frequency spacing")
    frequencies, log_frequencies, gains, phases = [], [], [], []
    max_spacing = 0.0
    ambiguous_phase = False
    for frequency, real, imag in rows:
        if not math.isfinite(frequency) or frequency <= 0 or (frequencies and frequency <= frequencies[-1]):
            raise ValueError("Return-ratio frequencies must be positive and strictly increasing")
        magnitude = math.hypot(real, imag)
        if not math.isfinite(magnitude) or magnitude == 0:
            raise ValueError(f"Return-ratio phase is undefined at {frequency:g} Hz")
        log_frequency = math.log10(frequency)
        phase = math.degrees(math.atan2(sign * imag, sign * real))
        if phases:
            max_spacing = max(max_spacing, log_frequency - log_frequencies[-1])
            phase += 360 * round((phases[-1] - phase) / 360)
            ambiguous_phase |= math.isclose(abs(phase - phases[-1]), 180, abs_tol=1e-8, rel_tol=0)
        frequencies.append(frequency)
        log_frequencies.append(log_frequency)
        gains.append(20 * math.log10(magnitude))
        phases.append(phase)

    if len(frequencies)<2:
        raise ValueError("Need at least two return-ratio samples")
    low, high = expected_range if expected_range is not None else (frequencies[0],frequencies[-1])
    if (not math.isclose(frequencies[0], low, rel_tol=1e-6)
            or not math.isclose(frequencies[-1], high, rel_tol=1e-6)):
        raise ValueError(f"Return-ratio sweep must cover {low:g} to {high:g} Hz")
    if max_step_decades is not None and max_spacing > max_step_decades * (1 + 1e-6):
        raise ValueError(f"Return-ratio frequency spacing is too large ({max_spacing:.6g} decades)")

    crossings, contacts = [], []
    for index, (left, right) in enumerate(zip(gains, gains[1:])):
        if right == 0:
            after = gains[index + 2] if index + 2 < len(gains) else 0
            if left * after >= 0:
                contacts.append(frequencies[index + 1])
                continue
            fraction = 1.0
        elif left == 0 or (left > 0) == (right > 0):
            continue
        else:
            fraction = left / (left - right)
        # Log interpolation in the original PSF replay arithmetic order. Avoid
        # round-tripping both endpoints through log10 before exponentiation.
        f0, f1 = frequencies[index:index+2]
        ratio = f1 / f0
        if fraction == 1.0:
            frequency = f1
        elif math.isfinite(ratio):
            frequency = f0 * ratio**fraction
        else:
            frequency = 10 ** (log_frequencies[index] + fraction * (log_frequencies[index + 1] - log_frequencies[index]))
        delta = fraction * (phases[index + 1] - phases[index])
        phase = phases[index] + delta
        margin = (180 + phases[index]) + delta
        crossings.append({"frequency_Hz": frequency, "phase_deg": phase, "phase_margin_deg": margin,
                          "direction": "down" if left > 0 else "up"})

    problems = []
    if abs(phases[0]) >= 90:
        problems.append("Low-frequency phase is inconsistent with the declared probe sign")
    elif abs(phases[0]) >= 10:
        problems.append("Start the sweep lower to verify the low-frequency phase")
    for cross in crossings:
        if not -360 < cross["phase_deg"] <= 0:
            cross["phase_margin_deg"] = None
            problems.append("Unity phase outside the lag branch. Check polarity and unwrap on a finer sweep")
    if ambiguous_phase:
        problems.append("A 180-degree phase jump between samples makes phase unwrapping ambiguous")
    if not (gains[0] > 0 > gains[-1]):
        problems.append("The sweep must start above unity gain and end below it")
    if len(crossings) != 1 or crossings[0]["direction"] != "down" or contacts:
        problems.append("Expected exactly one descending 0 dB crossing without a tangency or plateau")
    detail = {"range_Hz": [frequencies[0], frequencies[-1]], "samples": len(frequencies),
              "max_step_decades": max_spacing, "return_sign": sign, "low_frequency_gain_dB": gains[0],
              "low_frequency_phase_deg": phases[0], "high_frequency_gain_dB": gains[-1],
              "crossings": crossings, "unity_contacts_Hz": contacts, "problems": problems}
    return (None if problems else crossings[0]["phase_margin_deg"]), detail


def switching_window(samples, *, rising, falling, from_low, from_high, vdd,
                     max_step, inverting=True, reference=.5, input_tolerance=.001, rail=.2):
    """Separate two apparent switching thresholds from finite-time state retention.

    Each row is (s, Vin, Vout). All four windows are (start_s, stop_s).
    'from_low' and 'from_high' delimit the *settled* part of two holds,
    each preceded by the corresponding input rail. Keep direction, input
    reversal and multiple crossings visible rather than picking a convenient edge.
    """
    if (not all(map(math.isfinite,(vdd,max_step,reference,input_tolerance,rail)))
            or vdd<=0 or max_step<=0 or not 0<rail<.5 or not 0<=input_tolerance<rail
            or not rail<reference<1-rail or not isinstance(inverting,bool)):
        raise ValueError("Check positive VDD, timing and fractional level definitions")
    data = [(t,x/vdd,y/vdd) for t,x,y in samples]
    if not data or not all(all(map(math.isfinite,row)) for row in data):
        raise ValueError("Expected finite input and output samples")
    if any(not 0<b[0]-a[0]<=max_step*(1+1e-8) for a,b in zip(data,data[1:])):
        raise ValueError("Check timestamps or maximum sample interval")
    ordered = sorted([rising,falling,from_low,from_high])
    if any(a[1]>b[0] for a,b in zip(ordered,ordered[1:])):
        raise ValueError("The two ramps and two hold windows must be distinct")
    def clip(bounds):
        a,b = bounds
        if not data[0][0]<=a<b<=data[-1][0]+max_step*1e-6:
            raise ValueError("Trace does not cover the requested window")
        rows = [r for r in data if a<=r[0]<=b]
        if len(rows)<3:
            raise ValueError("Too few samples in a window")
        return rows
    edges = []
    for bounds,sign in ((rising,1),(falling,-1)):
        rows = clip(bounds)
        if (min(rows[0][1],rows[-1][1])>rail or max(rows[0][1],rows[-1][1])<1-rail or
                sign*(rows[-1][1]-rows[0][1]) < 1-2*rail or
                any(sign*(b[1]-a[1]) < -input_tolerance for a,b in zip(rows,rows[1:]))):
            raise ValueError("Check ramp direction, span and reversals")
        hits = []
        direction = -sign if inverting else sign
        for (t,x,y),(u,h,z) in zip(rows,rows[1:]):
            if y==z==.5:
                raise ValueError("Output lingered at the switching threshold")
            if (y<.5)!=(z<.5):
                fraction = (.5-y)/(z-y)
                hits.append((t+(u-t)*fraction,x+(h-x)*fraction,z-y))
        y0,y1 = rows[0][2],rows[-1][2]
        if direction<0:
            y0,y1 = y1,y0
        if len(hits)!=1 or direction*hits[0][2]<=0 or y0>rail or y1<1-rail:
            raise ValueError("Expected one complete output transition per input ramp")
        edges.append(hits[0])
    held = []
    for bounds,low in ((from_low,True),(from_high,False)):
        rows = clip(bounds)
        if any(abs(x-reference)>input_tolerance for _,x,_ in rows):
            raise ValueError("Hold voltages differ from the common reference")
        # A tiny excursion near the reference cannot establish the other state.
        for t,x,_ in reversed(data):
            if t>=bounds[0]:
                continue
            if (x<=rail if low else x>=1-rail):
                break
            if (x>reference+input_tolerance if low else x<reference-input_tolerance):
                raise ValueError("Hold approached from the wrong side")
        else:
            raise ValueError("Missing preceding input rail")
        held.append([y for _,_,y in rows])
    high,low = held if inverting else held[::-1]
    return dict(rising_V=edges[0][1]*vdd,falling_V=edges[1][1]*vdd,
                rising_s=edges[0][0],falling_s=edges[1][0],
                apparent_window_V=(edges[0][1]-edges[1][1])*vdd,
                min_high_V=min(high)*vdd,max_low_V=max(low)*vdd,
                retained=min(high)>=1-rail and max(low)<=rail)
