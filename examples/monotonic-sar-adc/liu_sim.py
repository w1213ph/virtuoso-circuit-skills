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
        size, rate = 32768, 50e6
        result["ideal_only"] = []
        for k in (327, 6553, 16381):
            words = [decide(.999*math.sin(i*2*math.pi*k/size))[0] for i in range(size)]
            result["ideal_only"].append(coherent_spectrum(words, rate, k))
    return result


def tone_plan(sine):
    """Return coherent sample count and bin. Avoid a five-sample repeating 10 MHz record."""
    if isinstance(sine, (tuple, list)):
        if (len(sine) != 2 or any(type(x) is not int for x in sine)
                or not 0 < 2*sine[1] < sine[0] or math.gcd(*sine) != 1):
            raise ValueError("Use a sample count and coprime bin strictly below Nyquist")
        return tuple(sine)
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


def tone(i, sine=True, vpp=1.9):
    count, k = tone_plan(sine)
    if not 0 < vpp < 2:
        raise ValueError("Use a positive differential peak-to-peak swing below full scale")
    return .5*vpp*math.sin(2*math.pi*(6.025+20*i)*k/(20*count))


def fit_words(frames, sine, vpp=1.9):
    """Fit DC and fundamental against the nominal aperture, even for a short prefix.

    Positive time leads the source. Retain absolute code errors alongside this
    diagnostic. A short residual cannot establish spectral performance.
    """
    count, k = tone_plan(sine)
    omega = 2*math.pi*50e6*k/count
    n = len(frames)
    if n < 4 or not all(r["complete"] and r["input"] == int(512*(1+tone(i, sine, vpp)))
                        and type(r["word"]) == int and 0 <= r["word"] < 1024 for i, r in enumerate(frames)):
        raise ValueError("Need complete frames from the start of the stated tone")
    phases = [omega*(6.025+20*i)*1e-9 for i in range(n)]
    def centered(seq):
        mean = math.fsum(seq)/n
        return [x-mean for x in seq], mean
    def dot(a, b):
        return math.fsum(x*y for x, y in zip(a, b))
    s, s0 = centered([math.sin(x) for x in phases])
    c, c0 = centered([math.cos(x) for x in phases])
    z, z0 = centered([r["word"]-511.5 for r in frames])
    ss, cc, sc = dot(s, s), dot(c, c), dot(s, c)
    det = ss*cc-sc*sc
    if det <= 1e-10*n*n:
        raise ValueError("Not enough phase coverage")
    sz, cz = dot(s, z), dot(c, z)
    a, b = (sz*cc-cz*sc)/det, (cz*ss-sz*sc)/det
    rms = math.sqrt(math.fsum((v-a*x-b*y)**2 for v, x, y in zip(z, s, c))/n)
    return dict(amplitude_lsb=math.hypot(a, b), dc_lsb=z0-a*s0-b*c0, residual_rms_lsb=rms,
                lead_ps=1e12*math.atan2(b, a)/omega if a or b else None)


def tone_codes(sine=True, vpp=1.9):
    return tuple(int(512*(1+tone(i, sine, vpp))) for i in range(tone_plan(sine)[0]+1))


def ramp_position(time_ns):
    """Location in input LSB from the nominal bottom of the differential span."""
    return ((time_ns-6.025)/20+.5)/RAMP_STEPS-GUARD_CODES


def ramp_codes(first=0, count=RAMP_COUNT):
    return [min(1023, max(0, i//RAMP_STEPS-GUARD_CODES)) for i in range(first, first+count)]


def _check_offsets(codes, offsets, sine, ramp):
    if offsets is not None and (sine or ramp or not codes or len(codes) != len(offsets) or
            any(isinstance(x, bool) or not isinstance(x, (int, float)) or not -.5 < x < .5 for x in offsets)):
        raise ValueError("Use one offset strictly inside each code bin for a stepped bench")


def _held_only(track_ns, cm_v, period, codes, sine, ramp):
    if track_ns == 4 and cm_v == .6:
        return
    if (codes is None or sine or ramp or isinstance(track_ns, bool) or
            not isinstance(track_ns, (float, int)) or not .1 <= track_ns < period-1 or
            isinstance(cm_v, bool) or not isinstance(cm_v, (float, int)) or not math.isfinite(cm_v)):
        raise ValueError("Set tracking time and input common mode only for held inputs with time left to convert")


def experiment(si, codes=None, period=20, supply=1.2, ref=1., dt=20, sine=False, temperature=27, ramp=False,
               noise=None, native_sine=False, offsets=None, vpp=1.9, track_ns=4, cm_v=.6):
    """Keep the anchor SI byte-for-byte. Other cases may change only bench stimuli."""
    if not (8 <= period <= 200 and 1 <= supply <= 1.8 and .8 <= ref <= 1.2 and 1 <= dt <= 25):
        raise ValueError("Check period (ns), supply, reference and step (ps)")
    if not math.isfinite(temperature):
        raise ValueError("Expected a finite bench temperature")
    _held_only(track_ns, cm_v, period, codes, sine, ramp)
    _check_offsets(codes, offsets, sine, ramp)
    if ramp:
        if sine or codes is not None or period != 20:
            raise ValueError("Continuous ramp requires its own 20 ns frames")
        codes = range(RAMP_COUNT)
    if sine:
        if codes is not None or period != 20:
            raise ValueError("Sine experiments use continuous 20 ns frames")
        codes = tone_codes(sine, vpp)
    if vpp != 1.9 and (not sine or native_sine or not 0 < vpp < 2):
        raise ValueError("Change the differential swing only on a programmable sine bench")
    body = si
    precharge = re.search(r"(?m)^VC \(VCAL 0\) vsource ", si)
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
                       f"rise=50p fall=50p width={track_ns-.05:.12g}n"}
        if precharge:
            src["VC"] = f"dc={ref/2:.12g} type=dc"
        for side, sign in (("P", 1), ("N", -1)):
            if ramp:
                stop = 2+period*RAMP_COUNT
                a, b = (.6+sign*(ramp_position(t)/1024-.5) for t in (0, stop))
                src["V"+side] = f"type=pwl wave=[0 {a:.14g} {stop}n {b:.14g}]"
                continue
            if sine:
                # On the tested simulator 'phase' affects AC. Drive opposite transient amplitudes.
                freq = tone_frequency(sine)
                src["V"+side] = f"dc=0.6 type=sine sinedc=0.6 ampl={sign*vpp/4:.12g} freq={freq}"
                continue
            seq = []
            for i, k in enumerate(codes):
                t = 2+i*period
                v = cm_v+sign*((k+.5+(offsets[i] if offsets else 0))/1024-.5)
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
    if precharge:
        obs[:0] = ("VCAL", "VC:p")
    if re.search(r"(?m)^\s*CTRIM \(TL BT\) mim2(?:_ckt)?\b", si):
        obs[:0] = ("XADC.XCDP.BT", "XADC.XCDN.BT", "XADC.XCDP.T3", "XADC.XCDN.T3")
    stop = format(2+period*len(codes)-.08, ".12g" if ramp or sine or len(codes) >= 500 else "g")
    extra = ""
    if noise is not None:
        import sys
        from pathlib import Path
        scripts = str(Path(__file__).resolve().parents[2] / "skills/paper-to-virtuoso/scripts")
        if scripts not in sys.path:
            sys.path.insert(0, scripts)
        from spectre_backend import transient_noise
        extra = " "+transient_noise(*noise)
    return body+"\n"+"\n".join([
        f"opt options temp={temperature:g} reltol=5e-4 vabstol=1e-6 iabstol=1e-12",
        "saveOptions options save=selected", "save "+" ".join(obs),
        f"tran tran stop={stop}n maxstep={dt}p strobeperiod={dt}p "
        "strobeoutput=strobeonly method=gear2only errpreset=moderate"+extra, ""])


def source_resistance(body, ohms):
    """Insert two equal external resistances at the ADC boundary. Retain source probes."""
    if (isinstance(ohms, bool) or not isinstance(ohms, (int, float)) or not math.isfinite(ohms)
            or ohms <= 0 or re.search(r"\b(?:PADN|PADP|RSP|RSN)\b", body, re.I)):
        raise ValueError("Use a positive source resistance and unused pad and resistor names")
    # Resolve VIN/VIP against the actual SI formal list, including continuation lines.
    def tokens(statement):
        return re.findall(r"[^\s\\]+", statement)
    headers = re.findall(r"(?m)^subckt LIU10_ADC ((?:[^\n]*\\\n)*[^\n]*)$", body)
    calls = list(re.finditer(r"(?m)^XADC \(([^()]*)\)(?:\s|\\)+LIU10_ADC\b", body))
    if len(headers) != 1 or len(calls) != 1 or body.count("\nsave ") != 1 or body.count("\nopt options") != 1:
        raise ValueError("Expected one complete ADC testbench with a single save list")
    ports, nodes = tokens(headers[0]), tokens(calls[0][1])
    if len(ports) != len(nodes) or any(ports.count(k) != 1 or nodes[ports.index(k)] != k or nodes.count(k) != 1
                                       for k in ("VIP", "VIN")):
        raise ValueError("Check the ADC formal and actual input pair")
    start, end = calls[0].span(1)
    remapped = re.sub(r"\bVI([PN])\b", r"PAD\1", calls[0][1])
    body = body[:start]+remapped+body[end:]
    r = format(ohms, ".15g")
    pair = f"\nRSN (VIN PADN) resistor r={r}\nRSP (VIP PADP) resistor r={r}"
    return body.replace("\nopt options", pair+"\nopt options").replace("\nsave ", "\nsave PADP PADN ")


def reference_load(body, *, ref_ohm=0., ref_pF=0., ref_nH=0., half_ohm=0., half_pF=0., divider=False):
    """Add series R and optional loop L ahead of the pin shunt, or a divider.

    half_ohm is the Thevenin resistance. Divider current comes from REF.
    The shunts are extra test loads, excluding parasitics already in models.
    """
    values = (ref_ohm, ref_pF, ref_nH, half_ohm, half_pF)
    if (any(type(x) not in (float, int) or not math.isfinite(x) or x < 0 for x in values)
            or not (ref_ohm or half_ohm) or ((ref_pF or ref_nH) and not ref_ohm)
            or (ref_nH and re.search(r"\b(?:PAD|LBOND)\b", body, re.I))
            or ((divider or half_pF) and not half_ohm) or type(divider) is not bool
            or re.search(r"\b(?:VREFEXT|VHALFEXT|RREFIN|RHALFIN|RHALFLO|CREFPIN|CHALFPIN)\b", body, re.I)
            or body.count("\nsave ") != 1):
        raise ValueError("Use unused names and a finite source at each loaded pin")
    add, probes = [], []
    for name, pin, src, r, cap in (("REF", "REF", "VR", ref_ohm, ref_pF),
                                    ("HALF", "VCAL", "VC", half_ohm, half_pF)):
        if not r:
            continue
        ext = "V"+name+"EXT"
        line = rf"(?m)^{src} \({pin} 0\) vsource dc=\S+ type=dc$"
        found = re.findall(line, body)
        if len(found) != 1 or body.count(" "+src+":p ") != 1:
            raise ValueError("Need the SI bench DC source and its current probe")
        if name == "HALF" and divider:
            body = body.replace(found[0], "").replace(" VCAL VC:p ", " ")
            if re.search(r"(?m)^save .*\bVC:p\b", body):
                raise ValueError("Unexpected half-source probe order")
            add.extend([f"RHALFIN (REF VCAL) resistor r={2*r:.12g}",
                        f"RHALFLO (VCAL 0) resistor r={2*r:.12g}"])
            probes.append("VCAL")
        else:
            body = body.replace(found[0], found[0].replace("("+pin+" ", "("+ext+" "))
            if name == "REF" and ref_nH:
                add.extend([f"RREFIN ({ext} PAD) resistor r={r:.12g}",
                            f"LBOND (PAD REF) inductor l={ref_nH:.12g}n"])
            else:
                add.append(f"R{name}IN ({ext} {pin}) resistor r={r:.12g}")
            probes.append(ext)
        if cap:
            add.append(f"C{name}PIN ({pin} 0) capacitor c={cap:.12g}p")
    if not re.search(r"(?m)^save .*\bREF\b", body):
        probes.append("REF")
    return body.replace("\nsave ", "\n"+"\n".join(add)+"\nsave "+" ".join(probes)+" ")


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


def phase_times(t, start, end, clocks, hits, marks):
    """Durations in ps through the last unambiguous transition, even on a timeout."""
    events = [(i, "CLKC") for i in clocks] + [(i, "VALID") for i in hits]
    for bit, indices in zip(BITS, marks):
        events.extend((i, "S"+str(bit) if bit else "DONE") for i in indices)
    events.sort()
    result = dict(compare=[], write=[], restart=[])
    previous = start
    for j in range(3*len(BITS)):
        bit = BITS[j//3]
        edge = ("CLKC", "VALID", "S"+str(bit) if bit else "DONE")[j%3]
        if j == len(events):
            result.update(waiting_for=edge, bit=bit, elapsed=round((t[end]-t[previous])*1000, 3))
            return result
        i, observed = events[j]
        if observed != edge or i <= previous or (j+1 < len(events) and events[j+1][0] == i):
            result.update(ambiguous_at=bit, expected=edge, observed=observed)
            return result
        duration = round((t[i]-t[previous])*1000, 3)
        if j == 0:
            result["first_clock"] = duration
        else:
            result[("restart", "compare", "write")[j%3]].append(duration)
        previous = i
    if len(events) > 3*len(BITS):
        result["extra_edges"] = len(events)-3*len(BITS)
    return result


def handoffs(d, hits, marks, bits, supply, ref, dt):
    """Separate data setup at capture from DAC discharge at the next evaluation."""
    from settling_diagnosis import differential_step, rail_overlap, sampled_margin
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
                held = d["XADC.XCD"+("N" if code else "P")+".B"+str(bit)]
                pair = differential_step(bottom[release], held[release], ref)
                row.update(plate_margin_ps=margin(bottom, 0, .1*ref, h, release, end),
                           plate_V=round(bottom[release], 6), held_plate_V=round(held[release], 6),
                           held_margin_ps=margin(held, ref, .1*ref, h, release, end),
                           plate_common_error_V=round(pair["common_error_V"], 6),
                           missing_step_ideal_lsb=round(pair["missing_fraction"]*2**(bit-1), 5))
                if "XADC.XSAR.DINN" in d:
                    # Keep the original one-sided estimate for comparison with earlier runs.
                    # Neither estimate includes switch injection, bridge loss or comparator delay.
                    row["plate_residue_ideal_lsb"] = round(bottom[release]/ref*2**(bit-1), 5)
                    row["top_diff_at_release_mV"] = round(
                        1e3*(d["XADC.TP"][release]-d["XADC.TN"][release]), 5)
        result.append(row)
    return result


def measure(d, codes=None, period=20, supply=1.2, ref=1., dt=20, sine=False, timing=False,
            first_frame=0, frame_count=None, ramp=False, offsets=None, vpp=1.9, track_ns=4, cm_v=.6):
    """Check each conversion against the original 2 Vpp range, including trim runs."""
    _held_only(track_ns, cm_v, period, codes, sine, ramp)
    _check_offsets(codes, offsets, sine, ramp)
    t = [v*1e9 for v in d["time"]]
    if ramp:
        codes = ramp_codes(first_frame, frame_count or RAMP_COUNT)
    if sine:
        count, k = tone_plan(sine)
        omega = 2*math.pi*k/(20*count)
        codes = (tone_codes(sine, vpp) if frame_count is None else tuple(
            int(512*(1+tone(i, sine, vpp))) for i in range(first_frame, first_frame+frame_count)))
    codes = (725,) if codes is None else codes
    if max(b-a for a, b in zip(t, t[1:])) > dt*.00101 or t[-1] < 2+(first_frame+len(codes))*period-.12:
        raise ValueError("Missing transient interval")

    def rises(key, up=True):
        x = d[key]
        return [i for i in range(1, len(t)) if (x[i-1] < supply/2) == up and (x[i] >= supply/2) == up]

    starts, stops = rises("SAMP"), rises("SAMP", False)
    if len(starts) != len(codes) or len(stops) != len(codes) or any(
            abs(t[a]-2.025-(first_frame+i)*period) > .03 or abs(t[b]-t[a]-track_ns) > .03
            for i, (a, b) in enumerate(zip(starts, stops))):
        raise ValueError("Unexpected sample count, period or track width")
    frames = []
    steps = [rises("XADC.XSAR.S"+str(b)) for b in BITS[:-1]]+[rises("DONE")]
    valid = rises("XADC.VALID")
    clocks = rises("XADC.CLKC", False) if timing else []
    for i, target in enumerate(codes):
        a, stop = starts[i], stops[i]
        end = bisect_left(t, 2+(first_frame+i+1)*period-.25)
        expected = vpp/4*math.sin(omega*t[stop]) if sine else (target+.5+(offsets[i] if offsets else 0))/1024-.5
        if ramp:
            expected = ramp_position(t[stop])/1024-.5
        if not (abs(d["VIP"][stop]-cm_v-expected) < 1e-6 and abs(d["VIN"][stop]-cm_v+expected) < 1e-6):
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
        if offsets:
            frames[-1]["offset_lsb"] = offsets[i]
        if "PADP" in d or "PADN" in d:
            drop = d["VIP"][stop]-d["VIN"][stop]-(d["PADP"][stop]-d["PADN"][stop])
            frames[-1]["source_drop_mV"] = round(1e3*drop, 5)
        if timing:
            falling = clocks[bisect_left(clocks, stop):bisect_left(clocks, end+1)]
            frames[-1]["phase_ps"] = phase_times(t, a, end, falling, hits, marks)
            frames[-1]["handoffs"] = handoffs(d, hits, marks, bits, supply, ref, dt) if complete else None
    return frames


def supply_power(d, supply=1.2, ref=1., *, half_from_ref=False):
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
        sources = [("VB0", "VB"), ("VCLK", "SAMP"), ("VP", "VIP"), ("VN", "VIN")]
        if half_from_ref:
            if (not all(k in d for k in ("REF", "VCAL"))
                    or "VC:p" in d or "VHALFEXT" in d):
                raise ValueError("Ambiguous divider power boundary")
        elif "VC:p" in d or "VHALFEXT" in d or "VCAL" in d:
            node = "VHALFEXT" if "VHALFEXT" in d else "VCAL"
            if ("VC:p" not in d or "VCAL" not in d or
                    any(not abs(value-ref/2) <= 1e-6 for value in d[node][a:b+1])):
                raise ValueError("Unexpected precharge supply")
            sources.append(("VC", node))
        for name, node in sources:
            x, v = d[name+":p"], d[node]
            energy = math.fsum((x[i]*v[i]+x[i+1]*v[i+1])*.5*(t[i+1]-t[i]) for i in range(a, b))
            result[name+"_mW"] = -1000*energy/(t[b]-t[a])
        result["all_sources_mW"] = math.fsum(v for k, v in result.items() if k.endswith("_mW"))
    return result


def measured_sweep(path, sine=False, ramp=False, ref=1., timing=False, batch=64, supply=1.2,
                   half_from_ref=False, vpp=1.9):
    """Process one continuous 50 MS/s transient, including every frame and power interval."""
    frames, powers = [], []
    expected = RAMP_COUNT if ramp else tone_plan(sine)[0]+1
    for d in psf_blocks(path, batch):
        overlap = 2 if frames else 0
        count = min(expected-len(frames), batch)+overlap
        chunk = measure(d, sine=sine, ramp=ramp, ref=ref, timing=timing, first_frame=len(frames)-overlap,
                        frame_count=count, supply=supply, vpp=vpp)
        if overlap and chunk[:overlap] != frames[-overlap:]:
            raise ValueError("Changed frames across PSF block boundary")
        frames.extend(chunk[overlap:])
        powers.append(supply_power(d, supply, ref, half_from_ref=half_from_ref))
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
    guard = RAMP_STEPS*GUARD_CODES
    all_codes = set(range(1024))
    if any(type(v) is not int or v not in all_codes for v in words):
        return dict(usable=False, reason="invalid code")
    coverage = dict(unobserved_codes=sorted(all_codes.difference(words)),
                    nominal_unobserved_codes=sorted(all_codes.difference(words[guard:-guard])))
    reversals = [i for i in range(1, len(words)) if words[i] < words[i-1]]
    if reversals or words[0] != 0 or words[-1] != 1023:
        return dict(usable=False, reason="nonmonotone ramp or missing saturation",
                    reversals=reversals, **coverage)
    # The boundary estimate bisects consecutive source positions, ± half a step.
    edges = [bisect_left(words, k)/RAMP_STEPS-GUARD_CODES for k in range(1, 1024)]
    unit = (edges[-1]-edges[0])/1022
    if unit <= 0:
        return dict(usable=False, reason="zero transition span", **coverage)
    dnl = [(b-a)/unit-1 for a, b in zip(edges, edges[1:])]
    inl = [(x-edges[0])/unit-i for i, x in enumerate(edges)]
    return dict(usable=True, input_step_lsb=1/RAMP_STEPS, fitted_lsb=unit,
                gain_error_percent=100*(1/unit-1), first_transition_lsb=edges[0],
                last_transition_lsb=edges[-1], **coverage,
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


def coherent_spectrum(words, fs_hz, fundamental):
    """One complete rectangular record. Fold H2..H5 into the first Nyquist zone.

    The fundamental is specified by the source, never selected from the output.
    SNDR and SFDR include all harmonics. Only SNR removes the four harmonic bins.
    """
    import cmath
    count = len(words)
    if (type(fundamental) is not int or not 0 < 2*fundamental < count
            or not math.isfinite(fs_hz) or fs_hz <= 0):
        raise ValueError("Expected a positive sample rate and a tone bin below Nyquist")
    if any(isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x)
           for x in words):
        raise ValueError("Expected one finite sample at every position")
    if max(words) == min(words):
        return dict(usable=False, reason="constant record")
    mean = math.fsum(words)/count
    x = [v-mean for v in words]
    if count & (count-1) == 0:
        power = [abs(v)**2 for v in _fft(x)[:count//2+1]]
    else:
        power = [abs(sum(v*cmath.exp(-2j*math.pi*i*k/count) for i, v in enumerate(x)))**2
                 for k in range(count//2+1)]
    if count % 2 == 0:
        power[-1] /= 2  # Nyquist has no negative-frequency partner.
    signal = power[fundamental]
    power[0] = power[fundamental] = 0.
    residual = math.fsum(power)
    if not signal or not residual:
        return dict(usable=False, reason="zero tone or residual power")
    sndr = 10*math.log10(signal/residual)
    spur = power.index(max(power))
    bins = [min(h*fundamental % count, -h*fundamental % count) for h in range(2, 6)]
    result = dict(usable=True, samples=count, bin=fundamental, frequency_Hz=fs_hz*fundamental/count,
                  sndr_dB=sndr, sfdr_dB=10*math.log10(signal/power[spur]), spur_bin=spur,
                  enob=(sndr-1.76)/6.02, h2_to_h5_bins=bins, snr_dB=None, thd_dBc=None)
    if len(set([0, fundamental, *bins])) != 6:
        result["harmonic_error"] = "Harmonics coincide with DC, signal or one another"
        return result
    harmonics = math.fsum(power[b] for b in bins)
    noise = math.fsum(v for i, v in enumerate(power) if i not in bins)
    if harmonics:
        result["thd_dBc"] = 10*math.log10(harmonics/signal)
    if noise:
        result["snr_dB"] = 10*math.log10(signal/noise)
    return result


def spectrum(frames, sine=True):
    """Keep the startup frame in the trace and use exactly the next N conversions."""
    count, fundamental = tone_plan(sine)
    if len(frames) != count+1 or not all(f["complete"] for f in frames[1:]):
        return {"usable": False}
    return coherent_spectrum([r["word"] for r in frames[1:]], 50e6, fundamental)
