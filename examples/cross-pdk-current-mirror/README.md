# 同一条 8 µA ADC 偏置支路，换工艺后怎样重新定尺寸

把这句话交给 agent 就可以开始：“给 ADC 复制外部 8 µA 参考电流。参考节点接 250 fF，输出在 0.40–1.20 V 时误差不超过 8%，开启后 40 ns 内稳定。在 SKY130 和 GF180 各找一个达标且栅面积较小的方案，给我原理图和实测波形。”

250 fF 的确定性测试中，SKY130 的 **2.80/0.50 µm** 通过三个工况。把这对管的尺寸直接用于 GF180，最慢建立时间为 **41.31 ns**，超过 40 ns。在 GF180 重新测量电流密度后，每管取 **6.10/0.50 µm**，同一慢角测得 **37.91 ns**。[完整输入规格](../sky130-current-mirror/adc-bias.example.json)

## 275 fF 首次试用题的判定范围

首次试用题把参考端负载增至 275 fF，维持 8 µA、8% 最大直流误差、40 ns 开启建立。SKY130 仍有尺寸通过三个确定性工况，其最小栅面积的候选是 **2.80/0.50 µm**，最大直流误差 **6.16%**、最慢建立 **37.31 ns**。GF180 本次搜索没有尺寸通过确定性筛选，直流误差在限值内最快的 **11.85/0.50 µm** 仍需 **40.51 ns**。

对于同一电流镜，参考电流先给节点电容充电，约需 `C·VGS/IREF`，随后在参考管的跨导作用下进入 1% 稳态带，约需 `ln(100)·C/gm`。报告采用外部负载和按宽度缩放的两管 TT 表值 Cgg，VGS、gm 取慢角实测工作点。这给出了 GF180 为什么不易达到 40 ns 的量级估算。单纯增大 W 还会增加栅电容，候选的实际开通时间以原生网表仿真为准。

新一轮 `run --optimize` 对每个通过确定性筛选的 SKY130 尺寸做局部失配直流抽样。两只管分别抽取 `vth0`、`toxe`、`voff`，使用固定种子和锁定模型自带的几何缩放关系。零扰动直流曲线对照原测试台，参考管额外测试正、负 1σ。TT、FF、SS 各用同一批 200 个样本，每个样本均扫 0.40–1.20 V，按全范围最大电流误差计数。报告分别给出确定性筛选与局部失配结果，随机失配下的开启时间、GF180 局部失配和硅片良率均待验证。

用原 275 fF 测试台与锁定模型在 ngspice 39 复跑，三个确定性通过尺寸都出现了随机失配超差。

| 每管 W/L (µm) | 最慢确定性建立 | TT | FF | SS |
|---|---:|---:|---:|---:|
| 2.80 / 0.50 | 37.31 ns | 59/200 | 38/200 | 67/200 |
| 5.70 / 1.00 | 39.31 ns | 127/200 | 123/200 | 134/200 |
| 11.05 / 1.00 | 39.91 ns | 115/200 | 109/200 | 131/200 |

最小面积的 2.80/0.50 µm 尺寸在 0.80 V 处的误差标准差为 8.50%–8.80%，已超过 8% 的全范围误差预算。加大尺寸改善了这批局部失配样本，但慢角开启只剩 0.09–0.69 ns 的确定性余量。

## 从器件表选到实际原理图

两种工艺各自扫描 NMOS 和 PMOS。每种极性取 0.50、1.00 µm 两档沟道长度，参考管宽为 2 µm，|VDS| 取 0.35、0.65、1.20 V，体偏置取零和 0.15 V 反偏。每条曲线以 10 mV 步长将 |VGS| 从零扫到对应电源电压。以下是本例的三组确定性工况。

| 工况 | 温度 | SKY130 1.8 V MOS 供电 | GF180MCU 3.3 V MOS 供电 |
|---|---:|---:|---:|
| TT | 27 °C | 1.80 V | 3.30 V |
| SS | 85 °C | 1.62 V | 2.97 V |
| FF | −40 °C | 1.80 V | 3.30 V |

两套表分别含 **12,600** 和 **23,040** 条工作点记录。选尺寸时，两边都用 TT、VDS = 0.65 V、VBS = 0 V 的 NMOS 行，寻找最接近 15 V⁻¹ 的 gm/ID，然后用 **W = 8 µA ÷ (ID/W)** 起算，按 0.05 µm 取整。本例比较的单指宽度范围为 0.50–20 µm。以短管为例，两种工艺用到了不同的表行。

| 工艺 | 表内 VGS | 表内 gm/ID | 表内 ID/W | 计算 W → 原理图 W | 整电路 TT 参考支路 gm/ID |
|---|---:|---:|---:|---:|---:|
| SKY130 | 0.72 V | 14.90 V⁻¹ | 2.883 µA/µm | 2.775 → 2.80 µm | 14.99 V⁻¹ |
| GF180MCU | 0.75 V | 15.20 V⁻¹ | 1.306 µA/µm | 6.123 → 6.10 µm | 15.03 V⁻¹ |

每个候选都生成可编辑的 Xschem 核心图、symbol 和父级测试台。脚本从原生网表回读 D/G/S/B、W/L、指数量、结面积和周长，再从 ngspice 内部 MOS 工作点按米回读 W、L，核对两支管的实际偏置和 gm/ID。父级的 IREF 从左侧向左引出、IOUT 向右、VSS 从底部向下。

![GF180 入选电流镜的原生 Xschem 视图，左为参考支路，右为输出支路，底部回到 VSS](images/gf180-mirror.png)

## 直流误差、速度与面积怎样取舍

| 工艺与取法 | 单管 W/L (µm) | 两管栅面积 ΣWL (µm²) | 三工况最大电流误差 | 三工况最慢建立 | 按原规格 |
|---|---:|---:|---:|---:|---|
| SKY130 短管 | 2.80 / 0.50 | 2.80 | 6.16% | 34.11 ns | 选中 |
| SKY130 长管 | 5.70 / 1.00 | 11.40 | 5.22% | 36.11 ns | 达标 |
| GF180 短管 | 6.10 / 0.50 | 6.10 | 5.93% | 37.91 ns | 选中 |
| GF180 长管 | 12.10 / 1.00 | 24.20 | 2.78% | 42.71 ns | 建立超限 |
| GF180 照搬 SKY130 短管 | 2.80 / 0.50 | 2.80 | 4.46% | 41.31 ns | 建立超限 |

照搬尺寸的 GF180 参考管在 TT 的实际 gm/ID 为 **11.74 V⁻¹**。它的直流误差仍然达标，增加的建立时间会影响 ADC 使用这路偏置的时刻。GF180 长管进一步改善了直流精度，同时占用约四倍于本工艺短管的栅面积，慢角也超过时限。两种工艺都按最小栅面积从通过全部约束的本工艺候选中选择。

![左图为实测 gm/ID 对电流密度；右图为三种尺寸在慢角的开启波形、±1% 稳定带与 40 ns 时限](images/sizing-and-settling.png)

直流检查覆盖 0.40–1.20 V 之间的 81 个输出电压。建立时间从参考电流达到设定值的 99% 起算，输出固定在 0.80 V，进入并持续保持在该工况直流输出电流的 ±1% 才算稳定。250 fF 接在参考端，参考电流由测试台提供。ΣWL 只计核心两只 MOS 的栅面积。当前测量覆盖这三组前仿工况，失配、参考源本身的启动和芯片实占面积需要各自的验证。

## 用你自己的电流、负载和时限选尺寸

把需求交给 agent，例如“给 ADC 复制 10 µA 外部参考，参考端接 200 fF，输出 0.40–1.20 V 时误差最多 7%，开启后 40 ns 内建立。选达标且两管栅面积最小的尺寸，给我图和波形”。让 agent 把确认的四个数写入输入文件，并保留原话。建立时间沿用上面的 0.80 V 输出、99% 开启、±1% 稳态判据。[可直接修改的输入文件](sizing.example.json)

在仓库根目录运行。输出目录必须是新目录。

```sh
python3 examples/cross-pdk-current-mirror/transfer.py run --optimize --requirements examples/cross-pdk-current-mirror/sizing.example.json --out work/my-bias
python3 examples/cross-pdk-current-mirror/transfer.py verify --out work/my-bias
python3 examples/cross-pdk-current-mirror/transfer.py open sky130 bench --out work/my-bias
python3 examples/cross-pdk-current-mirror/transfer.py open gf180 core --out work/my-bias
```

`open` 可查看确定性通过候选，也可打开全部超限时的诊断候选。没有仿真的合法候选时，从 `RESULTS.md` 查看被排除的宽度。`--locate` 可在无图形环境的终端直接打印可编辑文件路径。搜索结果为退出码 `1` 时，仍可复算和开图。

每种工艺在两档 L 上试 10、12、15、18、20、22 V⁻¹ 六个 gm/ID 目标。由本工艺实测 ID/W 算出的 W 按 0.05 µm 取整，跳过不在 0.50–20 µm 内的宽度，合并相同 W/L。每个合法尺寸都生成原理图并测三个工况，再从通过确定性筛选的尺寸里选最小总栅面积。以下为 ngspice 39 的确定性前仿结果。

| 10 µA、200 fF、7%、40 ns | 目标 15 V⁻¹ 的短管，两管栅面积 | 搜索选中的单管 W/L | 选中两管栅面积 | 最大误差 | 最慢建立 |
|---|---:|---:|---:|---:|---:|
| SKY130 | 3.45 µm² | 1.15 / 0.50 µm | 1.15 µm² | 6.55% | 27.31 ns |
| GF180MCU | 7.65 µm² | 2.50 / 0.50 µm | 2.50 µm² | 4.63% | 28.31 ns |

另一组规格为 8 µA、320 fF、8%、42 ns。SKY130 的 10 个和 GF180 的 7 个合法尺寸全部超限。SKY130 有一版在慢角 39.91 ns 建立，但快角在 1.20 V 的误差达到 8.98%。GF180 中直流达标的最快一版在慢角仍需 46.71 ns。打开 `RESULTS.md` 可以沿每一行找到决定判定的 DC 或瞬态数据，也能打开超限的原理图排查。观察窗结束仍未建立时，报告给出实际观察时长的下界。

### 本机没有仿真环境时

可以让 agent 把输入 JSON 提交到 GitHub 的 **Cross-PDK ADC bias sizing and waveform replay → Run workflow → requirements**。手动运行需要该仓库的写权限。首次使用者可以在自己的 fork 启用 Actions，再提交自己的规格。输入留空会跑上表的 10 µA 算例。[打开工作流](https://github.com/w1213ph/virtuoso-circuit-skills/actions/workflows/cross-pdk-sizing.yml) · [GitHub 手动运行说明](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/manually-run-a-workflow)

下载当次运行的 **adc-bias-project** 并解压。双击 `index.html` 就能看到本次规格、限制尺寸的直流和开启波形、Xschem 导出的核心、符号和父级图。每张原理图旁都能打开可编辑源文件。若本工艺的合法候选都超限，页面标出排查用的版本。若所有宽度都被排除，则在报告列出超范围的查表结果。

在解压目录运行 `python bias.py`，会从原始数据复算。返回 0 表示两种工艺各有尺寸通过确定性筛选，1 表示至少一种工艺在此次搜索中没有确定性通过者，2 表示输入、运行或证据有误。局部失配另列在输出和报告中。Windows 复算只需 Python 3。若要在自己的 Linux 仿真环境重新设计，编辑 `my-bias.json` 后运行 `python3 bias.py run --out my-design`。工具会重新查表、建图和前仿，结果在 `my-design/RESULTS.md`。旧版 v1 发布包只含确定性证据，可用于历史复算。[下载历史示例工程](https://github.com/w1213ph/virtuoso-circuit-skills/releases/download/adc-bias-first-use-v1/adc-bias-275ff.zip)

## 复跑前面的 250 fF 对照

在仓库根目录执行下面的命令。生成需要 Python 3、Xschem 和 ngspice。首次运行会下载两个固定版本的公开模型，输出写入新的目录。用 Debian trixie 可以通过 `apt-get install python3 xschem ngspice ca-certificates` 安装依赖。

```sh
python3 examples/cross-pdk-current-mirror/transfer.py run --out work/transfer
python3 examples/cross-pdk-current-mirror/transfer.py verify --out work/transfer
sh work/transfer/gf180/short/open.sh core
sh work/transfer/gf180/short/open.sh bench
```

打开输出根目录的 `RESULTS.md` 即可找到每种工艺选中的图和对应查表行。`summary.json` 保存三组工况下两支管的工作点、最差误差以及建立时间。想查 GF180 的短管时，看 `gf180/short/sizing.json`，再对照 `gf180/short/tt/op.dat` 和 `gf180/short/ss/transient.dat`。

已有离线模型时，`--sky130-models` 和 `--gf180-models` 分别接收与锁文件目录结构一致的上游源树。每份输入先校验 SHA-256。SKY130 的上游选项使用微米缩放，GF180 的原始 ngspice 子电路用 `nmos_3p3`、`pmos_3p3`，长度显式写 `u`、结面积显式写 `p`。GF180 的 TT 映射到 `typical`，三组确定性工况均关闭全局统计与局部失配开关。[SKY130 输入锁](../sky130-current-mirror/models.lock.json) · [GF180 输入锁](gf180-models.lock.json) · [GF180 原始模型](https://github.com/google/globalfoundries-pdk-libs-gf180mcu_fd_pr/blob/9f992d5a9186d1f7820c58f039c484ad35b2edea/models/ngspice/sm141064.ngspice)

默认工作流另附 `cross-pdk-reference-250fF`，可用同一个 `verify` 命令从原始曲线复核这组历史对照。[仿真工作流与下载入口](https://github.com/w1213ph/virtuoso-circuit-skills/actions/workflows/cross-pdk-sizing.yml)
