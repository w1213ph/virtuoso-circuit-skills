# 第一次让 agent 搭建电路工程

[中文首页](../README.zh-CN.md) · [English guide](START.md) · [案例索引](../skills/paper-to-virtuoso/references/case-index.md)

想先看实际交付效果，可以下载 [v1.0 完整版](https://github.com/w1213ph/virtuoso-circuit-skills/releases/tag/v1.0)，解压后用浏览器打开 `docs/showcase/index.html`。演示视频、高清图纸、测试台和关键测值均可离线查看。

[下载完整项目](https://github.com/w1213ph/virtuoso-circuit-skills/archive/refs/heads/main.zip)并解压，让 Agent 打开整个文件夹。你可以直接说「先读 AGENTS.md。我要做一个低功耗传感器放大器，驱动开关电容 ADC。根据我的 PDK 比较两种拓扑，按采样窗口分配建立误差预算，再接入采样开关和实际负载核对最坏工况」。

## 先下载、看图和复算

只装了 Python 3.9 或更新版本时，在项目根目录运行 `python demo.py` 即可看到六种离线示例。也可以直接让 Agent 帮你运行其中一项。

| 想先看什么 | 运行什么 | 结果在哪里 |
|---|---|---|
| 功能符号 | `python demo.py symbols` | 用浏览器打开 `build/symbols` 中的 18 张 SVG |
| 折叠共源共栅运放、自启动偏置或混频器 | `python demo.py ota`、`python demo.py bias` 或 `python demo.py mixer` | `build` 下对应目录的绘图数据和 SKILL 草稿。生成原生视图还需要 Cadence 和 PDK |
| 同负载下换一种稳压器结构 | `python demo.py ldo` | 终端对照两组已保存的测值，查看相位裕量从 1.15° 变到 74.59° 的工况 |
| 从 ADC 频谱追到单次开关 | `python demo.py sar` | 复算第 15988 帧的码差，核对 D3 两侧底板的电压 |

再次生成图纸时请指定新目录，例如 `python demo.py mixer --out build/mixer-2`。首页动图与视频使用已保存的原生视图和仿真数据。若想自己改规格再跑仿真，可以继续下面的独立练习。

### 试着改变一个负载

1. **下载并解压。** 第一次用公开的 8 µA、275 fF 偏置例，打开解压目录的 `index.html`。[下载确定性 v1 示例](https://github.com/w1213ph/virtuoso-circuit-skills/releases/download/adc-bias-first-use-v1/adc-bias-275ff.zip)
2. **在测试台找两个节点。** `IREF` 接外部参考电流和 275 fF，`IOUT` 接输出测量。浏览器显示预览，工程中的 `.sch` 文件可以在 Xschem 编辑。
3. **用 Python 核对结果。** 在解压目录运行 `python bias.py`。v1 中 GF180 的开启时间超过 40 ns，运行返回 `1` 表示按已测条件找到一个超限结果。
4. **改一项规格重跑。** 例如把参考端负载从 275 fF 改为 200 fF。已有 Linux、Xschem 和 ngspice 环境时，可改包里的 `my-bias.json` 并生成一份新工程。要看包含同批失配和启动改型的结果，沿案例页读对应阶段。[重跑命令与各阶段的结论](FIRST_USE_TRIAL.md)

想读 Virtuoso 原生图时，可打开同一个偏置支路的父级、功能 symbol 和晶体管级核心，观察端口如何一路接到器件。[实际父级](../examples/smic18-bias-mirror/images/testbench.png) · [功能 symbol](../examples/smic18-bias-mirror/images/symbol.png) · [晶体管级核心](../examples/smic18-bias-mirror/images/core.png)

## 先准备什么

| 你手上的任务 | 给 agent 的信息 |
|---|---|
| 新搭一个电路 | 用途、输入和输出要接什么、已知的工艺及供电。把最关心的效果说出来，让 agent 帮你写成可测的要求。 |
| 按论文搭建 | 附论文、图号和你要复现的范围。 |
| 继续已有电路 | 给工程位置、库、cell 和 view。已有 `TASK.md` 时从当前阶段接着做。 |

工艺、供电和模型已保存在工程时，可以让 agent 先读取。真实搭建需要本机或远程的 Cadence、工艺和操作工具；只有聊天环境时，可以先明确规格和设计计划。[接通环境](SETUP.md)

## 复制这一段开始

```text
请使用 https://github.com/w1213ph/virtuoso-circuit-skills 帮我设计电路。
我是集成电路新手。先读 AGENTS.md 和 skills/paper-to-virtuoso/SKILL.md，按任务进入相关章节。

我的用途：[例如低功耗传感器放大器，输出接 ADC]
目标工艺/电源：[填写，或从当前工程读取]
工程与连接：[填写，或读取已有配置]
我最关心的效果：[例如在 ADC 采样窗口内建立]

先确认输入、负载、工艺和验收条件，把已知信息和待确认条件写进 TASK.md 指向的需求记录。
说明结构、偏置、初始尺寸和功耗预算的依据，检查参考、启动、共模、修调或时钟等实际需要。
在独立任务库搭建核心、功能 symbol 和测试台。图面保持紧凑、配对对齐，沿实体线看得出主路径与反馈。
先验证关键模块，再验收整机。按实际器件尺寸和阵列说明占地依据，保留失败工况及原始波形。
最后给我能打开的工程、原生图面、逐项测值和复算方法，注明实际覆盖的工况和回退入口。
```

整理原理图、优化已有电路和迁移 Maestro 各有对应提示。[选择其他任务提示](AI_START.md)

## agent 应当让你看见什么

| 交付 | 你可以怎样检查 |
|---|---|
| 规格与测试条件 | 每项要求都能找到测量节点、负载、工况和单位。 |
| 核心、symbol 和测试台 | 有实际的库/cell/view 或可编辑文件。顺着主信号和反馈线可以找到关键器件。 |
| 测值与证据 | 能看到达标、超限、待测的项目。选择一项从原始波形复算，核对报告。 |
| 取舍与下一步 | 能说明哪个条件限制了设计，改尺寸会付出哪些面积、功耗或速度代价，并保留上版入口。 |

其他练习可沿索引继续选。想看 7 位 ADC 采样电容的真实波形、两级 OTA 的差模和共模，或 LDO 的环路与负载阶跃，打开对应的案例章节即可。[按电路类型找案例](../skills/paper-to-virtuoso/references/case-index.md#按电路找工程)
