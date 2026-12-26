---
name: paper-to-virtuoso
description: Design, size, simulate or debug analog, RF and mixed-signal ICs in Cadence Virtuoso from a spec, paper or existing circuit. Use for PDK and Maestro migration. 用于需求澄清、论文复现、器件选型、测试台、前仿优化与工艺迁移。单独画图或审图用 virtuoso-schematic。
---

# 模拟电路设计与前仿

已有工程先看 `TASK.md` 的当前阶段和下一步。若用户给出了案例、文件、原理图或失败指标，直接定位对应章节。其余任务用下面的表选择第一份资料，做到查表、验收或复算时再打开对应文件。

## 当前先读什么

| 当前任务 | 第一份资料 | 做到哪一步再继续读 |
|---|---|---|
| 从需求或论文设计 | [需求和工程搭建的阶段](references/paper-reproduction.md) | 查实际 PDK、端序、CDF 和 gm/ID 时读[电气与器件表征](references/electrical.md)，补辅助模块时读[工程电路](references/engineering-circuits.md)。 |
| 选器件、定尺寸、迁移工艺 | [器件表征](references/electrical.md#初用工艺时先做器件表征) | 按[负载与余量](references/physical-sizing.md#按负载选择器件)选择匹配单元。偏置看[断电重启](../../examples/smic18-mos-stages/BIAS.md)，开关负载看[双向电流](../../examples/smic18-mos-stages/REFERENCE.md)。 |
| 定位失败或优化 | [优化方法](references/optimization.md) | 固定基线与测试条件，再用[案例索引](references/case-index.md)查相同拓扑。确需排错时，按现象查[经验条目](references/lessons.md)。 |
| 新建或整理 schematic/symbol | [virtuoso-schematic Skill](../virtuoso-schematic/SKILL.md) | 选择功能模板，在保存后的实际父级检查布线和图面。 |
| 跑前仿与核对证据 | [仿真与测量定义](references/simulation.md) | 从 [命令索引](../../docs/TOOLS.md) 定位需要的复算、扫角或只读回读。 |
| 迁移 Maestro、改名或只读导出 | [迁移与导出](references/migration.md) | 根据用户要求保存并核对设置、历史、视图与原生网表。 |

仓库内可先用 `rg -n '^#{1,4} ' <文件>` 找到章节，再只读该段。检查实际输出或定位失败时，再看对应工况的测值和原始数据。准备交付时读[验收清单](references/acceptance.md)中适用的检查。

从空目录设计时，用 [`new_task.py`](../../docs/TOOLS.md#建立一份任务记录) 建立项目根页 `TASK.md`。按已明确的电路类别选择 `--family`，再补实际的输入、负载与验收条件。用 `TASK.md` 记录当前阶段、下一步和所用证据，把具体数据留在各自文件中。

## 各任务共用的准则

- 在独立任务库检查 PDK、器件参数、端序和回调。新工艺按实际偏置做器件表征，再按 gm/ID 和电流密度选初始尺寸。模型和所用条件一致时可复用器件表。
- 定尺寸前写清供电、真实负载、激励和测量时刻。核对 PDK 可用的器件几何、有效 CDF 和倍乘含义，再换算论文参数。[从单位电容到整机](../../examples/monotonic-sar-adc/PROJECT.md)给出工艺迁移、时序和功耗的对照。保留每次改动的基线、失效工况与面积依据，回到交付 OA 的原生网表复测。
- Cell 用全大写的 `<项目>_<功能>[_特征]`，测试台用 `TB_<被测CELL>[_用途]`。纯重排保留手工修改与逐端网络。移动 pin 时同步所有直接父级及完整引线。
- 安装或迁移前保留备份，限定所改库映射，用新进程核对文件哈希、路径、端子和网表。仅改图的交付沿用已有测值，并标出其来源。

## 工具和交付

[工具文档](../../docs/TOOLS.md)按任务提供 `new_task.py`、`check_prelayout.py`、原生快照、连接比较、网表比较及 symbol 生成的用法。只想看参考图时，可用 `render_symbols.py` 预览 18 个基准 symbol。实际使用 `emit_symbols.py` 生成原生图时，先确认目标专用库。

交付中写清打开哪个库、cell 和 view。分别提供参数/连通、网表、仿真和图面证据，以及失败工况、现场依赖和回退方法。功能图和具体案例入口见[案例索引](references/case-index.md)。
