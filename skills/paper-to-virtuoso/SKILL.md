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
| 选器件、定尺寸、迁移工艺 | [器件表征](references/electrical.md#初用工艺时先做器件表征) | 按[负载与余量](references/physical-sizing.md#按负载选择器件)选择匹配单元。电阻与电容先做原生尺寸预检。自偏置看[断电重启](../../examples/smic18-mos-stages/BIAS.md)，按[独立工作点](references/simulation.md#自启动与温补)逐次核对建立和注入退出，开关负载看[双向电流](../../examples/smic18-mos-stages/REFERENCE.md)。 |
| 定位失败或优化 | [优化方法](references/optimization.md) | 确认规格对应端口。[迟滞](../../examples/cross-pdk-schmitt/README.md#中文复盘)用快慢斜坡和同电压双向保持区分延迟与记忆。有分流就同测源和引脚。双路受激要保留两侧波形。双环电路先核实检测端、负载和实际命令。[逐环测裕量](references/simulation.md#局部反馈与外环)，每次阶跃同时看受激模式建立和另一模式偏移。夹具有误只改夹具，达标保留原设计。[案例索引](references/case-index.md) |
| 新建或整理 schematic/symbol | [virtuoso-schematic Skill](../virtuoso-schematic/SKILL.md) | 选择功能模板，在保存后的实际父级检查布线和图面。 |
| 跑前仿与核对证据 | [仿真与测量定义](references/simulation.md) | 关断后应保持电压还是传递阶跃？先核对电容两端和实际激励。[读取 Spectre 波形](../../docs/TOOLS.md#核对-mos-器件和读取-spectre-数据) · [复算与扫角](../../docs/TOOLS.md) |
| 迁移 Maestro、改名或只读导出 | [迁移与导出](references/migration.md) | 根据用户要求保存并核对设置、历史、视图与原生网表。 |

仓库内可先用 `rg -n '^#{1,4} ' <文件>` 找到章节，再只读该段。检查实际输出或定位失败时，再看对应工况的测值和原始数据。准备交付时读[验收清单](references/acceptance.md)中适用的检查。

从空目录设计时，用 [`new_task.py`](../../docs/TOOLS.md#建立一份任务记录) 建立项目根页 `TASK.md`。按已明确的电路类别选择 `--family`，再补实际的输入、负载与验收条件。用 `TASK.md` 记录当前阶段、下一步和所用证据，把具体数据留在各自文件中。

## 各任务共用的准则

- 在独立任务库检查 PDK、器件参数、端序和回调。新工艺按实际偏置做器件表征，再按 gm/ID 和电流密度选初始尺寸。模型和所用条件一致时可复用器件表。
- 定尺寸前写清供电、负载、激励和测量时刻。电阻比设计先查每段方块数和模型警告，再从 SI 核对串并联。无载电阻串从实际端子推导 [tap_fraction](scripts/first_order_budget.py)。按实测选择沿分窗，同一电路用固定比例跨工况复测。按实际几何、有效 CDF 和倍乘换算[论文参数](../../examples/monotonic-sar-adc/PROJECT.md)。按[层次出现次数](scripts/native_si.py)累计器件，别把复用的子图只算一次。若负载和激励一起变化后失效，先分开复测。同条件达标后再比面积，保留基线和失败，回到交付 OA 的原生网表复测。
- Cell 用全大写的 `<项目>_<功能>[_特征]`，测试台用 `TB_<被测CELL>[_用途]`。纯重排保留手工修改与逐端网络。移动 pin 时同步所有直接父级及完整引线。
- 安装或迁移前保留备份，限定所改库映射，用新进程核对文件哈希、路径、端子和网表。仅改图的交付沿用已有测值，并标出其来源。

## 工具和交付

[工具文档](../../docs/TOOLS.md)按任务提供 `new_task.py`、`check_prelayout.py`、原生快照、网表比较及 symbol 生成的用法。新工程从本技能 `scripts` 直接复用 `native_drawing`、`native_si` 与 `spectre_backend`，保留 `assets`。复核 [Maestro 历史](../../examples/smic18-ota-sizing/OTA.md)时，用 `ade_history` 对照保存的测量式、实际探针和已求值结果。只想看参考图时，可用 `render_symbols.py` 预览 18 个基准 symbol。实际使用 `emit_symbols.py` 生成原生图时，先确认目标专用库。

多档滤波器先分开档位与工艺修调。用实际端口差分比值，按[指定通带和阻带频点](scripts/transfer_measure.py)测量。先约定选码依据，再锁码复测其他档位。检查关断泄放的长尾和未调试的负载。外部设码与片上校准分开报告。

采样前端若输入持续变化，用[同激励、同负载的直连对照](scripts/settling_diagnosis.py)和实测时钟沿分解读数误差。用 sampled_transfer 扣除参考在边沿窗口内的变化，平顶输入沿用 track_hold。核对相邻周期残差后再解释小失真。门控时钟用 enabled_periods 按实测使能沿分组，分别看首周期、稳态、关断残脉冲与重启。读频换算保留周期和固定标定点。同步读出用 phase_averages 从实际开关沿分相，比较半和、半差与含死区的整周期均值。连续负载用独立静态终值检查纹波包络是否持续入带。

交付中写清打开哪个库、cell 和 view。分别提供参数/连通、网表、仿真和图面证据，以及失败工况、现场依赖和回退方法。功能图和具体案例入口见[案例索引](references/case-index.md)。
