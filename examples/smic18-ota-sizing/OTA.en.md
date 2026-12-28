# Sizing a two-stage fully differential OTA

[Home](../../README.md) · [Setup](../../docs/START.md#connect-virtuoso) · [中文完整实验记录](OTA.md)

Drive **2 pF per output** from a 1.8 V supply. Target more than 80 dB of differential gain and at least 55° phase margin in both feedback loops. Of the candidates that meet the requirements, choose the one with the lowest worst-case quiescent power. Now add a 40 µV RMS input noise budget. Would you choose the same devices?

![The upper path carries the differential signal. The lower path returns the output common mode to the first stage.](ota.png)

## Follow the two loops

Read the [symbol](ota-symbol.png) in the [parent testbench](bench.png). The measured output is `OUTP − OUTN`. Set `BETA` to 0 for differential open-loop gain or 1 for a unity-feedback step. Keep the internal common-mode feedback loop closed.

1. The [NMOS differential pair](input-pair.png) steers a shared tail current. The two PMOS active loads share the gate node `PG`.
2. Each [second-stage PMOS](output.png) drives a common-source output with an NMOS sink. A series RC branch returns each output to its own driving gate. The [bias branch](bias-branch.png) sets the sink and tail voltages.
3. Two [sensing pairs](cmfb-pair.png) compare the outputs to the bench reference `VCM`. Their combined current adjusts `PG`. For stability, close both loops and move the measurement between the differential probe and [PCM in the common-mode path](ota-probe.png).

## Select the geometry

The [device sweep](README.md) covers 8,688 simulated MOS operating points. The sizing script uses TT current density to set widths and holds geometry fixed across corners. Four of eight designs passed the original tests. The power winner, `l100-i06-c275`, uses a 1.00 µm channel length and about 1.505 pF of compensation per side. Its input devices are 0.85 µm wide. The second-stage PMOS and NMOS widths are 10.10 and 2.65 µm.

| Aligned MOS, resistor and MIM corners | Gain at 1 Hz | Differential / common-mode phase margin | Supply power | 100 mV step, rise / fall settling |
|---|---:|---:|---:|---:|
| TT, 1.80 V, 27 °C | 82.10 dB | 65.53° / 72.43° | 22.05 µW | 0.422 / 0.423 µs |
| SS, 1.62 V, 85 °C | 81.97 dB | 67.24° / 74.60° | 16.42 µW | 0.558 / 0.557 µs |
| FF, 1.80 V, −40 °C | 82.03 dB | 61.12° / 68.16° | 22.30 µW | 0.346 / 0.345 µs |

The input common mode is 0.6 × VDD and the output target is 0.5 × VDD, with up to 25 mV of static error. Check saturation headroom on all 18 MOSFETs. Settling requires the output to enter and stay within ±1 mV in 1 µs. The separate 20 mV common-mode step uses a ±2 mV band. Supply power includes both sensing pairs and the bias branch. The bench provides the common-mode reference.

![Measured differential step responses at two compensation values and the two loop crossovers](response.png)

At TT, shrinking each compensation capacitor to about 0.509 pF leaves gain at 82.10 dB. Differential phase margin drops to 42.94° and overshoot rises from 3.91 to 25.06 mV. A gain-only check would accept this design.

## Change the noise budget

Integrate input-referred noise from 10 Hz to 100 kHz in each corner. Two of the eight designs meet **40 µV RMS** as well as the original tests. The lower-power choice now uses 1.50 µm channels and widths recalculated from measured current density.

| Worst result across corners | Original choice | Noise-constrained choice |
|---|---:|---:|
| Input noise, worst at SS | 54.95 µV RMS | 39.85 µV RMS |
| Supply power | 22.30 µW | 24.02 µW |
| Total MOS gate area | 49.05 µm² | 108.75 µm² |

[Inspect all eight candidates](noise-review.json). For the original design the MIM plates alone total 1,512.50 µm² and the resistor strips total 4,193.70 µm². The bias resistor dominates that estimate. Layout area also depends on spacing, routing and matching.

## Build and verify

Use a [configured Linux host](../../docs/START.md#connect-virtuoso) with Virtuoso, SI, Spectre, Maestro and a licensed SMIC18 PDK. The recorded environment used SMIC18 V1.11_3 and `n18`, `p18`, `rhrpo` and `mim2` devices. Keep `FDOTA18_BENCH` out of the base library map. Copy the [site template](../../skills/paper-to-virtuoso/assets/smic18-site.example.json) to `cadence.local.json` and set your paths and PDK revision. Relative paths for the model and library map start at the configuration file. For a smaller workspace, keep `examples/smic18-ota-sizing` and `skills/paper-to-virtuoso` in their original positions. Run from the root.

```sh
python3 examples/smic18-ota-sizing/ota.py run --config cadence.local.json --out work/fdota
python3 examples/smic18-ota-sizing/ota.py verify --config cadence.local.json --out work/fdota
sh work/fdota/open.sh
```

The first command characterizes devices, builds the candidates and saves Maestro tests for the original power winner. Verification recomputes the selection and checks `work/fdota/summary.json`. The viewer opens the top schematic, symbol and parent. Under `FDOTA18_BENCH`, open `TB_FDOTA18_OTA / maestro` for gain, operating point, both stability tests and the transient. The noise study is a separate [follow-up experiment](noise-review.json).

If the archive moved, pass `--recorded-out /original/absolute/fdota` to `verify` along with the current `--out`. Only the saved signal include is compared against the old location. Evidence is read from the current archive. Model paths, hashes, probe identities, saved expressions and measurements must still match. Check old launcher paths before opening a moved project.

The corner table covers three operating conditions. Before reusing this circuit, check [headroom](headroom-review.json), [local mismatch](robust-review.json) and [trim range](TRIM.md) against the required signal swing and common-mode range.
