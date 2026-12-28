"""Project coherent differential tones from the checked native mixer bench."""
import cmath
from fractions import Fraction
import math

import sys
from pathlib import Path

_SHARED = Path(__file__).resolve().parents[2] / "skills/paper-to-virtuoso/scripts"
if str(_SHARED) not in sys.path:
    sys.path.insert(0, str(_SHARED))
from spectre_psf import scalar_sweep


def grid(plan, bench):
    if plan["topology"] != "gilbert":
        raise ValueError("Expected a double-balanced mixer bench")
    # Work with the frequencies actually written into the sine sources.
    rf, lo = (Fraction(f"{bench[k+'_MHz']*1e6:.12g}") for k in ("rf", "lo"))
    ratio = rf/lo
    a, b = ratio.numerator, ratio.denominator
    if abs(a-b) in (0, a, b):
        raise ValueError("The difference tone coincides with DC or an input")
    # Use two common periods for settling and four complete periods for the DFT.
    # Bound the generated run when decimal inputs have a very long beat period.
    steps = 128*max(a, b)
    if 6*steps > 1_000_000:
        raise ValueError("Choose commensurate tones or design a custom transient window")
    period = float(a/rf)
    nets = [*plan["signals"], *plan["nets"]["lo"], *plan["outputs"]]
    return nets, a, b, period, steps


def analysis_decks(plan, bench, native):
    nets, _, _, period, steps = grid(plan, bench)
    dt = period/steps
    head = ('simulator lang=spectre\nglobal 0\ninclude "models.scs"\nsimulator lang=spectre\n'
            'opt options temp=27 reltol=1e-5 vabstol=1e-7 iabstol=1e-13\n')
    analysis = ('\nsaveOptions options save=selected\nsave '+' '.join(nets)+'\n'
                f'tran tran stop={6*period:.15g} maxstep={dt:.15g} strobeperiod={dt:.15g} '
                'strobeoutput=strobeonly errpreset=moderate\n')
    return {"conversion": head+native+analysis}


def measure(plan, bench, text):
    """Report signed cosine coefficients as well as peak amplitudes. LO order matters."""
    nets, a, b, period, steps = grid(plan, bench)
    if not text.rstrip().endswith("\nEND"):
        raise ValueError("Incomplete PSF ASCII transient")
    traces = scalar_sweep(text, "time", nets)
    t = traces["time"]
    dt = period/steps
    if (len(t) not in (6*steps+1, 6*steps+2) or abs(t[-1]-6*period) > dt*1e-5 or
            any(abs(x-i*dt) > dt*1e-5 for i, x in enumerate(t[:6*steps+1]))):
        raise ValueError("Expected all six coherent periods at the requested strobe interval")
    start, stop = 2*steps, 6*steps
    for offset, role, cycles, key in ((0, "rf", a, "common_mode_V"), (2, "lo", b, "lo_common_mode_V")):
        for leg in range(2):
            net = nets[offset+leg]
            peak = (1-2*leg)*bench[role+"_peak_mV"]*.0005
            error = max(abs(traces[net][i]-bench[key]-peak*math.sin(math.tau*cycles*i/steps))
                        for i in range(start, stop))
            if error > abs(peak)*1e-4:
                raise ValueError("Check drive, common mode and polarity of "+net)

    def project(offset, cycles):
        pos, neg = (traces[k] for k in nets[offset:offset+2])
        return 2*sum((pos[i]-neg[i])*cmath.exp(-1j*math.tau*cycles*i/steps)
                     for i in range(start, stop))/(stop-start)

    rf, lo = abs(project(0, a)), abs(project(2, b))
    diff, total = project(4, abs(a-b)), project(4, a+b)
    return dict(output_order=nets[4:], samples=stop-start, rf_peak_mV=1000*rf, lo_peak_mV=1000*lo,
                if_Hz=abs(a-b)/period, if_peak_mV=1000*abs(diff), if_cos_mV=1000*diff.real,
                sum_Hz=(a+b)/period, sum_peak_mV=1000*abs(total), sum_cos_mV=1000*total.real,
                conversion_dB=20*math.log10(abs(diff)/rf) if diff else None)
