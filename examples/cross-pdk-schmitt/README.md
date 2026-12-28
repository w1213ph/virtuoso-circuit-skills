# Is the switching window real?

[中文复盘](#中文复盘) · [Four trial records and controls](results.json) · [Exported device and bench statements](data/export.txt)

An ordinary SKY130 inverter appeared to have a **0.272 VDD** hysteresis window on a loaded 10 ns ramp. It shrank to **0.023 VDD** at 400 ns. Approaching the same half-supply input from opposite rails left the same output state. The GF180 control behaved similarly (0.237 → 0.022). Propagation delay can look like hysteresis.

![GF180 input stack with a cross-connected feedback device and a switched bypass around the diode](core.png)

Follow the GF180 circuit from IN to SENSE. XNF connects N_TAP to P_TAP when SENSE rises. XND is diode-connected. XNS bypasses it under control of Q1, the first inverter output. The second inverter drives the load. Compare the [alternative SKY130 design](stack.png) where Q1 drives two parallel feedback devices and three input devices share the lower path below N_TAP.

## Build the editable views

From this directory, use a fresh destination for each run. Generating the schematic, [symbol](symbol.png) and parent takes only Python. To simulate, install Xschem and ngspice with the standard Xschem device library and prepare the pinned models once. The model preparation commands download inputs unless you supply local source trees.

```sh
python -B -S trigger.py data/tools-gf180.json --process gf180 --out views
python -B -S -c "import trigger as t; t.transfer_models.prepare(t.Path('gf-models').resolve())"
python -B -S trigger.py data/tools-gf180.json --process gf180 --models gf-models --corner ff --out gf-ff
python -B -S ../sky130-current-mirror/fetch_models.py --out sky-models
python -B -S trigger.py data/full-sky130.json --process sky130 --models sky-models --out sky-tt
```

Open `TB_SC10_TRIGGER.sch` with the generated directory on `XSCHEM_LIBRARY_PATH`. The PWL source carries every knot. Try `--load-ff 185 --fast-ns 11 --slow-ns 520` in a new folder. Keep the process paired with its matching input file. For another circuit supply explicit four-terminal devices, dimensions in µm and `--drive` with its input net. The renderer covers complementary input stacks, cross or parallel feedback, selected diode branches and inverter chains. Other structures require manual review.

![Editable testbench with a PWL input, actual supply and capacitive load](parent.png)

The simulation path exports the parent through Xschem, checks its exact load, waveform, terminal order, model and geometry, then runs the exported circuit. Inspect `summary.json` for switching levels, delays, settled holds, energy and per-device operating-point W/L converted from metres. Keep the model conventions separate. SKY130 uses model scaling and GF180 uses explicit length and area suffixes. See the [model locks and migration notes](../cross-pdk-current-mirror/README.md).

## SC-10 results

Four fresh contexts used the same model and TT simulation service. Each had 900 seconds including waits and used 17 design pairs over five batches (34 TT simulations). No human hints. After submission, each final pair received a new TT run and two withheld conditions per process. **All four passed 6/6.** One trial per group cannot establish a general advantage. File access was separated by instruction. The two waves compared text with tools, then full with plain. Tools included code comments and machine-readable examples. Access does not prove use. Token counts and monetary costs were unavailable.

| Available material | First TT passes | Failed TT candidates | Seconds | ΣWL (µm²) | TT hold current (µA) |
|---|---:|---:|---:|---:|---:|
| Plain | 2/2 | 5 + 4 | 390 | 1.275 / 1.710 | 6.32 / 11.23 |
| Full project | 2/2 | 3 + 2 | 430 | 2.980 / 3.384 | 1.58 / 7.53 |
| Markdown only | 1/2 | 0 + 2 | 287 | 1.098 / 2.024 | 11.65 / 30.49 |
| Tools and examples | 2/2 | 4 + 2 | 445 | 1.110 / 2.210 | 11.65 / 16.88 |

Pairs are SKY130 / GF180. The text group's first GF180 design missed the rising threshold and window. The full group also had one rejected batch for malformed connections before simulation. It used more gate area for lower hold current than plain. ΣWL excludes diffusion, contacts and routing.

| Condition | °C | Supplies (V) | Load (fF) | Fast / slow ramps (ns) |
|---|---:|---:|---:|---:|
| TT | 27 | 1.80 / 3.30 | 150 | 10 / 400 |
| SS | 85 | 1.62 / 2.97 | 205 | 12 / 620 |
| FF | −40 | 1.80 / 3.30 | 95 | 8 / 320 |

At each ramp require one output half-supply crossing with correct polarity and endpoints within 10% of the rails. Fast delay from the input midpoint must be 0–6.5 ns. On slow ramps the rising and falling input fractions must be 0.55–0.68 and 0.265–0.44 with a difference of 0.17–0.34. Approach half supply from each rail and hold for 180 ns. Over the last 40 ns require the high state ≥0.8 VDD, low ≤0.2 VDD and maximum absolute supply current ≤130 / 245 µA. Gate area limits were 4.8 / 7.5 µm². Finite retention cannot prove indefinite bistability.

**Separate post-trial reconstruction.** One renderer built all eight designs after scoring. Xschem 3.4.4 and ngspice 39 reproduced every verdict across 24 runs with 522 W/L values read back. Two FF thresholds moved slightly relative to the original flat decks. Reordering only the flat MOS statements into export order reproduced all 24 sets of native metrics at six decimals. [Recorded differences](results.json) list direct and exported values side by side under `order_effects`. The original scores stand. These are deterministic open-model pre-layout tests. No Virtuoso CDF, mismatch, layout or silicon claims.

## 中文复盘

普通反相器带载后也能测到明显的快扫窗口。先放慢输入，再分别从高低电平回到同一个输入电压，比较保持末段的最差输出和电源电流。只看两次翻转的间距，容易把延迟误当成迟滞。

四组在两个工艺的 TT、SS、FF 都通过。完整组的中点保持电流更低，原始组占用的栅面积更小、交卷更早。每组只有一次独立作答，无法从这次实验推断哪种资料更有效。原始答卷只提交电路和尺寸。上图由赛后统一绘图器根据连接生成，不能用来给参赛者的画图能力排名。

按上方命令可先离线生成图纸。核对 SENSE、Q1 和反馈管实际端子，再看带载父级。复跑需要独立准备两个工艺的锁定模型。原始成绩、首次失败、独立复测和语句顺序对照见[脱敏数据](results.json)。
