# 仓库结构与阅读路线

## 从当前任务进入

| 当前任务 | 从哪里开始 | 需要更多细节时打开什么 |
|---|---|---|
| 第一次使用 | [首页](../README.md) → [首用题](FIRST_USE_TRIAL.md) | 选中的案例说明、工程打开命令和复算结果 |
| 让 agent 设计或复测电路 | [AGENTS.md](../AGENTS.md) → [设计与前仿 Skill](../skills/paper-to-virtuoso/SKILL.md#当前先读什么) | 只读该任务对应的规则和当前步骤需要的章节 |
| 绘制、整理或审查原理图与 symbol | [virtuoso-schematic Skill](../skills/virtuoso-schematic/SKILL.md) | 按功能选模板，到真实父级核对端口、走线和画面 |
| 继续自己的工程 | 工程目录的 `TASK.md` → 当前阶段和下一步 | 本次涉及的规格、测试台、测值或原始证据 |
| 找同类电路或排查失败 | [案例索引](../skills/paper-to-virtuoso/references/case-index.md) → 匹配的案例或现象 | 案例的 `README.md`、指定章节或对应工况。已知案例时直接打开它 |
| 查工具或验收范围 | [命令索引](TOOLS.md#先选工具) · [验证记录](VALIDATION.md) | 打开所选工具的命令或对应案例的实际验收记录 |

## 文件放在哪里

| 目录或文件 | 放什么 |
|---|---|
| `README.md` 和 `docs/` | 面向使用者的首页、首用题、环境准备、工具说明和验证范围。项目级能力复盘在 [ENGINEERING_AUDIT.md](ENGINEERING_AUDIT.md)。 |
| `AGENTS.md` 和 `skills/paper-to-virtuoso/` | Agent 的任务入口、各电路可复用的工程规则、规格模板、测量和检查工具。案例索引也在这里，链接到案例的入口与重点章节。 |
| `skills/virtuoso-schematic/` | 独立绘图入口，按当前任务引用功能模板、走线规则和父级验收工具。 |
| `examples/<案例>/` | `README.md` 说明用途、实际工艺、怎样开图和复跑。电路专用脚本、规格、测试台和可公开证据放在同一案例下。内容较长时，从 `README.md` 跳到专题页。 |
| `research/` | 外部参考的出处、采用的方法和适用范围。 |
| `scripts/`、`tests/` 和 `.github/workflows/` | 仓库检查、工具回归和公开流程复跑。当前发布文件的校验记录在 `MANIFEST.sha256`。 |

电路专用的测量和测试台先留在相应案例。可跨电路复用的预算、测量和检查接入 Skill 的共用工具。ADC 偏置和 LDO 共用建立复算，LDO 与采样驱动器共用相位裕量复算。各自保留测试网表、原始采样数据和 `prelayout.json`。跨工艺偏置和 ADC 采样驱动器还共享 SKY130 电流镜案例中的部分建图、模型和器件查表代码。更改共用代码时，用各受影响案例的正常入口复测。[建立复算](TOOLS.md#从原始建立波形生成验收报告) · [相位裕量复算](TOOLS.md#从复数返回比复算相位裕量)

## 新项目怎样接入

1. [初始化任务](TOOLS.md#建立一份任务记录)，让工具在新目录生成 `TASK.md`。 确认规格后在前仿计划里[展开工况](TOOLS.md#从规格生成前仿工况)。每个阶段结束后，更新里面的当前阶段、下一步和证据入口。器件、测试条件和测值分别由实际工程、规格及结果文件记录。
2. 整理成公开案例时，建立 `examples/<案例>/README.md`。在 [按电路找工程](../skills/paper-to-virtuoso/references/case-index.md#按电路找工程) 登记这个首页。已有具体失效现象或设计方法时，可再链接到最直接的章节。
3. 在仓库根目录运行 `python scripts/check_repo.py`。它会指出缺少首页登记的案例，并核对本地链接与发布文件哈希。
