"""Frame-level experiments on the original hierarchical SI testbench."""
import math
from array import array
from bisect import bisect_left
import re
from liu_circuit import BITS, DATA, WEIGHTS

CENTRES = (725, 298, 512, 853, 170, 1, 1022, 511)
HOLDOUT = (255, 768, 384, 639, 32, 991, 682, 341, 513, 510, 256, 767, 64, 959, 0, 1023)
RAMP_STEPS, GUARD_CODES = 8, 4
RAMP_COUNT = RAMP_STEPS*(1024+2*GUARD_CODES)


def decide(diff, trace=None):
    """Track charge on the two top plates. Energy units are Cu * Vref**2."""
    vp, vn = .6+diff/2, .6-diff/2
    remaining = [512, 512]
    word, energy = 0, 0.
    for b, weight in zip(BITS, (*WEIGHTS, 0)):
        higher = int(vp >= vn)
        word = 2*word+higher
        remaining[higher] -= weight
        # Only unswitched bottom plates on this side draw from the reference.
        energy += remaining[higher]*weight/512
        if trace is not None:
            trace.append(dict(bit=b, tp=vp, tn=vn, decision=higher, weight=weight,
                              discharge=("P" if higher else "N") if weight else None))
        if higher:
            vp -= weight/512
        else:
            vn -= weight/512
    return word, energy, (vp+vn)/2


def ideal(fft=False):
    """Independent charge-domain check at VCM=.6 and REF=1. No transistor claims."""
    energy = 0.
    for k in range(1024):
        word, work, cm = decide((k+.5)/512-1)
        if word != k:
            raise ValueError(f"Code {k} read as {word}")
        energy += work
    trace = []
    decide(213.5/512, trace)
    result = dict(centres=1024, mean_Cu_Vref2=energy/1024, final_cm_V=cm, example_725=trace)
    if fft:
        import numpy as np
        size, rate = 32768, 50e6
        result["ideal_only"] = []
        for k in (327, 6553, 16381):
            v = .999*np.sin(np.arange(size)*(2*np.pi*k/size))
            power = abs(np.fft.rfft([decide(x)[0] for x in v]))**2
            signal = power[k]
            power[0] = power[k] = 0
            sndr = 10*np.log10(signal/power.sum())
            result["ideal_only"].append(dict(samples=size, bin=k, frequency_Hz=rate*k/size,
                sndr_dB=float(sndr), sfdr_dB=float(10*np.log10(signal/power.max())),
                enob=float((sndr-1.76)/6.02)))
    return result


def tone_plan(sine):
    """Return coherent sample count and bin. Avoid a five-sample repeating 10 MHz record."""
    if sine is True:
        return 100, 1
    if sine == "high":
        return 101, 20
    if sine in ("long-low", "long-high"):
        return 32768, 327 if sine == "long-low" else 6553
    raise ValueError("Unknown tone")


def tone_frequency(sine):
    count, k = tone_plan(sine)
    return "500k" if sine is True else f"{50e6*k/count:.14g}"


def tone(i, sine=True):
    count, k = tone_plan(sine)
    return .95*math.sin(2*math.pi*(6.025+20*i)*k/(20*count))


def tone_codes(sine=True):
    return tuple(int(512*(1+tone(i, sine))) for i in range(tone_plan(sine)[0]+1))


def ramp_position(time_ns):
    """Location in input LSB from the nominal bottom of the differential span."""
    return ((time_ns-6.025)/20+.5)/RAMP_STEPS-GUARD_CODES


def experiment(si, codes=None, period=20, supply=1.2, ref=1., dt=20, sine=False, temperature=27, ramp=False,
               noise=None, native_sine=False):
    """Keep the anchor SI byte-for-byte. Other cases may change only bench stimuli."""
    if not (8 <= period <= 200 and 1 <= supply <= 1.8 and .8 <= ref <= 1.2 and 1 <= dt <= 25):
        raise ValueError("Check period (ns), supply, reference and step (ps)")
    if not math.isfinite(temperature):
        raise ValueError("Expected a finite bench temperature")
    if ramp:
        if sine or codes is not None or period != 20:
            raise ValueError("Continuous ramp requires its own 20 ns frames")
        codes = range(RAMP_COUNT)
    if sine:
        if codes is not None or period != 20:
            raise ValueError("Sine experiments use continuous 20 ns frames")
        codes = tone_codes(sine)
    body = si
    if native_sine:
        if not sine or supply != 1.2 or ramp:
            raise ValueError("Use the native coherent sine bench at its saved operating point")
    elif codes is None:
        if (period, supply, ref) != (20, 1.2, 1.):
            raise ValueError("The fixed SI bench is 1.2 V / 1 V / 20 ns")
        codes = (725,)
    else:
        if not ramp and (not codes or any(type(k) is not int or not 0 <= k <= 1023 for k in codes)):
            raise ValueError("Expected one or more 10-bit code centres")
        src = {"VS": f"dc={supply:g} type=dc", "VR": f"dc={ref:g} type=dc",
               "VCLK": f"dc=0 type=pulse val0=0 val1={supply:g} period={period:g}n delay=2n "
                       "rise=50p fall=50p width=3.95n"}
        for side, sign in (("P", 1), ("N", -1)):
            if ramp:
                stop = 2+period*RAMP_COUNT
                a, b = (.6+sign*(ramp_position(t)/1024-.5) for t in (0, stop))
                src["V"+side] = f"type=pwl wave=[0 {a:.14g} {stop}n {b:.14g}]"
                continue
            if sine:
                # On the tested simulator 'phase' affects AC. Drive opposite transient amplitudes.
                freq = tone_frequency(sine)
                src["V"+side] = f"dc=0.6 type=sine sinedc=0.6 ampl={sign*.475:g} freq={freq}"
                continue
            seq = []
            for i, k in enumerate(codes):
                t = 2+i*period
                v = .6+sign*((k+.5)/1024-.5)
                seq.append(f"{t-.5:g}n {v:.12g} {t+period-.7:g}n {v:.12g}")
            src["V"+side] = "type=pwl wave=["+" ".join(seq)+"]"
        for name, stimulus in src.items():
            pat = r"^("+name+r" \(\w+ 0\) vsource )[^\n]*(?:\n[ \t]+[^\n]*)*"
            body, count = re.subn(pat, lambda m: m[1]+stimulus, body, flags=re.M)
            if count != 1:
                raise ValueError("Missing or ambiguous bench source "+name)
    obs = ["SAMP", "VIP", "VIN", "DONE", "VS:p", "VR:p", *DATA]
    obs.extend("XADC."+n for n in ("TP TN OP ON VALID CLKC XIN.XSWP.GATE XIN.XSWP.UP "
                                   "XIN.XSWP.LO XCMP.RP XCMP.RN XSAR.ADV XSAR.BITIN").split())
    for b in BITS[:-1]:
        obs.extend("XADC."+x+str(b) for x in ("XSAR.S", "XCDP.B", "XCDN.B"))
    if re.search(r"(?m)^\s*CB1 \(TP TM\) mim2(?:_ckt)?\b", si):
        auxiliary = "DINN" if "subckt LIU10_STORE " in si else "PLATE"
        obs[:0] = ("VCLK:p VB0:p VP:p VN:p VB XADC.XCDP.TM XADC.XCDN.TM "
                   "XADC.XCDP.TL XADC.XCDN.TL XADC.XSAR.WAITB XADC.XSAR."+auxiliary).split()
    # Keep the original code-centre deck formatting. For long sweeps six
    # significant digits could round the end onto the next clock edge.
    stop = format(2+period*len(codes)-.08, ".12g" if ramp or sine else "g")
    extra = ""
    if noise is not None:
        from spectre_run import transient_noise
        extra = " "+transient_noise(*noise)
    return body+"\n"+"\n".join([
        f"opt options temp={temperature:g} reltol=5e-4 vabstol=1e-6 iabstol=1e-12",
        "saveOptions options save=selected", "save "+" ".join(obs),
        f"tran tran stop={stop}n maxstep={dt}p strobeperiod={dt}p "
        "strobeoutput=strobeonly method=gear2only errpreset=moderate"+extra, ""])


def read_psf(path):
    """Read selected scalar traces, rejecting missing samples and reordered names."""
    return next(psf_blocks(path))


def psf_blocks(path, batch=None, period=20):
    """Yield bounded blocks with two frames of overlap for rail integration."""
    if batch is not None and (type(batch) is not int or batch < 3):
        raise ValueError("At least three frames per batch are required")
    boundary = batch
    traces, names, column = {}, [], 0
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            if line.strip() == "VALUE":
                break
        for line in stream:
            if line.strip() == "END":
                if column != len(names) or len(traces.get("time", ())) < 2:
                    raise ValueError("Incomplete scalar PSF record")
                yield traces
                return
            tag, token = line.split()
            name, value = tag.strip('"'), float(token)
            if name == "time":
                if column != len(names) or (names and traces["time"][-1] >= value):
                    raise ValueError("Missing sample or time reversal")
                if batch and value*1e9 >= 2+boundary*period-.04:
                    yield traces
                    first = bisect_left(traces["time"], (2+(boundary-2)*period-.04)*1e-9)
                    traces = {k: v[first:] for k, v in traces.items()}
                    boundary += batch
                column = 0
            if name not in traces and (not names or (len(traces["time"]) == 1 and name != "time")):
                names.append(name)
                traces[name] = array("d")
            if column >= len(names) or names[column] != name or not math.isfinite(value):
                raise ValueError("Irregular scalar PSF sweep")
            traces[name].append(value)
            column += 1
    raise ValueError("Truncated transient")


def handoffs(d, hits, marks, bits, supply, ref, dt):
    """Separate data setup at capture from DAC discharge at the next evaluation."""
    from settling_diagnosis import rail_overlap, sampled_margin
    t = d["time"]
    clk, op, on = (d["XADC."+n] for n in ("CLKC", "OP", "ON"))
    def margin(trace, target, band, a, b, c):
        value = sampled_margin(t, trace, target, band, a, b, c, dt*1.01e-12)
        return None if value is None else round(value*1e12, 3)
    result = []
    for j, (h, (step,), bit, code) in enumerate(zip(hits, marks, BITS, bits)):
        row = dict(bit=bit, decision=int(op[h] > on[h]), stored=code,
                   valid_pair=max(op[h], on[h]) >= .8*supply and min(op[h], on[h]) <= .2*supply,
                   data_margin_ps=margin(d["XADC.XSAR.BITIN"], code*supply, .2*supply,
                                         h, step, step+2))
        if "XADC.XSAR.DINN" in d:
            # Both pulse rails must agree. STEP now acknowledges a local decision.
            other = margin(d["XADC.XSAR.DINN"], (1-code)*supply, .2*supply, h, step, step+2)
            first = row["data_margin_ps"]
            row["data_margin_ps"] = min(first, other) if None not in (first, other) else None
            overlap = rail_overlap(t, d["XADC.XSAR.BITIN"], d["XADC.XSAR.DINN"], h, step, .8*supply)
            row.update(both_active=overlap["both_active"], overlap_V=round(overlap["peak_V"], 6),
                       overlap_from_valid_ps=round((overlap["at_s"]-t[h])*1e12, 3))
        if bit:
            end = hits[j+1]
            falling = [i for i in range(h+1, end) if clk[i-1] >= supply/2 > clk[i]]
            row.update(releases=len(falling), plate_margin_ps=None, plate_V=None)
            if len(falling) == 1:
                release = falling[0]
                bottom = d["XADC.XCD"+("P" if code else "N")+".B"+str(bit)]
                row.update(plate_margin_ps=margin(bottom, 0, .1*ref, h, release, end),
                           plate_V=round(bottom[release], 6))
                if "XADC.XSAR.DINN" in d:
                    # The same fractional residue on B9 matters 256 times as much as on B1.
                    # This scale estimate omits charge injection and comparator regeneration.
                    row["plate_residue_ideal_lsb"] = round(bottom[release]/ref*2**(bit-1), 5)
                    row["top_diff_at_release_mV"] = round(
                        1e3*(d["XADC.TP"][release]-d["XADC.TN"][release]), 5)
        result.append(row)
    return result


def measure(d, codes=None, period=20, supply=1.2, ref=1., dt=20, sine=False, timing=False,
            first_frame=0, frame_count=None, ramp=False):
    """Check each conversion against the original 2 Vpp range, including trim runs."""
    t = [v*1e9 for v in d["time"]]
    if ramp:
        codes = [min(1023, max(0, i//RAMP_STEPS-GUARD_CODES))
                 for i in range(first_frame, first_frame+(frame_count or RAMP_COUNT))]
    if sine:
        count, k = tone_plan(sine)
        omega = 2*math.pi*k/(20*count)
        codes = (tone_codes(sine) if frame_count is None else tuple(
            int(512*(1+tone(i, sine))) for i in range(first_frame, first_frame+frame_count)))
    codes = (725,) if codes is None else codes
    if max(b-a for a, b in zip(t, t[1:])) > dt*.00101 or t[-1] < 2+(first_frame+len(codes))*period-.12:
        raise ValueError("Missing transient interval")

    def rises(key, up=True):
        x = d[key]
        return [i for i in range(1, len(t)) if (x[i-1] < supply/2) == up and (x[i] >= supply/2) == up]

    starts, stops = rises("SAMP"), rises("SAMP", False)
    if len(starts) != len(codes) or len(stops) != len(codes) or any(
            abs(t[a]-2.025-(first_frame+i)*period) > .03 or abs(t[b]-t[a]-4) > .03
            for i, (a, b) in enumerate(zip(starts, stops))):
        raise ValueError("Unexpected sample count, period or track width")
    frames = []
    steps = [rises("XADC.XSAR.S"+str(b)) for b in BITS[:-1]]+[rises("DONE")]
    valid = rises("XADC.VALID")
    for i, target in enumerate(codes):
        a, stop = starts[i], stops[i]
        end = bisect_left(t, 2+(first_frame+i+1)*period-.25)
        expected = .475*math.sin(omega*t[stop]) if sine else (target+.5)/1024-.5
        if ramp:
            expected = ramp_position(t[stop])/1024-.5
        if not (abs(d["VIP"][stop]-.6-expected) < 1e-6 and abs(d["VIN"][stop]-.6+expected) < 1e-6):
            raise ValueError("Input pair changed")
        hits = [v for v in valid if stop <= v <= end]
        marks = [[v for v in x if stop <= v <= end] for x in steps]
        done = marks[-1]
        ordered = len(hits) == 10 and all(len(x) == 1 and v < x[0] < limit
            for x, v, limit in zip(marks, hits, [*hits[1:], end]))
        bits = [int(d[n][end] >= supply/2) for n in DATA]
        word = sum(k << b for b, k in zip(BITS, bits))
        settled = all((v if k else supply-v) > .8*supply
                      for n, k in zip(DATA+["DONE"], bits+[1]) for v in d[n][end-4:end+1])
        complete = bool(ordered and settled)
        signs = [int(d["XADC.OP"][v] > d["XADC.ON"][v]) for v in hits]
        wrong = []
        if complete:
            for j, b in enumerate(BITS[:-1]):
                p, n = (d["XADC.XCD"+side+".B"+str(b)] for side in "PN")
                switched, kept = (p, n) if bits[j] else (n, p)
                if (switched[end] > .1*ref or kept[end] < .9*ref or switched[hits[j+1]] > .5*ref or
                        min(kept[hits[j]:hits[j+1]+1]) < .5*ref):
                    wrong.append(b)
        frames.append(dict(input=target, decisions=len(hits), done_ns=round(float(t[done[0]]-t[a]), 4)
                           if len(done) == 1 else None, complete=complete, word=word if complete else None,
                           error_lsb=word-target if complete else None, decision_match=complete and signs == bits,
                           plate_flags=wrong if complete else None, exact=complete and word == target,
                           gate_peak_V=round(max(d["XADC.XIN.XSWP.GATE"][a:end]), 4)))
        if timing:
            frames[-1]["handoffs"] = handoffs(d, hits, marks, bits, supply, ref, dt) if complete else None
    return frames


def supply_power(d, supply=1.2, ref=1.):
    """Signed power out of each measured source over complete steady periods."""
    t = d["time"]
    starts = [i for i in range(1, len(t)) if d["SAMP"][i-1] < supply/2 <= d["SAMP"][i]]
    if len(starts) < 3:
        return None
    a, b = starts[1], starts[-1]
    result = {"periods": len(starts)-2}
    for key, volts in (("VS", supply), ("VR", ref)):
        x = d[key+":p"]
        charge = math.fsum((x[i]+x[i+1])*.5*(t[i+1]-t[i]) for i in range(a, b))
        result[key+"_mW"] = -1000*volts*charge/(t[b]-t[a])
    if "VCLK:p" in d:
        for name, node in (("VB0", "VB"), ("VCLK", "SAMP"), ("VP", "VIP"), ("VN", "VIN")):
            x, v = d[name+":p"], d[node]
            energy = math.fsum((x[i]*v[i]+x[i+1]*v[i+1])*.5*(t[i+1]-t[i]) for i in range(a, b))
            result[name+"_mW"] = -1000*energy/(t[b]-t[a])
        result["all_sources_mW"] = math.fsum(v for k, v in result.items() if k.endswith("_mW"))
    return result


def measured_sweep(path, sine=False, ramp=False, ref=1., timing=False, batch=64):
    """Process one continuous 50 MS/s transient, including every frame and power interval."""
    frames, powers = [], []
    expected = RAMP_COUNT if ramp else tone_plan(sine)[0]+1
    for d in psf_blocks(path, batch):
        overlap = 2 if frames else 0
        count = min(expected-len(frames), batch)+overlap
        chunk = measure(d, sine=sine, ramp=ramp, ref=ref, timing=timing, first_frame=len(frames)-overlap,
                        frame_count=count)
        if overlap and chunk[:overlap] != frames[-overlap:]:
            raise ValueError("Changed frames across PSF block boundary")
        frames.extend(chunk[overlap:])
        powers.append(supply_power(d, ref=ref))
    if len(frames) != expected or sum(r["periods"] for r in powers) != expected-2:
        raise ValueError("Missing frames or integration periods")
    rails = {k: math.fsum(row[k]*row["periods"] for row in powers)/(expected-2)
             for k in powers[0] if k != "periods"}
    rails["periods"] = expected-2
    return frames, rails


def ramp_linearity(frames):
    """Endpoint fit from a uniformly increasing ramp. Leave saturation widths out."""
    if len(frames) != RAMP_COUNT or not all(r["complete"] for r in frames):
        return dict(usable=False, reason="incomplete ramp")
    words = [r["word"] for r in frames]
    reversals = [i for i in range(1, len(words)) if words[i] < words[i-1]]
    if reversals or words[0] != 0 or words[-1] != 1023:
        return dict(usable=False, reason="nonmonotone ramp or missing saturation", reversals=reversals)
    # The boundary estimate bisects consecutive source positions, ± half a step.
    edges = [bisect_left(words, k)/RAMP_STEPS-GUARD_CODES for k in range(1, 1024)]
    unit = (edges[-1]-edges[0])/1022
    if unit <= 0:
        return dict(usable=False, reason="zero transition span")
    dnl = [(b-a)/unit-1 for a, b in zip(edges, edges[1:])]
    inl = [(x-edges[0])/unit-i for i, x in enumerate(edges)]
    return dict(usable=True, input_step_lsb=1/RAMP_STEPS, fitted_lsb=unit,
                gain_error_percent=100*(1/unit-1), first_transition_lsb=edges[0],
                last_transition_lsb=edges[-1], unobserved_codes=[i+1 for i, x in enumerate(dnl) if x == -1],
                min_dnl=min(dnl), max_dnl=max(dnl), min_inl=min(inl), max_inl=max(inl),
                dnl_1_to_1022=dnl, inl_1_to_1023=inl)


def _fft(x):
    """Radix two for long records on simulation hosts without NumPy."""
    import cmath
    n = len(x)
    if n == 1:
        return x
    a, b = _fft(x[::2]), _fft(x[1::2])
    z = [v*cmath.exp(-2j*math.pi*i/n) for i, v in enumerate(b)]
    return [u+v for u, v in zip(a, z)] + [u-v for u, v in zip(a, z)]


def spectrum(frames, sine=True):
    """Coherent output spectrum. Never shorten a record by removing missed words."""
    import cmath
    count, fundamental = tone_plan(sine)
    if len(frames) != count+1 or not all(f["complete"] for f in frames[1:]):
        return {"usable": False}
    x = [r["word"] for r in frames[1:]]
    if count & (count-1) == 0:
        power = [abs(v)**2 for v in _fft(x)[1:count//2+1]]
    else:
        power = [abs(sum(v*cmath.exp(-2j*math.pi*i*k/count) for i, v in enumerate(x)))**2
                 for k in range(1, count//2+1)]
    if count % 2 == 0:
        power[-1] /= 2  # Nyquist has no negative-frequency partner.
    signal = power.pop(fundamental-1)
    if not signal or not sum(power):
        return {"usable": False}
    sndr = 10*math.log10(signal/sum(power))
    return dict(usable=True, samples=count, bin=fundamental, frequency_Hz=50e6*fundamental/count,
                sndr_dB=sndr, sfdr_dB=10*math.log10(signal/max(power)), enob=(sndr-1.76)/6.02)
