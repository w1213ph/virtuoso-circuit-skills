"""Compatibility imports and the local comparator transient deck."""
import sys
from pathlib import Path

_SHARED = Path(__file__).resolve().parents[2] / "skills/paper-to-virtuoso/scripts"
if str(_SHARED) not in sys.path:
    sys.path.insert(0, str(_SHARED))

# Archived mismatch replays import _draws to check a non-default sample ID.
from spectre_backend import (_draws, execute, mismatch_analysis, mismatch_traces, noise_readback,
                              read_json, reference_draw, run_analysis, run_spectre,
                              sampled_vectors, save_json, sha256, transient_noise)

TRANSIENT = """simulator lang=spectre
global 0
parameters VDDVAL={vdd_V:g} VCM={vcm_V:g} VDIFF={delta_mV:g}m RSRC=1k CLVAL={cload_fF:g}f TRSUP={ramp_ns:g}n
include "{model}" section={corner}
simulator lang=spectre
{native}
opt options temp={temp_C:g} reltol=1e-5 vabstol=1e-7 iabstol=1e-13
saveOptions options save=selected
save VDD CLK INP INN SRC_P SRC_N OUTP OUTN VSUP:p VCLK:p XDUT.XP XDUT.XN XDUT.TAIL
tran tran stop=39n maxstep=5p strobeperiod=5p strobeoutput=strobeonly errpreset=conservative
"""
