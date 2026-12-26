# Virtuoso Circuit Skills

**English** · [简体中文](README.zh-CN.md) · [Get started](docs/START.md) · [13 example projects](examples/README.md) · [![Tests](https://github.com/w1213ph/virtuoso-circuit-skills/actions/workflows/check.yml/badge.svg?branch=main)](https://github.com/w1213ph/virtuoso-circuit-skills/actions/workflows/check.yml)

**An AI design system for analog and mixed-signal ICs in Cadence Virtuoso.**

Bring a design brief, a paper or an existing circuit. Work with an AI agent to choose a topology, size devices from your PDK and evaluate the design across corners in Spectre. Open the **editable transistor-level schematics, symbols and testbenches** in Virtuoso, change a load or a bias and rerun the measurement.

[![Four native Virtuoso designs with pre-layout results for a two-stage amplifier, an LDO, a Gilbert mixer and a SAR ADC](docs/showcase/circuits.png)](examples/README.md)

[▶ Watch the 72-second tour (MP4)](https://github.com/w1213ph/virtuoso-circuit-skills/raw/refs/heads/main/docs/showcase/walkthrough.mp4) · [Try it without Cadence](docs/START.md#try-it-offline) · [See the simulation results](docs/VALIDATION.md)

## From a design brief to a sizing decision

> Design a 1.8 V fully differential OTA in 180 nm CMOS. Drive 2 pF per output with more than 80 dB of DC gain. Check differential and common-mode loop stability across corners, then minimize worst-case quiescent power.

In the [two-stage OTA study](examples/smic18-ota-sizing/OTA.md), the agent used **8,688 simulated MOS operating points** to size eight candidates. Four met the targets across three corners. The lowest-power candidate delivered at least **81.97 dB** of loaded gain.

Then the input noise budget tightened to 40 µV RMS. Increasing channel length from 1.0 to 1.5 µm and resizing for the bias current brought the noise within budget. The extra 1.72 µW was modest. The gate area more than doubled.

| Across three operating conditions | Lower power | Lower noise |
|---|---:|---:|
| Worst input noise, 10 Hz to 100 kHz | 54.95 µV RMS | **39.85 µV RMS** |
| Maximum quiescent power | **22.30 µW** | 24.02 µW |
| Total transistor gate area | **49.05 µm²** | 108.75 µm² |

[See the input pair](examples/smic18-ota-sizing/input-pair.png) · [Follow the feedback path](examples/smic18-ota-sizing/ota.png) · [Inspect the loaded testbench](examples/smic18-ota-sizing/bench.png)

## A schematic you can read and reuse

The drawing follows the signal path. Matched devices line up, feedback stays visible and each block has a symbol that shows its function. In this [10 µA bias circuit](examples/smic18-mos-stages/BIAS.md), follow the startup path into a testbench that powers the circuit down and starts it again.

![Saved Virtuoso views of the current-source symbol, its transistor-level schematic and its restart testbench](docs/showcase/generation.gif)

## What a single performance number can hide

| Circuit | What the simulation revealed |
|---|---|
| [Voltage regulator](examples/smic18-mos-stages/README.md#直驱-ldo) | The loop had 72° phase margin at full load. A separate startup test caught the output rising before the reference turned on. |
| [Double-balanced mixer](examples/smic18-mos-stages/README.md#双平衡混频器) | Swapping the local oscillator inputs reversed the sign of the 1 MHz output. Its amplitude barely changed. |
| [10-bit, 50 MS/s SAR ADC](examples/monotonic-sar-adc/PROJECT.md) | A 420-MOSFET design passed all 1,024 code centers at nominal TT. A separate noise run exposed a [4 LSB error at a single switching event](examples/monotonic-sar-adc/liu/d3.svg). |

## How far can you take a design?

The goal is to help designers take a circuit from specification to tapeout. The current workflow covers **schematic design and pre-layout verification**, including operating points, PVT, mismatch and noise studies where documented. Layout, physical verification, parasitic extraction, post-layout simulation and final signoff remain separate stages.

[Start a design](docs/START.md) · [Connect Virtuoso](docs/START.md#what-you-need) · [Optional bridge](https://github.com/Arcadia-1/virtuoso-bridge-lite) · [Credits](NOTICE) · [GPL-3.0](LICENSE)
