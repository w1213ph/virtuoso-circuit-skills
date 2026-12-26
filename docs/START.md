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
| Inspect measurements | Open the [English evidence guide](VALIDATION.en.md) to find the exact circuit, test conditions, results and limits. |
| Simulate an open PDK | [Build a 10 µA mirror](#run-your-first-simulation) on Linux with Xschem, ngspice and SKY130. |
| Create editable Cadence designs | [Connect your site](#connect-virtuoso) and run the [fully differential OTA](../examples/smic18-ota-sizing/OTA.en.md#build-and-verify). |

## Run your first simulation

Which transistor length will keep mirror error below 5% over a 0.40–1.20 V output swing? Run the following from the repository root in a Linux terminal. The [Debian workflow](../.github/workflows/sky130-prelayout.yml) uses Git, CA certificates, Python 3, Xschem and ngspice. On Debian 13, an administrator can install them with `apt install git ca-certificates python3 xschem ngspice`. The first run fetches and checks pinned SKY130 model files.

```sh
python3 examples/sky130-current-mirror/run.py --out work/mirror
```

Look for `completed` in `work/mirror/status.json`. The run characterizes the transistors, creates two editable designs and simulates their exported netlists. The report in `work/mirror/RESULTS.md` is in Chinese. Compare your measurements with the [archived data](../examples/sky130-current-mirror/measurements.json) using this English key.

| Two matched NMOS devices, W × L each | Maximum current error over three corners | Longest settling time | Combined gate area |
|---|---:|---:|---:|
| 3.45 × 0.50 µm | 6.328% | 11.71 ns | 3.45 µm² |
| 7.10 × 1.00 µm | 4.859% | 15.11 ns | 14.20 µm² |

In the [core](../examples/sky130-current-mirror/images/mirror.png), the diode-connected input device sets the common gate voltage. The second transistor sinks the output current. Check the [bench](../examples/sky130-current-mirror/images/testbench.png) before interpreting the timing. The 100 fF load is on **IREF**. The bench holds IOUT at 0.80 V and starts the clock when the 10 µA reference reaches 99%. Both designs settle within 1% of their own final currents in under 200 ns. Only the longer devices pass the accuracy test at TT, SS and FF. If your application has a shorter acquisition window, change the timing requirement before choosing a size.

The simulation can run without a desktop. On a graphical Linux host, open the saved views one at a time.

```sh
sh work/mirror/candidate/open.sh core
sh work/mirror/candidate/open.sh symbol
sh work/mirror/candidate/open.sh bench
```

If the run stops, check model access, executable paths and the last log before retrying in a fresh output directory. [Recorded runs](https://github.com/w1213ph/virtuoso-circuit-skills/actions/workflows/sky130-prelayout.yml) · [Detailed Chinese walkthrough](../examples/sky130-current-mirror/README.md)

## Connect Virtuoso

1. **Choose a connection.** Keep an existing [Virtuoso Bridge Lite](https://github.com/Arcadia-1/virtuoso-bridge-lite) setup, or use a local shell or SSH on your CAD host. Bridge gives the agent access to Cadence. The workflows in this repository use that access to examine devices, draw circuits, run tests and interpret the results. The native example commands below run in a shell on the CAD host.
2. **Check the site before writing.** Use a separate working directory and session. In the site's configured Linux shell, run `command -v virtuoso si spectre`. Confirm you can open a PDK symbol read-only, inspect the pin names and effective parameters, and resolve the correct model sections. The path check alone says nothing about license availability.
3. **Configure one example.** For the SMIC18 OTA or SAR, save a private copy of [cadence.example.json](../examples/smic18-bias-mirror/cadence.example.json) at the repository root as `cadence.local.json`. Set `cds_lib` to your base library map, `model_file` to your Spectre model library, and `pdk_library` and `pdk_revision` to the installed values. Use absolute paths for site files. Set the three executables if your shell uses wrappers. Keep credentials and licensed files outside the repository.
4. **Verify one design first.** Pick the [OTA](../examples/smic18-ota-sizing/OTA.en.md#build-and-verify) or [SAR ADC](../examples/monotonic-sar-adc/PROJECT.en.md#rebuild-one-operating-point). The scripts create a new library. Start with a base map free of the example library name. If your process differs, map the devices, parameters and model sections and repeat sizing before attempting a port.

Before a native run, have the agent check the actual device terminals, model sections and writable test library. Afterward, ask it to open the schematic, its symbol and a testbench using that symbol. Verify a result from a saved waveform. Keep the selected sizes, limits, failed conditions and rerun instructions with the design.

The [engineering audit](ENGINEERING_AUDIT.md) and [validation records](VALIDATION.md) document Virtuoso IC6.1.8 and Spectre 15.1 with SMIC18, and Xschem 3.4.4 and ngspice 39.3 with open processes. These are recorded environments. The project has no controlled comparison of AI model versions. The [tour](showcase/walkthrough.mp4) and [animation](showcase/generation.gif) use saved native views and measurements.

[Agent instructions](../AGENTS.md) · [Tool index](TOOLS.md) · [Design evidence](VALIDATION.en.md) · [Agent benchmark](BENCHMARK.md)
