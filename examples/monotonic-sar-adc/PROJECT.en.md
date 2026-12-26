# From Liu's monotonic switching paper to a 10-bit SAR ADC

[Home](../../README.md) · [Original JSSC paper](https://doi.org/10.1109/JSSC.2010.2042254) · [中文完整记录](PROJECT.md) · [Top-level symbol](liu/symbol.png) · [Sine testbench](liu/sine-bench.png)

Can a 50 MS/s design read all 1,024 nominal code centers correctly and still miss a conversion by 4 LSB? The two tests exercise different failure mechanisms. Start with the 420-MOSFET dual-rail implementation, then follow a single conversion into its capacitive DAC.

![Differential sampler, comparator, asynchronous controller and two banks of MIM capacitors](liu/dual-adc.png)

## Inspect a conversion

Use Python 3.9+ from the repository root. The first command replays the saved high-frequency record with transient noise. The second compares the archived runs. Neither requires a PDK.

```sh
python demo.py sar
python examples/monotonic-sar-adc/liu.py records --table
```

The 32,768-sample record gives **60.68 dB SNDR and 83.92 dB SFDR**. Frame 15988 should read 871. It reads 875. Use the [20 ps samples](liu-d3.csv) and align the two traces at the seventh `VALID` crossing, with each run using its own time origin.

![Comparison of D3 regeneration, write signals and bottom plates in quiet and noisy runs](liu/d3.svg)

| Same input phase | BITIN / DINN at +140 ps | D3 bottom plates BP / BN at +500 ps |
|---|---:|---:|
| Without transient noise | 0.000 / 1.194 V | 1.013 / 0.001 V |
| With transient noise | 1.183 / 1.190 V | 0.004 / 0.003 V |

In the noisy trace both write signals exceed 0.96 V. **Both bottom plates discharge.** A check on just the falling plate would miss the loss of differential voltage. The missing step is close to the ideal 4 LSB weight, but the comparator decision also differs. Inspect both top plates and later decisions before assigning the entire code error to one cause. [All observed overlaps](liu-overlap.csv)

## Read the architecture

```sh
python examples/monotonic-sar-adc/liu.py ideal
python examples/monotonic-sar-adc/liu.py draft --dual --oa work/dual-draft
```

1. Find `example_725` in the ideal conversion. With VIP = 0.80849609375 V and VIN = 0.39150390625 V, the first decision is 1. Discharging the largest positive-side switched capacitor lowers its ideal top plate by 0.5 V. Ten comparisons and nine switches produce `1011010101`. The last bit is read directly.
2. Open `work/dual-draft/drawing.json` and find `LIU10_ADC`. `XIN` samples the inputs, `XCMP` produces OP, ON and VALID, and `XSAR` returns the comparator clock and drives nine controls on each side. The dual-rail design has 18 native schematics and 17 symbols. The draft describes the intended views.
3. In the [testbench](liu/mim-bench.png), SAMP is high for 4 ns of each 20 ns frame. Capture the input at its falling edge. Check STEP after each VALID and verify DONE and the output about 0.25 ns before the next frame. By then the staircase source can already have moved to the next level.

## Keep the implementations separate

| Circuit and conditions | Recorded observation | What remains open |
|---|---|---|
| 420 MOSFETs, dual rail, TT, fixed 1.013 V reference | [1,024/1,024 nominal centers](liu-centers.csv). The noisy tone above used a 1.9 Vpp differential input near 10 MHz. | The long records use four ideal coupling capacitors. [Coupling tests](liu-coupling.csv) and [mismatch samples](liu-statistical.csv) expose sensitivity. |
| 459 MOSFETs, S7 timing, eight fine units, no separate VCAL, sample 26041, fixed trim K = −1 | [1,016/1,024 centers](s7-centres.csv) correct in increasing order. Every conversion finished on time. Eight were low by one code. [Three 512-point tones](s7-tones.csv) gave 60.31, 60.00 and 60.13 dB SNDR without transient noise. | External 1.009 V through 5 Ω into 2 pF, TT at 27 °C. Other samples include trim saturation. The center sweep alone cannot establish DNL, INL or yield. |

The project implements the switching principle in SMIC18. The measurements here are pre-layout simulations. For a comparison with silicon, account for process, source and driver losses, bandwidth, calibration, noise settings and record length. [S7 conditions and counterexamples](PROJECT.md#s7-的全码与频谱)

## Rebuild one operating point

Use the [native setup guide](../../docs/START.md#connect-virtuoso) on a Linux host with licensed SMIC18 models. Use a fresh workspace whose library map does not already define `LIU10_DEMO`. The commands below assume the default PDK library name. If yours differs, pass the installed name via `--pdk` to the offline verification and replay commands.

```sh
sar=examples/monotonic-sar-adc/liu.py
python3 "$sar" build --dual --site cadence.local.json --oa work/dual
python3 "$sar" verify --dual --oa work/dual
python3 "$sar" run --dual --site cadence.local.json --oa work/dual --case anchor --out work/point
python3 "$sar" replay --dual --oa work/dual --case anchor --out work/point
```

`build` creates the library, checks and saves the views, reads back connections and effective CDF parameters, and exports the core and testbench with SI. From `work/dual`, start a separate Virtuoso session and enter `load("open.il")` in the CIW for a read-only inspection. Check the symbol in the parent, then compare the exported pin order with the child instances.

`run` uses the saved SI exports. Re-export after any edit. Keep the result directory intact so `replay` can recheck dependencies, logs and raw data. The anchor run checks one condition. The [full experiment list](PROJECT.md#用真实工艺重建和复测) gives the longer runs.

[Circuit definitions](liu_circuit.py) · [Drawing code](liu_views.py) · [Measurements](liu_sim.py)
