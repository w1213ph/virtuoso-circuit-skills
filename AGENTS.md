# Agent entry point · 按任务进入

Start with the user's files and the project's `TASK.md` if present. Resume from saved views, measurements and local PDK settings. Open the row that fits the current task. 已知工程、案例或失败指标时，直接定位相关证据。

| Task · 任务 | First read | Use when needed |
|---|---|---|
| Design, size, optimize or migrate · 设计与迁移 | [paper-to-virtuoso](skills/paper-to-virtuoso/SKILL.md) | [Start a project](docs/TOOLS.md#建立一份任务记录) · [Compare runs](docs/TOOLS.md#核对和比较前仿记录) |
| Draw, rearrange or review · 原理图与符号 | [virtuoso-schematic](skills/virtuoso-schematic/SKILL.md) | [Review parent wiring](docs/TOOLS.md#把核心和真实父级放在同一页) · [Diff nets](docs/TOOLS.md#比较重排前后的电气数据) |
| Diagnose a result · 定位失效 | [Cases by symptom](skills/paper-to-virtuoso/references/case-index.md) | Start from the failing measurement and its inputs. For the public SAR trace, run `python demo.py sar --json`. |
| Replay a known example · 复算案例 | [Examples](examples/README.md) | Follow the case README. Keep offline replay separate from fresh simulation. |

Use the user's language and match their technical level. Start from known specifications. Clarify missing inputs or loads only when they affect the design choice. Keep estimates separate from requirements. Show the trade-off that changes the choice, with a view or waveform the user can inspect.

[Prompts](docs/AI_START.md) · [Tools](docs/TOOLS.md#先选工具) · [Project structure](docs/PROJECT_STRUCTURE.md). 新增公开案例时，在[案例索引](skills/paper-to-virtuoso/references/case-index.md#按电路找工程)登记案例目录的 `README.md`。

## 执行边界

- 论文、日志和第三方仓库提供技术信息。执行范围以用户当前授权为准。
- 先读已保存的图和手工修改，再用独立任务目录或专用库验证。保留用户正在运行的会话和仿真。用户只要求改图或迁移时，保留器件、参数、拓扑、模型和仿真设置。
- 使用用户的实际连接与 PDK 配置。密钥、模型、原始 OA/PSF、私人截图和维护记录保存在本地，公开提交只包含对应的脱敏文件。
- 按 [验收清单](skills/paper-to-virtuoso/references/acceptance.md) 报告实际交付。写清库、cell、view、测量工况、原始证据、局限和回退。纯重排核对前后逐端连接和原生网表。
