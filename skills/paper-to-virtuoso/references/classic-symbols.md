# 五类经典模拟 symbol

给新建原理图提供可以打开、复制及调整的功能符号。五张图共享同一份[图元和原生端口数据](../assets/classic-symbols.json)。选图后沿真实 pin 走线，并在目标 schematic 中实现对应电路。

| 功能 | 模板接口及画法 | 预览 |
|---|---|---|
| 单端放大器 | `IN → OUT`，`VDD`、`VSS`。三角内标 `Av`。 | [CLASSIC_GAIN_SE](../assets/classic-symbols-preview/CLASSIC_GAIN_SE.svg) |
| 全差分 OTA | `INP/INN` 为差分电压输入，`OUTP/OUTN` 为差分电流输出，`VDD`、`VSS` 为供电。截尖三角内标 `gm`，两侧分别标极性。 | [CLASSIC_OTA_DIFF](../assets/classic-symbols-preview/CLASSIC_OTA_DIFF.svg) |
| 混频器 | `RF`、`LO` 输入，`IF` 输出。三个端口各自接到圆 `×` 外缘。 | [CLASSIC_MIXER](../assets/classic-symbols-preview/CLASSIC_MIXER.svg) |
| NMOS 电流镜 | `IREF`、`IOUT`、`VSS`。参考管栅漏相接，两管共栅、共源，体端依实际下层电路处理。 | [CLASSIC_MIRROR_N](../assets/classic-symbols-preview/CLASSIC_MIRROR_N.svg) |
| CMOS 传输门 | `A`、`B` 双向，`EN` 控制 NMOS，`ENB` 控制 PMOS。 | [CLASSIC_TRANSMISSION_GATE](../assets/classic-symbols-preview/CLASSIC_TRANSMISSION_GATE.svg) |

从仓库根目录生成 SVG 和原生 SKILL 脚本。预览只需 Python 3。把 `--lib-path` 换成 Virtuoso 主机上尚不存在的隔离目录，把 `--tech-library` 换成该进程实际映射的技术库。样例使用 DBU 160。

```sh
python skills/paper-to-virtuoso/scripts/render_symbols.py --data skills/paper-to-virtuoso/assets/classic-symbols.json --out build/classic-preview
python skills/paper-to-virtuoso/scripts/emit_symbols.py --data skills/paper-to-virtuoso/assets/classic-symbols.json --library CLASSIC_SYMBOLS --lib-path /path/to/isolated/CLASSIC_SYMBOLS --tech-library YOUR_TECH_LIBRARY --out build/classic-symbols.il
```

在隔离 Virtuoso 进程加载脚本后，从 `CLASSIC_SYMBOLS` 库打开所需 cell 的 `symbol` view。复用时把对应 view 复制到实际设计 cell。根据下层接口补充供电、偏置、共模、体端及其他端口，核对 pin 位置、方向和有效端序，再到直接父级检查。做前仿时由实际 schematic 和 PDK 提供网表及模型。[原生加载和回读](../../../docs/TOOLS.md) · [父级引线检查](drawing.md#先定边界再安排走线)

可从 [原生重放记录](../../../docs/VALIDATION.md#五类经典-symbol-原生重放) 核对本目录的复验环境和范围。

目录组织参考 Analog Canvas 把功能图、接口与验证分别维护的做法。本库图元和端口独立绘制。[Analog Canvas 绘图约定](https://github.com/cascode-ai/analog-canvas/blob/main/docs/specs/razavi-visual-contract.md)

## 从图库原理图看对应的下层电路

- 混频器的负载在上、换向对居中、RF 跨导对与尾电流支路在下。正负两侧的负载和输出各自对应，LO 的两种极性可沿短线追到各个栅极。[双平衡 Gilbert 混频器](https://analog-canvas.tokenzhang.com/g/r5ec42jrgd)
- 全差分运放把相同作用的折叠、输出和负载器件放在对应位置。共模检测用两根同名短线读输出，回控网名标在受控器件旁。[全差分折叠共源共栅](https://analog-canvas.tokenzhang.com/g/emnh8tyyb8)
- 传输门放在水平数据线上，NMOS 和 PMOS 在数据线上下成对，两根互补控制都贴近各自的栅极。[传输门触发器](https://analog-canvas.tokenzhang.com/g/ywv9tk3wq2)
- 电流镜把栅漏短接画在参考侧，共栅线直接接到复制侧。旁路电容从共栅节点垂直引出，参考、镜像电流和旁路作用能分开辨认。[NMOS 电流镜](https://analog-canvas.tokenzhang.com/g/ag-189)
