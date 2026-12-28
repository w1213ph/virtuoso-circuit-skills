# Virtuoso Circuit Skills

**English** · [简体中文](README.zh-CN.md) · [Get started](docs/START.md) · [Download v1.0](https://github.com/w1213ph/virtuoso-circuit-skills/releases/tag/v1.0) · [![Tests](https://github.com/w1213ph/virtuoso-circuit-skills/actions/workflows/check.yml/badge.svg?branch=main)](https://github.com/w1213ph/virtuoso-circuit-skills/actions/workflows/check.yml)

**Design analog and mixed-signal ICs with AI in Cadence Virtuoso.**

Start with a spec, a paper or an existing circuit. Work with your agent to choose a topology, size devices from your PDK and build **editable schematics, symbols and testbenches**. Compare designs across corners in Spectre and trace a missed target back to the devices that limit performance.

**Already using [Virtuoso Bridge](https://github.com/Arcadia-1/virtuoso-bridge-lite)?** Keep your connection. Bridge lets your agent operate Cadence. These skills guide the engineering decisions, from which topology to try to what to change when a design fails. You can also use a local shell or SSH.

[▶ 72-second tour](https://github.com/w1213ph/virtuoso-circuit-skills/raw/refs/heads/main/docs/showcase/walkthrough.mp4) · [13 engineering projects](examples/README.md) · [6 offline demos](docs/START.md#try-it-offline) · [Simulation evidence](docs/VALIDATION.en.md)

| [![Two-stage OTA](docs/showcase/ota.png)](examples/smic18-ota-sizing/OTA.en.md) | [![Direct-drive LDO](docs/showcase/ldo.png)](docs/VALIDATION.en.md#direct-drive-ldo) |
|:---:|:---:|
| [Two-stage OTA](examples/smic18-ota-sizing/OTA.en.md) · [Schematic](examples/smic18-ota-sizing/ota.png) · [Bench](examples/smic18-ota-sizing/bench.png) | [Direct-drive LDO](docs/VALIDATION.en.md#direct-drive-ldo) · [Schematic](examples/smic18-mos-stages/ldo-core.png) · [Bench](examples/smic18-mos-stages/ldo-bench.png) |
| [![Gilbert mixer](docs/showcase/mixer.png)](docs/VALIDATION.en.md#gilbert-mixer) | [![10-bit SAR ADC](docs/showcase/adc.png)](examples/monotonic-sar-adc/PROJECT.en.md) |
| [Gilbert mixer](docs/VALIDATION.en.md#gilbert-mixer) · [Schematic](examples/smic18-mos-stages/gilbert-n-core.png) · [Bench](examples/smic18-mos-stages/gilbert-n-bench.png) | [10-bit SAR ADC](examples/monotonic-sar-adc/PROJECT.en.md) · [Schematic](examples/monotonic-sar-adc/liu/dual-adc.png) · [Bench](examples/monotonic-sar-adc/liu/sine-bench.png) |

## From a design brief to a sizing decision

> Design a 1.8 V fully differential OTA in 180 nm CMOS. Drive 2 pF per output with more than 80 dB of DC gain. Check differential and common-mode loop stability across corners, then minimize worst-case quiescent power.

The [OTA study](examples/smic18-ota-sizing/OTA.en.md) used **8,688 simulated MOS operating points** to size eight candidates. Four passed the original tests at all three corners. The lowest-power choice delivered **81.97 dB minimum loaded gain**.

Tighten the input noise limit to **40 µV RMS** and only two candidates pass. Increasing channel length from 1.0 to 1.5 µm and resizing for the bias current cut the noise at a cost of 1.72 µW and more than twice the gate area. At 30 µV, none of the eight passed.

| Across three operating conditions | Lower power | Lower noise |
|---|---:|---:|
| Worst input noise, 10 Hz to 100 kHz | 54.95 µV RMS | **39.85 µV RMS** |
| Maximum quiescent power | **22.30 µW** | 24.02 µW |
| Total transistor gate area | **49.05 µm²** | 108.75 µm² |

[See the input pair](examples/smic18-ota-sizing/input-pair.png) · [Inspect the common-mode feedback](examples/smic18-ota-sizing/cmfb-detector.png) · [Check the symbol](examples/smic18-ota-sizing/ota-symbol.png)

**Can the agent distinguish delay from hysteresis?** [Compare eight Schmitt trigger designs on SKY130 and GF180](examples/cross-pdk-schmitt/README.md). All four approaches passed the same checks. The designs differed in gate area and hold current.

## A schematic you can read and reuse

The drawing follows the signal path. Matched devices line up, feedback stays visible and each block has a symbol that shows its function. In this [10 µA bias circuit](docs/VALIDATION.en.md#self-starting-bias), follow the startup path into a testbench that powers the circuit down and starts it again.

![Saved Virtuoso views of the current-source symbol, its transistor-level schematic and its restart testbench](docs/showcase/generation.gif)

## What a single performance number can hide

| Circuit | What the simulation revealed |
|---|---|
| [Cross-PDK current mirror](examples/cross-pdk-current-mirror/README.md) | Reusing SKY130 dimensions in GF180 missed a 40 ns startup target at 250 fF. Resizing from GF180 device data cut settling time from 41.31 to 37.91 ns. |
| [Voltage regulator](docs/VALIDATION.en.md#direct-drive-ldo) | The loop had 72° phase margin at full load. A separate startup test caught the output rising before the reference turned on. |
| [Double-balanced mixer](docs/VALIDATION.en.md#gilbert-mixer) | Swapping the local oscillator inputs reversed the sign of the 1 MHz output. Its amplitude barely changed. |
| [10-bit, 50 MS/s SAR ADC](examples/monotonic-sar-adc/PROJECT.en.md) | A 420-MOSFET design passed all 1,024 code centers at nominal TT. A separate noise run exposed a [4 LSB error at a single switching event](examples/monotonic-sar-adc/liu/d3.svg). |

## How far can you take a design?

The goal is to help designers take a circuit from specification to tapeout. The current workflow covers **schematic design and pre-layout verification**, including operating points, PVT, mismatch and noise studies where documented. Layout, physical verification, parasitic extraction, post-layout simulation and final signoff remain separate stages.

[Start a design](docs/START.md) · [Connect Virtuoso](docs/START.md#connect-virtuoso) · [Agent benchmark](docs/BENCHMARK.md) · [Credits](NOTICE) · [GPL-3.0](LICENSE)
