# Choose a circuit

[English home](../README.md) · [中文首页](../README.zh-CN.md) · [按失效现象找案例](../skills/paper-to-virtuoso/references/case-index.md)

For a first run, [try a demo](../docs/START.md#try-it-offline) or run `python demo.py` from the repository root. Each project links to its inputs, tools and validation results. Detailed lab notes are mainly in Chinese.

## Cadence Virtuoso and Spectre

| Design question | Project | First evidence to inspect |
|---|---|---|
| Why did an ADC miss by four codes? | [Monotonic SAR ADC](monotonic-sar-adc/README.md) | [10-bit design](monotonic-sar-adc/PROJECT.md) · [D3 waveforms](monotonic-sar-adc/liu/d3.svg) |
| How do device choices affect speed, energy and kickback? | [Dynamic comparator](dynamic-comparator/README.md) | [Sizing study](dynamic-comparator/SIZING_STUDY.md) |
| How do I trade gain against power? | [Two-stage differential OTA](smic18-ota-sizing/README.md) | [Sizing and stability](smic18-ota-sizing/OTA.md) · [Offset trim](smic18-ota-sizing/TRIM.md) |
| Will an on-chip bias restart under load? | [MOS stages and automatic drawing](smic18-mos-stages/README.md) | [Self-starting bias](smic18-mos-stages/BIAS.md) · [Reference buffer](smic18-mos-stages/REFERENCE.md) |
| How do I build my first loaded branch? | [8 µA ADC bias](smic18-bias-mirror/README.md) | Choose the PDK devices and inspect the bench. |
| How should a small analog stage read? | [Six-transistor OTA](engineering-ota/README.md) | Follow the differential branches into their load. |
| How should symbols fit a large hierarchy? | [CTDSM18](ctdsm18/README.md) | [Top-level wiring](../docs/images/top-schematic.png) · [OTA symbol](../docs/images/ota-symbol.png) |

## Open PDKs and ngspice

| Design question | Project |
|---|---|
| Can I build and simulate a small circuit from scratch? | [First SKY130 current mirror](sky130-current-mirror/README.md) |
| Which sizes need to change across processes? | [SKY130 and GF180 current mirrors](cross-pdk-current-mirror/README.md) |
| Will the driver settle before the switch opens? | [ADC sampling driver](sky130-adc-driver/README.md) |
| How does a bootstrapped switch behave during sampling? | [Bootstrap switch](sky130-bootstrap-switch/README.md) |
| Which loads compromise regulator stability? | [LDO](sky130-ldo/README.md) |
| Do all four gain settings work at the receiver? | [Programmable gain stage](sky130-programmable-gain/README.md) |

For a new design, keep the full repository available to the agent. Start at [AGENTS.md](../AGENTS.md) and give it your PDK, supply, signal range, load and the measurement that decides success.
