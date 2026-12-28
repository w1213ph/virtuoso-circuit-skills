---
name: virtuoso-schematic
description: Draw, rearrange or review editable Cadence Virtuoso schematics and symbols. Use for port planning, routing, parent views and netlist comparison. 生成、重排和审查原生原理图、功能符号与直接父级，核对保存后的图面和连通性。
---

# Virtuoso 原理图与功能 symbol

交付以可编辑的 schematic、symbol 和实际父级为准。先从已保存工程或已确认的电气清单读出功能、真实端口、方向、有效端序和 PDK 器件。整理已有图时，记录实际连通性、参数和用户手工标注，在独立工程中重建并对照。

## 先想好读者打开图后要找什么

先在纸面上排出读图顺序。把实际输入、输出、返回点和测量点填进去，再决定模块位置、朝向和端口顺序。不要按网表顺序、实例编号或固定列数摆器件。

| 当前视图 | 读者要能直接指出 | 读不出来时先改哪里 |
|---|---|---|
| 整机 | 信号经过哪几级，在哪里取样，回到哪个器件 | 给主链留直通行，给返回线留相邻通道。先转动反馈级或调整子图引脚位置，再考虑绕线。 |
| 晶体管级 | 电流经过哪些配对器件，反馈从哪里取、回到哪里 | 按实际端子追踪串联、旁路和[跨支路反馈](../../examples/cross-pdk-schmitt/README.md)。配对支路对齐，补偿靠近所跨级，回线避开体端和展开的 CDF。 |
| 开关电容 | 开关控制哪条路，电容另一端接哪里 | 交替采样按相序排支路，共用输入居中。交流耦合把串联电容放在信号线上，复位开关从参考端接入。双路换向时，按两侧引脚的上下顺序用 [commutator_phases](../paper-to-virtuoso/scripts/native_drawing.py) 从开关端子推导直通和交叉相，在父级沿两条路径复核输出极性。 |
| 自启动基准 | 哪支路感温，谁接管启动电流 | 将等流两臂对齐，标单元数和电流方向。用 [diode_pnp](../paper-to-virtuoso/scripts/smic18_devices.py) 画 SMIC18 共衬底 PNP，按回读的端序、模型和倍率核实总面积。启动符号分开检测端与注入端，接到实际受控节点。 |
| 分压与偏置 | 哪个端口取样，哪段电流由负载分走 | 沿端子连接排相同单元，抽头从结点侧引。用[电阻串示例](../../examples/smic18-mos-stages/pga_views.py)核对实际端序、有效长度和父级输入负载。 |
| symbol 放进父级后 | 功能、信号方向、极性和控制对象 | 沿实际器件逐级追一次输入增量，把反相标在发生的那一级。同向采样端和参考端的符号靠各自引脚。展开实际长网名和参数再定间距。 |
| 主通道和参考通道 | 两路各受什么激励，负载是否相同，反馈回到哪里 | 每路画一条连续信号线。symbol 标通道功能，父级就近标各自激励和负载。参考端也可能受激，换测试台后核对标注。 |
| 测试台 | 激励施加在哪，负载多大，探针读什么，切换哪个条件 | [脉冲源](../paper-to-virtuoso/scripts/native_drawing.py)用同一组参数标幅度和时序，再按[源的有序端子](../paper-to-virtuoso/scripts/native_si.py)用 pulse_at 回读，复算测量窗，负载就近标。器件对照并列标出请求值与有效值。测引脚电流时把探针放在外部分支和芯片之间，标明正方向与输出电压差。 |

采样符号的控制和电源分开引出。用[相向引脚](../paper-to-virtuoso/scripts/straight_routes.py)按网络对齐前级和采样支路，标明开关两侧的测量点。sampling_notes 按时钟半幅交越标跟踪时长和读数延时，区分脉冲平台宽度。

电流汇合处先确认两端能否共同注入电流，端口方向与真实功能一致。成对的固定电容和可切换支路分开画。用 matched_value_note 按角色标出回读的每侧总电容，确认倍乘是否已含在内。改参数后重新核对静态标注。

看[一张实际整机](../../examples/smic18-ota-sizing/ota.png)。先沿上排到右侧输出，再沿两条取样线向下、向左回到输入级。让反馈级面向回路能避免两条线交叉。另一种情况见[偏置支路](../../examples/smic18-ota-sizing/bias-branch.png)和[它的 symbol](../../examples/smic18-ota-sizing/bias-symbol.png)，只留下能解释栅压来源的电阻与栅漏短接关系。借鉴这些关系，坐标按当前器件重算。

换工艺先[核对符号端子、格点与 CDF](../../docs/TOOLS.md#核对-mos-器件和读取-spectre-数据)。拿到四端连接表或快照，再[识别差分支路和电流镜](../../docs/TOOLS.md#从四端连接识别配对支路)。例如[动态比较器](../../examples/dynamic-comparator/README.md#从输入管读到输出)的左支路从 `INP` 经 `XP` 到 `OUTN`。按实际漏源连接决定上下级，再把成对的预充电管放到两侧。别按网名尾字母凑对。

已有 SMIC18 器件表与夹具时，用 [`draw_stage.py`](../../examples/smic18-mos-stages/README.md) 生成三张图。[自偏置](../../examples/smic18-mos-stages/BIAS.md)沿两只二极管接法的管子找闭环，画实启动回路，按源出或吸入决定箭头和负载。放大器沿镜像负载的非感测支路找下一级，把[补偿元件](../../examples/smic18-mos-stages/README.md#带米勒补偿的两级放大器)放在它跨接的两端之间。双输出按[漏端和测量方向](../../examples/smic18-mos-stages/README.md#怎样读双输出的正负号)标正负。

画[折叠级](../../examples/smic18-mos-stages/README.md#折叠共源共栅-ota)时，从输入漏端找到互补共栅管的源端，沿两条电流支路排外侧管列。偏置端靠近它所驱动的管子。先按父级反馈线从上方还是下方返回决定新符号的输入顺序，用 [ordered_pins](../paper-to-virtuoso/scripts/straight_routes.py) 将实际来线按高度分配到同侧引脚。正负号跟随端名，然后复看所有直接父级。先数清环路中的反相级，[两档 PGA](../../examples/smic18-mos-stages/README.md#两档-pga-的反馈路径)回到负端，[直驱 LDO](../../examples/smic18-mos-stages/README.md#直驱-ldo)多一级反相的 PMOS，回到误差放大器正端。两条穿过彼此的线可能各自成网，分开画两个 T 接并回读端子。

画[双平衡混频器](../../examples/smic18-mos-stages/README.md#双平衡混频器)时，按共源关系把开关放在各自的跨导支路旁。先追踪 LO 正端较高时哪条支路导通，再标 IF 正负。交叉汇流和二极管回接分开。画[多位控制链](../../examples/monotonic-sar-adc/PROJECT.md#从原图辨认控制和阵列)时，沿实际握手信号排位序，跨行可在末端折返，镜像后的端口、位号和箭头应指向同一读图方向。

静态互补控制门先确认上下拉网络。反相器、两输入与非和或非门可直接[按串并联关系生成门形](../../examples/smic18-mos-stages/README.md#数字控制端用什么门形)。打开父级确认反相圆、输入弧线和上下电源引线均清楚。

多位控制先排好同一位的开关、元件和互补驱动，再按位复制。按父级走线顺序把控制端集中在同一边，标明位权方向。检查时也要看邻近的地符号、负载和探针。[四位修调 OTA 实例](../../examples/smic18-ota-sizing/TRIM.md#在图上怎样调)

## 按当前工作选资料

| 当前工作 | 查阅 |
|---|---|
| 给模块选功能图形 | [经典功能模板及原生加载](../paper-to-virtuoso/references/classic-symbols.md) · [不同功能怎样表达](../paper-to-virtuoso/references/symbols.md) |
| 摆放器件、端口和走线 | [原生走线、引脚逃逸和缩放](../paper-to-virtuoso/references/drawing.md) · [晶体管级配对和功能分区](../paper-to-virtuoso/references/engineering-schematic.md) |
| 检查实际父级 | [原生快照和首段方向检查](../../docs/TOOLS.md#只读导出与检查父级引线) |

## 从功能图形到实际原理图

1. **用图形说明功能。** 放大器沿用一个三角或楔形，差分输出各用独立的平直导线。混频器使用圆圈和乘号。1∶1 NMOS 电流镜突出参考端栅漏相接、共栅和共源。传输门把互补控制接到各自器件。以实际器件和端口为准选择图元，选择框围住功能图形和端点。
2. **按来源放端口。** 主输入在左、主输出在右，正电源在上、地或负电源在下。参考电流从正电源流入时，可把参考端朝上并直连电流源。向地抽取时朝下。成组偏置的引脚间距同时容纳源、地和展开的读数。
3. **沿连接摆放。** 从入口网排主链，按实网和引脚方向对齐。[走线工具](../paper-to-virtuoso/scripts/straight_routes.py)可跟踪分支、配对引脚组和引出交叉反馈。两条通路共用时钟或使能时，`mirrored_pair` 可让控制脚相向、信号直通，见[双路采样](../../examples/monotonic-sar-adc/liu/switch-pair.png)。相邻列的漏极引线与下一列栅线容易看成一根线，错开接点后再看全图。多路镜像按[实际单元数](../../examples/smic18-mos-stages/mirror-bank.json)排布。
4. **把关键支路画出来。** 主路径、共栅、反馈和补偿用实体线，跨区共用网络可用同名短线。体端线用 `straight_routes.bulk_lead` 从实际 B 端引出，越过参数区再转弯。四向焊点用 `stagger_tap` 沿母线错开。两条短线先拼成一条，后来画的母线可能只从中间穿过。[阵列实例](../../examples/monotonic-sar-adc/PROJECT.md)曾通过 Check & Save，逐端读回 SI 才发现漏接。

## 在实际父级试读再交付

对[闭环驱动器](../../examples/smic18-mos-stages/REFERENCE.md)，从输出反追感测管，把它排在输出级旁，沿实际高阻节点放补偿元件。图上区分设定端、被驱动节点与就地负载。在父级沿回流路径检查有无重复去耦或残留理想电压源。

先隐藏说明文档，打开正常窗口适配整图。沿主线追到输出，再从测量点或反馈点反向追一次。记录第一次需要猜测、搜网名或反复缩放的位置，优先重排这一组。放大后复查参数、交点和 pin，最后回到全图。把改前改后的同一视图交给读者切换比较。没有实际读者参与时，只报告已查看的图和未解决的问题。

[几何检查的阅读提示](../../docs/TOOLS.md#只读导出与检查父级引线)可以定位疑似遮挡。即使没有提示，仍按上述路径看图。

- 如果导线像是贴在 symbol 上，先[用父级和子模块快照定位最近点](../../docs/TOOLS.md#量导线与-symbol-的实际间距)。先对齐两端，再[查找有条件直连的折返线](../../docs/TOOLS.md#找可以直连的折返线)。需要转弯时把弯点移出引脚和文字占用的范围，回到父级看展开后的实例名和周围导线。
- 在独立工程 Check & Save。按唯一名称回读器件、CDF、端子和有效端序，用 `native_si.outward_leads` 核对父级实际网络与引出方向。镜像支路时，从实际端点布线。SMIC18 的 [resistor_between](../paper-to-virtuoso/scripts/smic18_devices.py) 按走向连接串、并联阵列，resistor_note 在生成时回读段数、连接和总阻值。抽头从端点引出，避免线条穿过电阻图形。纯重排比较前后的原生网表。整页看不到参数时先用 `review_views.py prepare --large --detail 实例名` 放大原生窗口，核对局部后再决定是否补标注。
- 从保存的工程找到所有受影响的直接父级。新单元可用实际带激励和负载的测试台作父级。按放置后实际 pin 的朝向校核首段，并处理异网接触、穿图形和互相遮挡。破坏配对或需要多次折返时先调整模块位置，再重拉完整路径。
- 将复核过的支路顺序、引脚安排和走线方法写回常用生成入口。换成长网名再看原生图，尤其留意旋转后伸入相邻支路的端口名。
- 有图形会话时可生成[核心、局部和真实父级的离线读图页](../../docs/TOOLS.md#把核心和真实父级放在同一页)。指定实际挂载的实例和最值得放大的器件，必要时加 `--neighbor` 检查相邻地符号或模块。新旧图保留相同核对对象。重排时用相同的 `--cdf` 字段核对尺寸、激励与负载，查看父级端子是否换网。
- 交付时写明工程打开位置、库、cell、view，附相应截图和回读结果。对新设计的行为验证，按需求使用 [前仿流程](../paper-to-virtuoso/references/simulation.md)。

## Virtuoso 原生练习

折叠 OTA 用 `plan_mos.py --output-feedback OP ON` 从端子找感测栅和补偿回路，沿检测、镜像、执行管排图。两级 OTA 适合核对两路信号对齐、`Av` 双输出直出、CMFB 到 `PG` 的反馈与带载测试台。[两级 OTA 工程](../../examples/smic18-ota-sizing/OTA.md#从父级读到晶体管级)

1∶1 电流镜适合核对功能图形、参考与复制支路、`IREF` 向左、`IOUT` 向右和 `VSS` 向下，以及外部参考端电容的归属。[电流镜工程](../../examples/smic18-bias-mirror/README.md) · [两个工程的原生验收](../../docs/VALIDATION.md#virtuoso-原理图与直接父级验收)
