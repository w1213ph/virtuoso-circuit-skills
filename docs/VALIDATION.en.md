# Reading the simulation evidence

[Home](../README.md) · [Run a first circuit](START.md#run-your-first-simulation) · [Agent benchmark](BENCHMARK.md) · [中文完整记录](VALIDATION.md)

Start with the schematic and its actual load. The table links each measurement to the circuit that produced it. Unless specified otherwise, the native cases use Virtuoso IC6.1.8, Spectre 15.1 and SMIC18. The open-process examples use Xschem and ngspice.

For the folded OTA, the [shared PSF ASCII reader](TOOLS.md) reproduced 485,884 selected values (including axes) from 70 saved analyses. This checks reader compatibility. It adds no new simulation corners. A separate drawing pass moved 19 body leads clear of device annotations. Inspecting the input pair at high zoom revealed a conflict hidden at page fit. Both the core and its testbench retained byte-identical SI netlists.

| Design question | Trace the result |
|---|---|
| Which OTA meets both the power and noise budget? | [Compare eight candidates and rebuild the two-loop testbench](../examples/smic18-ota-sizing/OTA.en.md). Tightening the input noise budget to 40 µV RMS changes the choice. |
| Does a stable LDO stay off before its reference starts? | [Check the startup fixture](#direct-drive-ldo). Full-load stability and early conduction use separate tests. |
| Does swapping LO polarity change conversion gain? | [Check the signed IF component](#gilbert-mixer) with a fixed output order. |
| Will a bias source escape the zero-current state? | [Disable startup in a control run](#self-starting-bias), then compare the final current separately. |
| Where did a 4 LSB error come from? | [Replay the SAR ADC](../examples/monotonic-sar-adc/PROJECT.en.md). Compare its noisy conversion to the quiet run at the same input phase. |

## Direct-drive LDO

[Regulator](../examples/smic18-mos-stages/ldo-core.png) · [Error amplifier](../examples/smic18-mos-stages/ldo-ea.png) · [Symbol](../examples/smic18-mos-stages/ldo-symbol.png) · [Load step](../examples/smic18-mos-stages/ldo-bench.png) · [Startup](../examples/smic18-mos-stages/ldo-start.png)

The error amplifier drives the PMOS pass gate. At TT, 27 °C and 1.8 V input, a 0.8 V reference and 10 kΩ / 20 kΩ divider set the target to 1.2 V. The external 22 nF capacitor has 0.1 Ω ESR.

| DC load | Output | Input current above load | Crossover | Phase margin |
|---|---:|---:|---:|---:|
| 10 µA | 1.21572 V | 51.30 µA | 36.25 kHz | 80.97° |
| 1 mA | 1.20864 V | 51.06 µA | 451.08 kHz | 72.01° |

Only the stability copy adds a series probe in the feedback path. For full load use [ldo-full.json](../examples/smic18-mos-stages/ldo-full.json). The stepping bench starts at light load, so its operating point reports the first row.

In [ldo-start.json](../examples/smic18-mos-stages/ldo-start.json), the supply rises over 0–10 µs and the reference over 15–25 µs. At 15 µs with a 120 kΩ load the pass gate is at 1.063 V and the output is already **0.58055 V**. Check enable sequencing if the load must stay off. A constant current sink during power-up can pull the unpowered output negative, which is why this bench uses a resistor.

[Native deck commands](../examples/smic18-mos-stages/README.md#直驱-ldo) · [Complete measurements](VALIDATION.md#直驱-ldo-的负载与启动)

The command `python demo.py ldo` compares a **different pair of SKY130 regulators**. At SS, 85 °C, 1.5 V, 10 µA, 47 nF and 0.1 Ω, phase margin changes from 1.15° with a buffer to 74.59° with direct drive. Use [the SKY130 project](../examples/sky130-ldo/README.md) for that comparison.

## Gilbert mixer

[Core](../examples/smic18-mos-stages/gilbert-n-core.png) · [Symbol](../examples/smic18-mos-stages/gilbert-n-symbol.png) · [Testbench](../examples/smic18-mos-stages/gilbert-n-bench.png) · [Terminal table](../examples/smic18-mos-stages/gilbert-n.json)

Run `python demo.py mixer` and inspect `build/mixer/drawing.json`. The input pair drives the switching quad. When LOP is high, the outer switches steer the RFP branch to IFN and RFN to IFP. A high LON reverses the routing. The two IF wires cross without a junction in the center.

The testbench applies 11 MHz RF and 10 MHz LO at 25 and 560 mV differential peak. Each side gets half the amplitude with opposite signs. After two common periods, integrate four whole periods. Hold **IFP − IFN** fixed while swapping the LO inputs. The 1 MHz cosine component goes from **+26.0205 to −26.0205 mV**. If the output labels are reversed too, the sign change disappears.

The 1 MHz magnitude is 26.027 mV, a voltage conversion gain of +0.3496 dB. Noise figure, compression, linearity and RF matching still require separate measurements. [Native run](../examples/smic18-mos-stages/README.md#双平衡混频器) · [Signed measurements](VALIDATION.md#双平衡混频器的极性)

## Self-starting bias

[Core](../examples/smic18-mos-stages/self-bias.png) · [Symbol](../examples/smic18-mos-stages/self-bias-symbol.png) · [Restart testbench](../examples/smic18-mos-stages/self-bias-bench.png) · [Terminal table](../examples/smic18-mos-stages/self-bias.json)

Start with `python demo.py bias`. Identify the two mirrors, the source degeneration resistors and the three startup devices in `build/bias/drawing.json`. The target is 10 µA into 60 kΩ in parallel with 100 fF. At 1.2 V the output should sit near 0.6 V.

- **Estimate the resistance.** At 10 µA the two unit ratios give an initial gate-voltage difference near 83 mV. Including the actual source-to-body bias and drain voltages reduces the required drop to about 65 mV, or 6.5 kΩ.
- **Follow the startup path.** A low NB lets MSP charge ST. MK then pulls PB down and MPL injects current into NB. As NB rises, MSN discharges ST and MK turns off.
- **Test the failure mechanism.** In a diagnostic run, force the low-current state and release it at 301 ns. With MK disabled the current stays near 8 pA. With startup active it enters the band in about 34 ns and peaks near 15.55 µA.
- **Measure absolute accuracy separately.** The nominal current is 10.129 µA and the circuit draws 36.77 µW including the load. The slow/cold and fast/hot combinations give 8.11 and 12.87 µA. Both miss a ±5% requirement.

### Run the restart bench

Use a [configured SMIC18 host](START.md#connect-virtuoso) with a fresh base library map that does not define `STAGE18_DEMO`. Replace the library path below with your own. Work from the repository root.

```sh
d=examples/smic18-mos-stages
python3 "$d/draw_stage.py" "$d/self-bias.json" --out work/bias --cds-lib /path/to/site/cds.lib
python3 "$d/draw_stage.py" --verify work/bias --decks work/bias-test
```

Put your site's Spectre includes for the chosen MOS and resistor sections in `work/bias-test/models.scs`. Run the generated circuit and pass the actual ASCII result path to the verifier.

```sh
(cd work/bias-test && spectre restart.scs -format psfascii -raw psf)
python3 "$d/draw_stage.py" --verify work/bias --psf work/bias-test/psf/power.tran.tran
```

After each power-up the verifier averages 1.7–1.9 µs from the start of the ramp and checks settling relative to that final value. Check the value itself against 9.5–10.5 µA. A restart can be fast and still produce the wrong current. [Detailed device study and control tests](../examples/smic18-mos-stages/BIAS.md)

## What was verified

`drawing.json` and `build.il` describe a proposed design. Native verification reads back device parameters, pins and terminal connections and checks SI exports. Human review still needs the saved core, symbol and actual parent. Offline replay checks selected archived measurements. A fresh simulation also needs the original models, corner, testbench, stimuli and solver settings.

These examples cover schematic design and pre-layout verification. They do not establish post-layout performance, silicon yield or an AI success rate on unseen circuits. [Full measurement archive](VALIDATION.md) · [Design comparison protocol](BENCHMARK.md)
