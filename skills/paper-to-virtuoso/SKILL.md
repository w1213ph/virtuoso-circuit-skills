---
name: paper-to-virtuoso
description: 在 Cadence Virtuoso 中按功能需求或论文设计模拟、RF 和数模混合电路，建立测试台并基于前仿优化和验证。也用于重排 schematic、设计功能 symbol、迁移 Maestro。
---

# 论文电路与可检查的原生绘图

按用户当前任务选择一个入口。有明确文件、原理图、失败指标或阶段时，先定位对应章节。做到查表、核对连接或复算时，再打开对应资料。

## 当前先读什么

| 当前任务 | 第一份资料 | 做到哪一步再继续读 |
|---|---|---|
| 从需求或论文设计 | [需求和工程搭建的阶段](references/paper-reproduction.md) | 查实际 PDK、端序、CDF 和 gm/ID 时读[电气与器件表征](references/electrical.md)，补辅助模块时读[工程电路](references/engineering-circuits.md)。 |
| 选尺寸、迁移工艺 | [器件表征](references/electrical.md#初用工艺时先做器件表征) | 分别按[偏置设计](references/bias-design.md)与[片内尺寸预算](references/physical-sizing.md)查当前器件。 |
| 定位失败或优化 | [优化方法](references/optimization.md) | 固定基线与测试条件，再用[案例索引](references/case-index.md)查相同拓扑。确需排错时，按现象查[经验条目](references/lessons.md)。 |
| 新建或整理 schematic/symbol | [经典 symbol 基本库](references/classic-symbols.md) · [原理图走线](references/drawing.md) | 对照[功能与接口](references/symbols.md)，整理晶体管级图读[工程原理图](references/engineering-schematic.md)。在实际父级核对变换后的端口和首段线。 |
| 跑前仿与核对证据 | [仿真与测量定义](references/simulation.md) | 从 [命令索引](../../docs/TOOLS.md) 定位需要的复算、扫角或只读回读。 |
| 迁移 Maestro、改名或只读导出 | [迁移与导出](references/migration.md) | 根据用户要求保存并核对设置、历史、视图与原生网表。 |

仓库内可先用 `rg -n '^#{1,4} ' <文件>` 找到章节，再只读该段。检查实际输出或定位失败时，再看对应工况的测值和原始数据。准备交付时读[验收清单](references/acceptance.md)中适用的检查。

从空目录设计时，用 [`new_task.py`](../../docs/TOOLS.md#建立一份任务记录) 建立项目根页 `TASK.md`。按已明确的电路类别选择 `--family`，再补实际的输入、负载与验收条件。继续已有项目时，从它的 `TASK.md` 走到规格、工程和证据。

## 各任务共用的准则

- 在独立任务库检查 PDK、器件参数、端序和回调。新工艺按实际偏置做器件表征，再按 gm/ID 和电流密度选初始尺寸。模型和所用条件一致时可复用器件表。
- 定尺寸前写清供电、实际负载、激励、指标和测量方法。每个候选保留基线、改动、失效工况和器件面积依据。需要前仿时用交付 OA 的原生网表复测。
- Cell 用全大写的 `<项目>_<功能>[_特征]`，测试台用 `TB_<被测CELL>[_用途]`。纯重排保留手工修改与逐端网络。移动 pin 时同步所有直接父级及完整引线。
- 安装或迁移前保留备份，限定所改库映射，用新进程核对文件哈希、路径、端子和网表。仅改图的交付沿用已有测值，并标出其来源。

## 工具和交付

[工具文档](../../docs/TOOLS.md)按任务提供 `new_task.py`、`check_prelayout.py`、原生快照、连接比较、网表比较及 symbol 生成的用法。只想看参考图时，可用 `render_symbols.py` 预览 18 个基准 symbol。实际使用 `emit_symbols.py` 生成原生图时，先确认目标专用库。

交付中写清打开哪个库、cell 和 view。分别提供参数/连通、网表、仿真和图面证据，以及失败工况、现场依赖和回退方法。功能图和具体案例入口见[案例索引](references/case-index.md)。
