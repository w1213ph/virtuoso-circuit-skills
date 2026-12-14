# 用 AI 配置 Virtuoso，设计模拟与混合信号电路

给 AI Agent 一句需求、一张论文电路图或已有的设计。让它读取实际工艺库，选择器件和尺寸，在 Cadence Virtuoso 中搭建**可编辑的原理图、symbol 和测试台**，再用 Spectre 做前仿真，找出限制性能的器件和工况。

> **[打开开发版](https://github.com/w1213ph/virtuoso-circuit-skills/tree/codex/prelayout-voltage-evidence)** · [下载开发版 ZIP](https://github.com/w1213ph/virtuoso-circuit-skills/archive/refs/heads/codex/prelayout-voltage-evidence.zip) · [C.-C. Liu 10 位 SAR ADC](https://github.com/w1213ph/virtuoso-circuit-skills/blob/codex/prelayout-voltage-evidence/examples/monotonic-sar-adc/PROJECT.md) · [原理图绘制 Skill](https://github.com/w1213ph/virtuoso-circuit-skills/blob/codex/prelayout-voltage-evidence/skills/virtuoso-schematic/SKILL.md)
>
> 当前是 `main`。下方展示的新版 OTA 图纸、SAR 整机和专用绘图工具来自开发分支。要在本地复现，请下载开发版。

| 想做什么 | 从这里开始 |
|---|---|
| 先看示例 | [下载 8 µA 偏置工程](https://github.com/w1213ph/virtuoso-circuit-skills/releases/download/adc-bias-first-use-v1/adc-bias-275ff.zip)，解压后用浏览器打开 `index.html`，查看 275 fF 负载下的建立波形。 |
| 搭建电路 | [接通 Virtuoso](docs/SETUP.md#4-接通你自己的-virtuoso)，让 Agent 核对库映射，在独立测试库生成[电流镜和带载测试台](examples/smic18-bias-mirror/README.md)。 |
| 修改电路 | 提供库名、cell 和工况。[整理图纸](docs/AI_START.md#整理已有原理图和-symbol)后核对网表与上层接线，[优化性能](skills/paper-to-virtuoso/references/optimization.md)时用同一测试台比较功耗。 |

可沿用本机终端或 SSH，也可按 [Arcadia-1/virtuoso-bridge-lite](https://github.com/Arcadia-1/virtuoso-bridge-lite) 配置桥接。原生建图与仿真需要自备 Cadence 许可、PDK 和模型。

## 画出来是什么样？

### 从一句需求到两级全差分 OTA

把仓库放到 Agent 能读取的目录，试试这条需求。

> 请先读 AGENTS.md。用 SMIC18 设计一款 1.8 V 两级全差分运放，每个输出对地接 2 pF，低频差模增益超过 80 dB。比较达标方案的静态功耗，给我原理图、symbol、带载测试台和差模、共模环路的稳定性结果。

![Virtuoso 原生两级全差分 OTA，上排从左向右放大，下排从输出返回共模反馈](https://raw.githubusercontent.com/w1213ph/virtuoso-circuit-skills/42a205fd8e690a29cf65f721872c1c8253b7c756/examples/smic18-ota-sizing/ota.png)

沿上排从 `INP/INN` 经过 `gm` 和 `Av` 到达 `OUTP/OUTN`。顺着右侧的两条线往下看，共模反馈电路 `CMFB` 检测输出平均电平，再通过 `PG` 调节输入级负载。

8 组候选尺寸中，有 4 组在三个工况下都达标。按最坏工况静态功耗选出的方案，最低带载增益为 **81.97 dB**，最高静态总功耗为 **22.30 µW**。

[输入差分对](https://github.com/w1213ph/virtuoso-circuit-skills/blob/codex/prelayout-voltage-evidence/examples/smic18-ota-sizing/input-pair.png) · [OTA symbol](https://github.com/w1213ph/virtuoso-circuit-skills/blob/codex/prelayout-voltage-evidence/examples/smic18-ota-sizing/ota-symbol.png) · [带载测试台](https://github.com/w1213ph/virtuoso-circuit-skills/blob/codex/prelayout-voltage-evidence/examples/smic18-ota-sizing/bench.png) · [尺寸、工况与波形](examples/smic18-ota-sizing/OTA.md) · [失调修调](examples/smic18-ota-sizing/TRIM.md)

### 从论文到 10 位、50 MS/s 异步 SAR ADC

[C.-C. Liu 单调切换 SAR 复现工程](https://github.com/w1213ph/virtuoso-circuit-skills/blob/codex/prelayout-voltage-evidence/examples/monotonic-sar-adc/PROJECT.md)把一次转换拆成 10 次比较和 9 次电容切换。先从左侧采样开关读到中间的比较器，再看右侧异步控制器如何驱动上下两组电容阵列。

![Virtuoso 原生 SAR ADC 顶层，差分采样、比较器、异步逻辑和两组分段 MIM 阵列](https://raw.githubusercontent.com/w1213ph/virtuoso-circuit-skills/42a205fd8e690a29cf65f721872c1c8253b7c756/examples/monotonic-sar-adc/liu/dual-adc.png)

双轨版包含 **18 张原理图、17 个 symbol、420 只 MOS**。在 SMIC18 的 TT 工艺角、1.2 V 供电、1.013 V 参考和 50 MS/s 下，前仿真逐一读对了 1024 个码中心。码中心测试无法给出每个码的实际宽度，完整线性度、长记录频谱和工艺角覆盖仍待验证。

[正弦测试台](https://github.com/w1213ph/virtuoso-circuit-skills/blob/codex/prelayout-voltage-evidence/examples/monotonic-sar-adc/liu/sine-bench.png) · [逐码数据](https://github.com/w1213ph/virtuoso-circuit-skills/blob/codex/prelayout-voltage-evidence/examples/monotonic-sar-adc/liu-centers.csv) · [定位一次高位误判](https://github.com/w1213ph/virtuoso-circuit-skills/blob/codex/prelayout-voltage-evidence/examples/monotonic-sar-adc/PROJECT.md#为什么完成转换还会差-23-码) · [同一批失配样本的校准对照](https://github.com/w1213ph/virtuoso-circuit-skills/blob/codex/prelayout-voltage-evidence/examples/monotonic-sar-adc/liu-preset.csv)

## 用 Python 先跑一遍

使用 Git 和 Python 3.9+，在准备存放工程的目录执行下面的命令。已解压开发版 ZIP 时，进入解压后的仓库根目录，只运行最后两行。

```sh
git clone --branch codex/prelayout-voltage-evidence https://github.com/w1213ph/virtuoso-circuit-skills.git
cd virtuoso-circuit-skills
python skills/paper-to-virtuoso/scripts/render_symbols.py --out build/reference
python examples/monotonic-sar-adc/liu.py ideal
```

第一条 Python 命令会在 `build/reference/` 生成 18 个 SVG，可用浏览器打开。第二条会输出理想 ADC 的逐位判决，在 `example_725` 中依次读取 `decision`，应得到 `1011010101`。这两步都不调用 Cadence。

## 继续做自己的电路

| 任务 | 参考工程 |
|---|---|
| 用开源工艺跑前仿真 | [Xschem 与 ngspice 入门](examples/sky130-current-mirror/README.md) · [跨工艺选择电流镜尺寸](examples/cross-pdk-current-mirror/README.md) |
| 设计采样前端 | [ADC 驱动器](examples/sky130-adc-driver/README.md) · [自举开关](examples/sky130-bootstrap-switch/README.md) · [动态比较器](examples/dynamic-comparator/README.md) |
| 看原理图与 symbol 如何配合 | [CTDSM18 顶层](docs/images/top-schematic.png) · [前馈 OTA 图形](docs/images/ota-symbol.png) · [功能符号与上层接线](examples/ctdsm18/README.md) |
| 检查增益和控制码 | [可编程增益级](examples/sky130-programmable-gain/README.md) · [两档 PGA 的反馈路径（开发版）](https://github.com/w1213ph/virtuoso-circuit-skills/blob/codex/prelayout-voltage-evidence/examples/smic18-mos-stages/README.md#两档-pga-的反馈路径) |

[新手指南](docs/BEGINNER.md) · [交给 Agent 的提示](docs/AI_START.md) · [命令参考](docs/TOOLS.md) · [验证记录](docs/VALIDATION.md) · [工程审计](docs/ENGINEERING_AUDIT.md)

Agent 从 [AGENTS.md](AGENTS.md) 进入。本分支的 [paper-to-virtuoso](skills/paper-to-virtuoso/SKILL.md) 包含设计、绘图和前仿流程。开发版可按[电路类型查找案例](https://github.com/w1213ph/virtuoso-circuit-skills/blob/codex/prelayout-voltage-evidence/skills/paper-to-virtuoso/references/case-index.md)。

功能图形参考 [JPWang-OvO/analog-artist-skills](https://github.com/JPWang-OvO/analog-artist-skills)。[来源说明](NOTICE) · [GPL-3.0](LICENSE)
