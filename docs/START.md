# Start a circuit project

[Home](../README.md) · [中文使用指南](BEGINNER.md) · [Examples](../examples/README.md)

**Using the [v1.0 download](https://github.com/w1213ph/virtuoso-circuit-skills/releases/tag/v1.0)?** Extract the full ZIP, then open `docs/showcase/index.html` in a browser. The tour, full-resolution schematics, testbenches and measurement notes work offline.

## Start with a conversation

Give your coding agent access to the [whole repository](https://github.com/w1213ph/virtuoso-circuit-skills/archive/refs/heads/main.zip). Open the extracted folder and tell it what the signal comes from and where it goes. A first message can be as simple as this.

> Read AGENTS.md. I need a low-power sensor amplifier to drive a switched-capacitor ADC. Compare two topologies for my PDK. Derive a settling budget from the acquisition window and check the worst case with the sampling switch and load connected.

Your agent can help you estimate the gain from the sensor range and the ADC input range. A sampling capacitor also draws charge when the sampling switch closes. Ask the agent to show how close the output gets to its final value by the time that switch opens. [See a driver under load](../examples/sky130-adc-driver/README.md).

If you have a paper, share the figure and the measurements you want to reproduce. For an existing circuit, point to the saved library, cell, view and testbench. Keep the original intact and work in a separate test library.

## Try it offline

With Python 3.9+ installed, open a terminal in the extracted folder. Alternatively, clone the repository.

```sh
git clone https://github.com/w1213ph/virtuoso-circuit-skills.git
cd virtuoso-circuit-skills
```

Run `python demo.py` to see the menu or choose one of the commands below. All six work without Cadence, process models or third-party Python packages.

| Try this | What to look for |
|---|---|
| `python demo.py symbols` | Open the 18 SVG previews in `build/symbols`. Identify the amplifier, mixer and switches by their shape and pins. |
| `python demo.py ota` | Inspect the folded-cascode amplifier draft in `build/ota`. Compare it with the [saved native view](../examples/smic18-mos-stages/folded-n-core.png). |
| `python demo.py bias` | Follow the startup devices from `build/bias/drawing.json` to the [restart bench](../examples/smic18-mos-stages/self-bias-bench.png). |
| `python demo.py mixer` | Check the RF, oscillator and output polarities in `build/mixer` against the [symbol](../examples/smic18-mos-stages/gilbert-n-symbol.png). |
| `python demo.py ldo` | Compare the same load in two archived SKY130 regulator designs. Find the phase margin that changes from 1.15° to 74.59°. |
| `python demo.py sar` | Recompute the spectrum and trace frame 15988 from code 875 back to the [two D3 bottom plates](../examples/monotonic-sar-adc/liu/d3.svg). The expected code was 871. |

For a second drawing, use a new folder, for example `python demo.py mixer --out build/mixer-2`. The drafts contain a plan and a SKILL script. Creating editable Virtuoso views requires your local PDK. The LDO and SAR demonstrations analyze saved simulation data and support `--json`.

## What you need

| Goal | Requirements |
|---|---|
| Read the examples or discuss specifications | A browser or an agent with permission to read this repository. The agent can translate the detailed Chinese lab notes. |
| Simulate with an open process | Follow the [SKY130 current mirror](../examples/sky130-current-mirror/README.md) on Linux with Xschem, ngspice and the open models. |
| Create native Cadence designs | Provide your licensed Virtuoso, Spectre, PDK, models and library mapping. Use a local shell, SSH or the optional [Arcadia-1/virtuoso-bridge-lite](https://github.com/Arcadia-1/virtuoso-bridge-lite) connection. [Connection setup](SETUP.md#4-接通你自己的-virtuoso) |

Before a native run, have the agent check the actual device terminals, model sections and writable test library. Afterward, ask it to open the schematic, its symbol and a testbench using that symbol. Verify a result from a saved waveform. Keep the selected sizes, limits, failed conditions and rerun instructions with the design.

The [engineering audit](ENGINEERING_AUDIT.md) and [validation records](VALIDATION.md) document Virtuoso IC6.1.8 and Spectre 15.1 with SMIC18, and Xschem 3.4.4 and ngspice 39.3 with open processes. These are recorded environments. The project has no controlled comparison of AI model versions. The [tour](showcase/walkthrough.mp4) and [animation](showcase/generation.gif) use saved native views and measurements.

[Agent instructions](../AGENTS.md) · [Tool index](TOOLS.md) · [Design evidence](VALIDATION.md)
