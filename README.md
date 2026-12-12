# 用 AI 搭建、优化和整理 Virtuoso 电路

让一个能操作工程的 agent 根据需求搭建模拟电路，或者继续已有电路。项目提供设计流程、真实测试台、功能 symbol 参考和验收工具。交付可以包含可编辑原理图、测量结果和复算入口。

| 你现在想做什么 | 从这里开始 |
|---|---|
| **跟一篇论文做完整电路** | [C.-C. Liu 10 位异步 SAR ADC](examples/monotonic-sar-adc/PROJECT.md) 从顶板电荷推到 18 张原生原理图。看怎样把定制电容迁移到 SMIC18、定位一次高位误判，再用同一测试台比较速度、精度、功耗和失配。 |
| **第一次试用** | 打开 8 µA、275 fF 偏置示例的 `index.html` 看图，用 `python bias.py` 复算 v1 确定性结果。再试改一项规格。 [下载 v1](https://github.com/w1213ph/virtuoso-circuit-skills/releases/download/adc-bias-first-use-v1/adc-bias-275ff.zip) · [开图、复算和重跑](docs/FIRST_USE_TRIAL.md#先打开一份做好的电路) |
| **搭建新电路** | 描述用途、输入和真实负载，让 agent 从工程读出工艺与供电，与你确认待测指标。按论文搭建时附图号。[新手指南](docs/BEGINNER.md) · [复制设计提示](docs/AI_START.md#从功能需求搭建或继续工程) |
| **优化或整理旧工程** | 提供库、cell 和目标工况。优化时要求基线和候选在相同测试台比较。改图时说明要整理的 schematic、symbol 和直接父级。[优化提示](docs/AI_START.md#优化已有电路的性能) · [整理原理图提示](docs/AI_START.md#整理已有原理图和-symbol) |

实际操作 Virtuoso 时，agent 需要访问你的 Cadence 和目标工艺，可通过 [Arcadia-1/virtuoso-bridge-lite](https://github.com/Arcadia-1/virtuoso-bridge-lite) 等工具连接。公开的 SKY130 和 GF180 案例可以用 Xschem 与 ngspice。浏览器适合查看下载包里的图和报告，用 Python 可以复算包内证据。[环境连接和安装](docs/SETUP.md)

## 画出来是什么样？

### Virtuoso 原生示例：两级全差分 OTA

![SMIC18 两级全差分 OTA 的 Virtuoso 原生原理图，上排差分放大，下排从输出取样并返回输入级](examples/smic18-ota-sizing/ota.png)

先沿上排从 `INP/INN` 读到 `gm`、`Av` 和 `OUTP/OUTN`。顺着右侧两个接点往下走，内外两条线分别把 `OUTN`、`OUTP` 送进共模检测器。沿下排向左看，`PG` 回到输入级负载。最左侧的电阻和栅漏短接的 NMOS 产生偏置 `BN`。

[输入差分对](examples/smic18-ota-sizing/input-pair.png) · [偏置 symbol](examples/smic18-ota-sizing/bias-symbol.png) · [差分 OTA symbol](examples/smic18-ota-sizing/ota-symbol.png) · [共模反馈 symbol](examples/smic18-ota-sizing/cmfb-symbol.png) · [实际带载测试台](examples/smic18-ota-sizing/bench.png) · [打开和复测整机](examples/smic18-ota-sizing/OTA.md)

手里已有器件表时，可以试画[带米勒补偿的七管放大器](examples/smic18-mos-stages/README.md#带米勒补偿的两级放大器)，或沿着[两档 PGA 的闭环](examples/smic18-mos-stages/README.md#两档-pga-的反馈路径)从输出读回负输入。整理已有图时，给 agent [整理提示](docs/AI_START.md#整理已有原理图和-symbol)，要求交付[核心、symbol 和实际父级的离线对照](docs/TOOLS.md#把核心和真实父级放在同一页)。

### 从简单功能 symbol 开始看

在 1∶1 偏置电流镜的 symbol 上可以看到参考管栅漏相接、两管共栅与共源，对照实际测试台的参考电流与输出测量。也可以查看 CTDSM18 中单元怎样表示前馈路径。[电流镜 symbol、核心和父级](examples/smic18-bias-mirror/README.md) · [前馈 OTA 的功能 symbol](docs/images/ota-symbol.png)

没有 Cadence 时可用开源采样例练习读图，沿 `OUT` 经过传输门找到实际采样节点 `SAMPLE`。[Xschem 采样 symbol 和测试台](examples/sky130-adc-driver/README.md#怎样在采样电容上验收)

## 按电路类型选案例

从 [案例索引](skills/paper-to-virtuoso/references/case-index.md) 按电路类型进入工程首页，或按现象直接查相关测量。新建设计时生成项目自己的 `TASK.md`，用它找到当前阶段、工程入口和验证证据。[任务初始化](docs/TOOLS.md#建立一份任务记录) · [仓库结构与案例登记](docs/PROJECT_STRUCTURE.md)

| 电路 | 图纸和结果能帮助你核对什么 |
|---|---|
| [SKY130 / GF180 偏置电流镜](examples/cross-pdk-current-mirror/README.md) | 参考电流和负载在哪个节点，怎样按实际 gm/ID 表重选尺寸，哪个工况限制建立时间 |
| [SKY130 ADC 驱动器](examples/sky130-adc-driver/README.md) · [自举开关](examples/sky130-bootstrap-switch/README.md) | 双向跟踪和保持误差、不同开关实现、最坏波形及器件尺寸 |
| [SKY130 LDO](examples/sky130-ldo/README.md) · [可编程增益级](examples/sky130-programmable-gain/README.md) | 同条件比较拓扑，或从配置码追到导通支路和测量结果 |
| [从 MOS 表到原生图](examples/smic18-mos-stages/README.md) | 由连接识别电流镜、差分级和折叠支路。用[直驱 LDO](examples/smic18-mos-stages/README.md#直驱-ldo)看误差放大器、功率管和可改负载的测试台 |
| [SMIC18 全差分 OTA](examples/smic18-ota-sizing/OTA.md) · [失调修调](examples/smic18-ota-sizing/TRIM.md) | 带实际负载的差模和共模环路、噪声、建立、物理修调码及失配代价 |
| [SMIC18 偏置支路](examples/smic18-bias-mirror/README.md) · [动态比较器](examples/dynamic-comparator/README.md) | 在授权 Virtuoso 环境重建单元，打开 Maestro 测试台并复测 |

275 fF 偏置案例给出了从初次选型到实测改型的取舍。原两管镜的联合通过数最高为 109/200。SKY130 改型重新选择了参考管、输出管尺寸并加入实体启动支路，在六个指定工况复测原 200 颗，联合通过 200/200。 [初次选型和失败样本](examples/cross-pdk-current-mirror/README.md#275-ff-首次试用题的判定范围) · [反馈和限流改型](examples/cross-pdk-current-mirror/STARTUP_PVT.md#降低辅助电源的开启电流)

## 怎样验收交付

1. **能打开。** 记录 EDA、库名、cell 和 view，或者 Xschem 工程入口。核心、symbol 和测试台应能分别打开。
2. **能读懂。** 在实际父级的常用缩放下一眼认出功能，并能从输入沿功能图形走到输出，找到关键控制或反馈。下钻后能找到成对器件、负载和补偿支路。父级导线从实际引脚正交向外，左边水平向左，底部竖直向下。[原理图走线](skills/paper-to-virtuoso/references/drawing.md) · [功能 symbol](skills/paper-to-virtuoso/references/symbols.md)
3. **能核对电气。** 回读器件、参数、端序与网络。纯重排比较前后原生网表，图面另看核心全图、局部和直接父级。[工程原理图规范](skills/paper-to-virtuoso/references/engineering-schematic.md)
4. **能复查结论。** 给出工作条件、测量节点、目标、测值、失败工况和原始结果。片内占地用实际器件尺寸与阵列总量估算。[验收清单](skills/paper-to-virtuoso/references/acceptance.md) · [器件尺寸规则](skills/paper-to-virtuoso/references/physical-sizing.md)

## 看参考图与技术文档

混频器、放大器、OTA、电流镜和传输门可按功能查图形、引脚和复用命令。[经典 symbol 基本库](skills/paper-to-virtuoso/references/classic-symbols.md)

从仓库根目录运行下面的命令，打开 `build/reference` 中的 SVG 即可查看 18 个参考 symbol，使用 Python 3.9+。

```sh
python skills/paper-to-virtuoso/scripts/render_symbols.py --out build/reference
```

仓库另提供 Virtuoso IC6.1.8 独立测试库中的原生重放记录。设计案例的图纸、仿真工况和结果按各自记录查阅。实际项目的 PDK、模型与连接由你自己的环境提供。[验证记录](docs/VALIDATION.md) · [工程审计](docs/ENGINEERING_AUDIT.md) · [命令参考](docs/TOOLS.md)

Agent 从 [AGENTS.md](AGENTS.md) 进入。设计和前仿用 [paper-to-virtuoso](skills/paper-to-virtuoso/SKILL.md)，原理图、symbol 与父级验收用 [virtuoso-schematic](skills/virtuoso-schematic/SKILL.md)。功能图表达参考 [analog-artist-skills](https://github.com/JPWang-OvO/analog-artist-skills)，版本来源见 [NOTICE](NOTICE)，项目采用 [GPL-3.0](LICENSE)。
