# 用 AI 配置 Virtuoso，设计模拟与混合信号电路

给 AI Agent 一句需求、一张论文电路图或已有的设计。让它读取实际工艺库，选择器件和尺寸，在 Cadence Virtuoso 中搭建**可编辑的原理图、symbol 和测试台**，再用 Spectre 做前仿真，找出限制性能的器件和工况。

**[第一次使用](docs/BEGINNER.md)** · [原理图绘制 Skill](skills/virtuoso-schematic/SKILL.md) · [C.-C. Liu 10 位 SAR ADC](examples/monotonic-sar-adc/PROJECT.md) · [全部案例](skills/paper-to-virtuoso/references/case-index.md) · [下载开发版 ZIP](https://github.com/w1213ph/virtuoso-circuit-skills/archive/refs/heads/codex/prelayout-voltage-evidence.zip)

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

![Virtuoso 原生两级全差分 OTA，上排从左向右放大，下排从输出返回共模反馈](examples/smic18-ota-sizing/ota.png)

沿上排从 `INP/INN` 经过 `gm` 和 `Av` 到达 `OUTP/OUTN`。顺着右侧的两条线往下看，共模反馈电路 `CMFB` 检测输出平均电平，再通过 `PG` 调节输入级负载。

8 组候选尺寸中，有 4 组在三个工况下都达标。按最坏工况静态功耗选出的方案，最低带载增益为 **81.97 dB**，最高静态总功耗为 **22.30 µW**。

[输入差分对](examples/smic18-ota-sizing/input-pair.png) · [OTA symbol](examples/smic18-ota-sizing/ota-symbol.png) · [带载测试台](examples/smic18-ota-sizing/bench.png) · [尺寸、工况与波形](examples/smic18-ota-sizing/OTA.md) · [失调修调](examples/smic18-ota-sizing/TRIM.md)

### 让 10 µA 偏置自己启动

可以对 Agent 说“用 1.2 V 供电，片内产生约 10 µA，低温、慢上电也要能启动”。[从器件表到带载重启](examples/smic18-mos-stages/BIAS.md)展示了怎样找到零电流状态、选择两种电阻并验证第二次上电。把输出换成吸电流，还能看到符号箭头、负载与读数如何一起改变。

### 从论文到 10 位、50 MS/s 异步 SAR ADC

想看实际驱动如何改变结果，可以从[同一颗芯片只标定一次](examples/monotonic-sar-adc/PROJECT.md#参考驱动与无源半码)开始。新版有[全码扫描与三组频谱](examples/monotonic-sar-adc/PROJECT.md#s7-的全码与频谱)和两颗新样本的标定对照。

[C.-C. Liu 单调切换 SAR 复现工程](examples/monotonic-sar-adc/PROJECT.md)把一次转换拆成 10 次比较和 9 次电容切换。先从左侧采样开关读到中间的比较器，再看右侧异步控制器如何驱动上下两组电容阵列。

![Virtuoso 原生 SAR ADC 顶层，差分采样、比较器、异步逻辑和两组分段 MIM 阵列](examples/monotonic-sar-adc/liu/dual-adc.png)

双轨版包含 **18 张原理图、17 个 symbol、420 只 MOS**。SMIC18、TT 27 °C、1.2 V 供电、1.013 V 参考，50 MS/s 下读对了全部 1024 个码中心。加入瞬态噪声后，近 10 MHz 的 32768 点前仿 SNDR 为 **60.68 dB**，其中仍有一帧偏了 4 码。看[这一帧的两侧底板](examples/monotonic-sar-adc/PROJECT.md#第-15988-帧为什么差了-4-码)，或运行 `python examples/monotonic-sar-adc/liu.py records --table`，用随仓库提供的输出码复算频谱和线性度。

[正弦测试台](examples/monotonic-sar-adc/liu/sine-bench.png) · [逐码数据](examples/monotonic-sar-adc/liu-centers.csv) · [定位一次高位误判](examples/monotonic-sar-adc/PROJECT.md#为什么完成转换还会差-23-码) · [同一批失配样本的校准对照](examples/monotonic-sar-adc/liu-preset.csv)

## 用 Python 先跑一遍

使用 Git 和 Python 3.9+。已打开这份开发版仓库时，直接在根目录运行最后两行。

```sh
git clone --branch codex/prelayout-voltage-evidence https://github.com/w1213ph/virtuoso-circuit-skills.git
cd virtuoso-circuit-skills
python skills/paper-to-virtuoso/scripts/render_symbols.py --out build/reference
python examples/monotonic-sar-adc/liu.py ideal
```

第一条 Python 命令会在 `build/reference/` 生成 18 个 SVG，可用浏览器打开。第二条会输出理想 ADC 的逐位判决，在 `example_725` 中依次读取 `decision`，应得到 `1011010101`。这两步都不调用 Cadence。

## 继续做自己的电路

有了真实负载，怎样判断一个新模块能否驱动它？[参考缓冲器实例](examples/smic18-mos-stages/REFERENCE.md)从一份开关电流记录开始，给出选管依据、原生图、环路测量和整机失败对照。

| 任务 | 参考工程 |
|---|---|
| 用开源工艺跑前仿真 | [Xschem 与 ngspice 入门](examples/sky130-current-mirror/README.md) · [跨工艺选择电流镜尺寸](examples/cross-pdk-current-mirror/README.md) |
| 设计采样前端 | [ADC 驱动器](examples/sky130-adc-driver/README.md) · [自举开关](examples/sky130-bootstrap-switch/README.md) · [动态比较器](examples/dynamic-comparator/README.md) |
| 看原理图与 symbol 如何配合 | [CTDSM18 顶层](docs/images/top-schematic.png) · [前馈 OTA 图形](docs/images/ota-symbol.png) · [功能符号与上层接线](examples/ctdsm18/README.md) |
| 从 MOS 连接表生成原生图 | [米勒补偿放大器](examples/smic18-mos-stages/README.md#带米勒补偿的两级放大器) · [折叠共源共栅 OTA](examples/smic18-mos-stages/README.md#折叠共源共栅-ota) · [两档 PGA](examples/smic18-mos-stages/README.md#两档-pga-的反馈路径) · [直驱 LDO](examples/smic18-mos-stages/README.md#直驱-ldo) · [双平衡混频器](examples/smic18-mos-stages/README.md#双平衡混频器) |
| 对照稳定性和控制码 | [SKY130 LDO](examples/sky130-ldo/README.md) · [可编程增益级](examples/sky130-programmable-gain/README.md) |

[新手指南](docs/BEGINNER.md) · [交给 Agent 的提示](docs/AI_START.md) · [命令参考](docs/TOOLS.md) · [验证记录](docs/VALIDATION.md) · [工程审计](docs/ENGINEERING_AUDIT.md)

Agent 从 [AGENTS.md](AGENTS.md) 进入。设计与前仿见 [paper-to-virtuoso](skills/paper-to-virtuoso/SKILL.md)，原理图、symbol 和实际父级检查见 [virtuoso-schematic](skills/virtuoso-schematic/SKILL.md)。

功能图形参考 [JPWang-OvO/analog-artist-skills](https://github.com/JPWang-OvO/analog-artist-skills)。[来源说明](NOTICE) · [GPL-3.0](LICENSE)
