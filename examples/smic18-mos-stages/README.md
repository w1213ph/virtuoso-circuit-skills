# 从四端 MOS 连接表画到测试台

English examples · [Direct-drive LDO](../../docs/VALIDATION.en.md#direct-drive-ldo) · [Gilbert mixer](../../docs/VALIDATION.en.md#gilbert-mixer) · [Self-starting bias](../../docs/VALIDATION.en.md#self-starting-bias)

从需求出发，可先看[片内自启动电流源](BIAS.md)怎样选电阻、定尺寸、验证掉电重启，或看[九管缓冲器](REFERENCE.md)为何能驱动静态负载却带不动实际开关阵列。

已经知道器件、尺寸和接法时，用同一张表生成晶体管级原理图、功能 symbol 和实际挂载它的测试台。下面的图直接从保存后的 Virtuoso 视图导出。所有原图均可点开。

从仓库根目录试画一张图。只装 Python 就能查看 `drawing.json` 和 `build.il`。要生成可编辑的 OA 视图，按[原生建库步骤](#先出绘图脚本)提供本地工艺入口并换用新目录。

```sh
python examples/smic18-mos-stages/draw_stage.py examples/smic18-mos-stages/miller-n.json --inputs INP INN --out work/miller-draft
```

## 带米勒补偿的两级放大器

![七管放大器，M3 感测左支路，右边的 VX 驱动 M6，CC 跨接 VX 和 OUT](miller-n-core.png)

从 `INP` 看右侧 M2。它的漏端 `VX` 直接驱动 M6，`CC` 从 M6 的栅极接回漏极。M2 拉低 `VX` 时，PMOS M6 的上拉增强，`OUT` 升高。这个输入在第一级反相，经过第二级后同相。[器件表](miller-n.json) · [放大器 symbol](miller-n-symbol.png) · [带 1 pF 负载的测试台](miller-n-bench.png) · [三点直流复测](../../docs/VALIDATION.md#两级放大器的极性与图面)

尾管和第二级电流源共用 `VBN`。七管例用 0.6 V 电压源。换成[带参考管的八管例](miller-ref.json)，M8 栅漏短接，测试台从 VDD 送入 5 µA。参考端随电流来源移到上侧。比较[八管核心](miller-ref-core.png)、[symbol](miller-ref-symbol.png)和[实际父级](miller-ref-bench.png)。

## 折叠共源共栅 OTA

![输入对在中间，折叠支路沿外侧向下，左侧感测，右侧输出](folded-n-core.png)

看左侧 `F1`。供电管 MP1 的电流分给输入管 M1 和折叠管 MF1，接到这个节点的是 MF1 的**源端**。从 MF1 向下读到 `SENSE`，再沿实体线到下方电流镜。右侧对应支路接 `OUT`。换用自己的表时，把每个偏置电压按栅极网名填进 `bench.bias_V`。

| 连接表 | 沿感测侧追到的同相输入 | 原生图 |
|---|---|---|
| [11 管 NMOS 输入](folded-n.json) | INP | [核心](folded-n-core.png) · [symbol](folded-n-symbol.png) · [父级](folded-n-bench.png) |
| [11 管 PMOS 输入](folded-p.json) | INN，这份表特意调换了输入连接 | [核心](folded-p-core.png) · [symbol](folded-p-symbol.png) · [父级](folded-p-bench.png) |
| [9 管 PMOS 输入](folded-nine.json) | INP，省去镜像侧两只共栅管 | [核心](folded-nine-core.png) · [symbol](folded-nine-symbol.png) · [父级](folded-nine-bench.png) |

## 两档 PGA 的反馈路径

![四倍档测试台，右侧取样，经过下方选择器，左侧返回 OTA 的负输入](pga-bench.png)

试画[这份输入表](pga.json)，在仓库根目录运行下面的命令。想只画开环，把文件名换成 `folded-n.json`，并指定另一个新目录。

```sh
case_dir=examples/smic18-mos-stages
python "$case_dir/draw_stage.py" "$case_dir/pga.json" --inputs INP INN --out work/pga-draft
```

`VS` 从输出取样。四只等值电阻在 `OUT` 和 `REF` 之间分压，`FB` 经传输门接回负输入。`select=0` 选中点 T2，理想增益为 2。`select=1` 选靠近 REF 的 T1，理想增益为 4。看[两倍档父级](pga-two.png)、[反馈子图](pga-feedback.png)和[反馈 symbol](pga-symbol.png)。symbol 表示可选路径，父级箭头标出建库时的档位。

闭环时 `--inputs` 先写同相输入。`input_V` 和 `reference_V` 给出输入和参考电压，`tap_kohm` 是每只电阻的阻值，单位 kΩ。这个夹具会额外生成 `PGA18_TAP` 的 schematic、symbol 和独立 SI，需要 `rhrpo`。对比[带载实测](../../docs/VALIDATION.md#折叠级与两档反馈)可看到阻值对增益的影响。只在明确选择这套反馈网络时使用该夹具。

## 直驱 LDO

![参考从左侧进入，功率管在右上，补偿接在栅漏之间，分压中点从下方返回](ldo-core.png)

沿 `VOUT` 往下看。RT、RL 中点的 `FB` 回到误差放大器的**正端**。输出升高时，放大器抬高 `GATE`，PMOS 的上拉减弱。中间的 RZ、CC 跨在栅漏之间，左下的 RB 单独给放大器提供偏置。[误差放大器内部](ldo-ea.png) · [稳压器 symbol](ldo-symbol.png) · [实装测试台](ldo-bench.png)

| 想测什么 | 选用的输入表 | 看哪里 |
|---|---|---|
| 负载变化 | [ldo.json](ldo.json) | 电流从 10 µA 升到 1 mA 再降回。右边另一支是 0.1 Ω 与 22 nF 串联 |
| 满载工作点与环路 | [ldo-full.json](ldo-full.json) | 用独立的 1 mA 恒流源建立满载直流点 |
| 上电 | [ldo-start.json](ldo-start.json) | [启动图](ldo-start.png)用 120 kΩ 负载，电源先升，参考在 15 µs 起升。换 1.2 kΩ 可复测重载 |

在仓库根目录运行。省略 `--cds-lib` 时只出草图，复测要用实际建库后的目录。

```sh
case_dir=examples/smic18-mos-stages
python "$case_dir/draw_stage.py" "$case_dir/ldo.json" --inputs VREF FB --out work/ldo-native --cds-lib /path/to/site/cds.lib
python "$case_dir/draw_stage.py" --verify work/ldo-native --ldo-decks work/ldo-test
```

从 `work/ldo-native` 启动 `virtuoso -restore open.il`，能看到误差放大器 `MOS_STAGE`、稳压器 `LDO18_REG` 的原理图和 symbol，以及 `TB_MOS_STAGE`。`regulator.json` 记录功率管、分压、偏置与补偿的有效 CDF。

复测文件按夹具生成。将本站 MOS、电阻、MIM 模型的 `tt`、`res_tt`、`mim_tt` 三条 `include` 放入 `work/ldo-test/models.scs`，首行写 `simulator lang=spectre`。换到这个目录，对生成的每个文件分别运行，例如 `spectre -64 +mt=1 tran.scs -format psfascii -raw psf-tran +log tran.log`。给 `dc.scs` 和 `stb.scs` 分配各自的输出目录和日志。阶跃夹具的 DC、STB 对应**初始**负载。只有 STB 副本在误差放大器反馈输入串入 `iprobe`。改过时序、器件或工况后，重新导出并检查扫描范围与步长。[实测结果与提前导通问题](../../docs/VALIDATION.md#直驱-ldo-的负载与启动)

换用自己的表时，外层 `devices` 保留六管 PMOS 输入、镜像偏置的误差放大器，`regulator.devices` 填直驱 PMOS、偏置电阻、上下分压电阻与实际补偿。通过端子识别各支路，自动把参考排在反馈上方。可省去 RZ 直连一只 MIM，或同时省去 RZ、CC。生成器不替其他功率级或带缓冲结构补接电路。

## 双平衡混频器

![九管 Gilbert 核心，左右各一条射频跨导支路，各接两只本振开关，交叉汇入两个负载](gilbert-n-core.png)

从 [RF 输入对](gilbert-n.json)的两个漏端往上看。每端各带两只共源开关。LOP 电压较高时，外侧 NMOS 把 RFP 支路接到 IFN，RFN 支路接到 IFP。LON 较高时两支交换。中间两条 IF 线在无点处交叉，靠外侧的实心点才是分支。[乘号 symbol](gilbert-n-symbol.png) 与[实际测试台](gilbert-n-bench.png)同时标出 RF、LO 和 IF 的差分方向。

```sh
d=examples/smic18-mos-stages
python "$d/draw_stage.py" "$d/gilbert-n.json" --inputs RFP RFN LOP LON --out work/mix --cds-lib /path/to/site/cds.lib
python "$d/draw_stage.py" --verify work/mix --decks work/mix-tran
```

省略 `--cds-lib` 可先出草稿。要实测，建好原生库后，在 `work/mix-tran/models.scs` 写入本机 SMIC18 的 TT 模型引用。确认分析范围，运行下列命令。最后一个参数指向实际生成的 PSF ASCII 文件。

```sh
(cd work/mix-tran && spectre -64 +mt=1 conversion.scs -format psfascii -raw psf +log spectre.out)
python "$d/draw_stage.py" --verify work/mix --psf work/mix-tran/psf/tran.tran.tran > work/mix-tran/result.json
```

`--inputs` 按 RF+、RF−、LO+、LO− 排列。`rf_peak_mV` 和 `lo_peak_mV` 是差分峰值，两侧正弦源各取一半，符号相反。程序从实际连接推导输出顺序。换成 PMOS 输入和开关时，高电位一侧关断，导通路径随之改变。此例只处理一只尾管、两只输入管、四只换向管和两只互补二极管负载。

测试台用 11 MHz 和 10 MHz。分析保留父级 SI，先等两个公共周期，再取四个完整周期，核对四路输入波形并提取差频与和频。打开 `result.json`，先看 `output_order` 和有符号的 `if_cos_mV`，再看差频与 RF 的差分电压峰值比 `conversion_dB`。更换频点后先排除与输入、谐波或其他混频产物重合的情况。检查[反接本振的实测](../../docs/VALIDATION.md#双平衡混频器的极性)时固定物理输出顺序。

## 哪个输入是正端

先看五管 OTA。左侧 M1 的漏端接到 M3 的栅漏短接点 `SENSE`，电流镜由左向右复制电流，右支路才引出 `Y`。A 升高、B 降低时，左支路电流增大，右侧上拉增强、下拉减弱。因此在正常放大区，A 对 Y 同相。

![五管 OTA 的输入对、上方 PMOS 镜像负载和下方尾管](five-n-core.png)

下图的 PMOS 输入级由 B 驱动左侧感测支路，右侧引出 Y。测试台仍把 A 放在上面，正号在 B 旁边。A 比 B 高 1 mV，因此图上的正端减负端为 `B − A = −1 mV`。

![六管 OTA 在真实父级中，左侧两路直流激励，右侧负载，参考电流从底部流出](six-p-bench.png)

| 输入表 | 读图时找什么 | 原生视图 |
|---|---|---|
| [五管 NMOS 输入](five-n.json) | 追踪 `SENSE`，辨认同相输入 A | [电路](five-n-core.png) · [symbol](five-n-symbol.png) · [测试台](five-n-bench.png) |
| [六管 PMOS 输入](six-p.json) | 找出参考管 M6，沿尾镜和左侧的感测支路判断 B 的极性 | [电路](six-p-core.png) · [symbol](six-p-symbol.png) · [测试台](six-p-bench.png) |
| [双输出差分级](dual-n.json) | 两个漏端各带 1 pF。`VBIAS` 控制尾管，`VLOAD` 控制上方负载 | [电路](dual-n-core.png) · [symbol](dual-n-symbol.png) · [测试台](dual-n-bench.png) |
| [PMOS 电流镜](mirror-p.json) | 找到参考支路栅漏短接处。参考源从 `IREF` 抽取电流，输出电压由测试台固定 | [电路](mirror-p-core.png) · [symbol](mirror-p-symbol.png) · [测试台](mirror-p-bench.png) |
| [三输出电流镜](mirror-bank.json) | 以栅漏短接辨认参考，等尺寸单元按数量排列，分别引出每一路电流 | [电路](mirror-bank-core.png) · [symbol](mirror-bank-symbol.png) · [测试台](mirror-bank-bench.png) |

多路偏置可直接运行 `python examples/smic18-mos-stages/draw_stage.py examples/smic18-mos-stages/mirror-bank.json --out work/bank`。每个输出使用独立漏网。每单元 L = 1 µm，两指各宽 2 µm。JSON 的 `total_width_um` 含倍率，四倍支路填 16。原生有效 CDF 和 SI 回读 W = 4 µm、nf = 2、m = 4。符号箭头表示源出或吸入，数字表示相对参考的单元数。单元几何不一致时省略倍率标注。

TT、27 °C、1.8 V，参考支路由测试台抽取 5 µA。把三个漏端都钳在 0.9 V，实测流入各钳位源的电流为 5.080、10.160、20.320 µA。改为 0.3 V 后，每单元为 5.238 µA。比例接近 1∶2∶4 仍会有绝对误差。换到真实负载后，应比较参考管和输出管的漏压、饱和余量和随机失配。这里只验证标称模型，未验证阵列匹配。

## 怎样读双输出的正负号

[双输出差分级](dual-n.json)的 A 管漏端叫 P1，B 管漏端叫 N1。两只上拉管共用固定栅偏置，两个漏端分别带 1 pF。以 `V(A) − V(B)` 为输入，在正常放大区，A 相对 B 上升时 P1 相对 N1 下降。因此这里把 `V(N1) − V(P1)` 定义为同相读数。先看 symbol 内的四个符号，再对右下角的读数顺序。

![双输出测试台，左边输入 A 为正，右边 N1 为正，负载下方给出相减顺序](dual-n-bench.png)

如果项目约定测 `V(P1) − V(N1)`，在 `bench` 增加 `"output_order": ["P1", "N1"]`。这会反转图中的输出正负标记和测量式，保留端口、连接、激励与负载。已有工程优先按原测量定义填写。默认由 `--inputs` 的第一个输入作为正参考，另一支路的漏端作为正输出。只适用于本例这种有源负载双输出级。三管差分级的测试台用电压源钳住两个输出，图中不标电压增益极性。符号表达读数约定，实际增益和工作点仍需前仿。

## 数字控制端用什么门形

同一个入口也能按上下拉连接画出三种静态互补 CMOS 门。先看实际门形和反相圆，再用左下方的预期逻辑表核对当前激励。`>` 所在的行由 `bench.drive` 决定。

![与非门原生测试台，A 高 B 低，左下方标出当前输入对应的理想逻辑行](nand-bench.png)

| 四端表 | 一眼应该看到什么 | 原生图 |
|---|---|---|
| [反相器](inv.json) | 共栅互补管、三角形与输出反相圆 | [核心](inv-core.png) · [symbol](inv-symbol.png) · [父级](inv-bench.png) |
| [与非门](nand.json) | NMOS 串联，PMOS 并联，D 形轮廓 | [核心](nand-core.png) · [symbol](nand-symbol.png) · [父级](nand-bench.png) |
| [或非门](nor.json) | PMOS 串联，NMOS 并联，内凹的输入边 | [核心](nor-core.png) · [symbol](nor-symbol.png) · [父级](nor-bench.png) |

```sh
python examples/smic18-mos-stages/draw_stage.py examples/smic18-mos-stages/nand.json --inputs A B --out work/nand-draft
```

反相器只指定 `--inputs A`。两输入门的 `--inputs` 决定 symbol 和真值表的输入顺序。串联管按真实路径放置。图中 B 网在右侧并联管的栅端用相同网名接回左边，避免穿过输出。检查二者是否为同一电气网络。表中每行都用理想开关的导通路径推导。夹具仅给出其中一组静态电压和负载，未测量逻辑电平、延时和驱动能力。

## 交给 agent

> 按本目录的五管例子画我的 MOS 级。先核对我的四端连接、尺寸和测试台设置，列出缺项。按真实支路摆放。新库生成后，打开测试台、核心和 symbol，指给我看参考支路、正负端依据和负载。核对导出的网表，报告还有哪些地方要看图确认。

## 先出绘图脚本

在仓库根目录运行。第一条生成源文件，第二条在具备授权 PDK、Virtuoso 和 SI 的环境中独立建库。两次各用一个新目录。把示例站点路径换成实际路径。

```sh
case_dir=examples/smic18-mos-stages
python "$case_dir/draw_stage.py" "$case_dir/five-n.json" --inputs A B --out work/five-draft
python "$case_dir/draw_stage.py" "$case_dir/five-n.json" --inputs A B --out work/five-native --cds-lib /path/to/site/cds.lib
```

只有第一步时，可读 `drawing.json` 的角色、端口坐标和预期端子，以及 `build.il`。它们不能证明图已保存或电气正确。原生模式会在工作目录内新建 `STAGE18_DEMO`。如果该库已经可见，程序会停止，保留原库。需要时通过 `--virtuoso`、`--si` 指定可执行文件，`--pdk` 指定本地 SMIC18 库名。生成前检查 `n18/p18` 的端子位置、160 DBU 网格和 CDF 参数。

从 `work/five-native` 启动 `virtuoso -restore open.il` 即可只读打开 `MOS_STAGE/schematic`、`MOS_STAGE/symbol` 和 `TB_MOS_STAGE/schematic`。库中的器件、文字、引脚与连线是原生可编辑对象。用原生编辑模式修改时，原始检查记录只描述修改前的版本。

需要把原图交给人看时，可直接用[五管例子的读图命令](../../docs/TOOLS.md#把核心和真实父级放在同一页)。先放大 `M3` 的栅漏短接点，再切到测试台核对 `XDUT` 的引脚和负载。

## 换成自己的级

- 复制同结构的 JSON。保留 `D/G/S/B` 真实方向和体端。器件名称、网名用字母开头的标量英文标识符。开环差分级 `--inputs` 的顺序决定激励和 symbol 从上到下的排列。核心按信号流排左右。电流镜省略该选项。
- `total_width_um` 已含全部并联器件，单指宽度为 `total_width_um / (fingers × multiplier)`。图上标的是总宽和沟道长，单位均为 µm。不要再乘一次指数量。
- `bench` 给出夹具条件。第一个输入电压为共模加一半差值，第二个为共模减一半差值。`differential_mV` 可为负值。带镜像参考管时指定 `reference_uA`，直接驱动尾管时给出 `bias_V`。外部共栅控制负载另需 `load_bias_V`。
- 两级例要求镜像负载差分级驱动共源级。输出电流源可共用尾管栅压，独立驱动时增加相应输入端和 `load_bias_V`。若有米勒电容，在 `devices` 中按实际 `PLUS/MINUS` 次序填入一只 `mim2` 的 `width_um` 和 `length_um`。没有该行就不画电容。
- 支持 NMOS 或 PMOS 输入，体端接所属电源轨。两管镜和三管差分级用 `force_V` 固定输出电位，带负载级用 `load_pF` 指定每个输出的电容。折叠级限这里的独立偏置、单端镜像输出结构。全差分 CMFB、两级放大器的串联消零电阻、独立体偏置等接法请保留原电路，按[绘图指引](../../skills/virtuoso-schematic/SKILL.md)另行安排。

## 复核已经生成的结果

```sh
python examples/smic18-mos-stages/draw_stage.py --verify work/five-native
```

`review.json` 记录保存检查、逐端核对结果、独立和父级 SI 导出的尺寸与连接、总栅面积以及图面提示。复核会重新推导绘图计划、比较文件摘要并重算已保存的证据，不重新读取当前 OA。将目录移到其他机器时保留原始文件字节。`geometry` 下的 `readability.inspect` 可定位压字、贴边等位置。即使列表为空，仍要在父级常用缩放下查看动态实例名、CDF 文字、端口和附近走线。

`effective.json` 包括核心 MOS 的 `fw/w/l/fingers/m` 和 MIM 的 `w/l/m/c`。有反馈子图时另读 `feedback.json`。核心总栅面积与 MIM 极板面积分列，均不含间距和布线。生成命令本身不跑前仿。需要性能设计时，继续看[带前仿的 OTA 案例](../smic18-ota-sizing/README.md)。

## 手改尺寸后刷新白色说明

新生成的差分级会随工程写出 `refresh_sizes.il`。在独立库中用编辑模式打开 `MOS_STAGE/schematic`，核对器件属性后，在 CIW 执行以下两行。将路径换成实际路径。

```lisp
load("/absolute/path/to/work/five-native/refresh_sizes.il")
vcsRefreshSizes(geGetEditCellView())
```

工具读取有效 CDF，用 `w × m` 更新带标记的 MOS 总宽，校对 `w = fw × fingers`。LDO 还可在 `LDO18_REG` 和 `TB_MOS_STAGE` 的编辑窗口分别刷新标记过的电阻、电容、功率管并联数、电源和激励说明。手写改动、找不到原实例的标记、旧图中未标记的说明和 PGA 档位均保留。工具不自动保存。看过间距后再 Check & Save，重新导出网表并检查实际父级。
