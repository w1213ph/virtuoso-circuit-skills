# 同一条 8 µA ADC 偏置支路，换工艺后怎样重新定尺寸

[250 fF 跨工艺重建](#复跑前面的-250-ff-对照) · [275 fF 首用与同批失配](#275-ff-首次试用题的判定范围) · [启动反馈与扩展 PVT](STARTUP_PVT.md) · [降低辅助电源峰值](STARTUP_PVT.md#降低辅助电源的开启电流)

把这句话交给 agent 就可以开始：“给 ADC 复制外部 8 µA 参考电流。参考节点接 250 fF，输出在 0.40–1.20 V 时误差不超过 8%，开启后 40 ns 内稳定。在 SKY130 和 GF180 各找一个达标且栅面积较小的方案，给我原理图和实测波形。”

250 fF 的确定性测试中，SKY130 的 **2.80/0.50 µm** 通过三个工况。把这对管的尺寸直接用于 GF180，最慢建立时间为 **41.31 ns**，超过 40 ns。在 GF180 重新测量电流密度后，每管取 **6.10/0.50 µm**，同一慢角测得 **37.91 ns**。[完整输入规格](../sky130-current-mirror/adc-bias.example.json)

## 275 fF 首次试用题的判定范围

在 8 µA、275 fF、全范围误差 8% 和开启建立 40 ns 的条件下，**SKY130 的 3 个确定性入围尺寸都没有在整批样本上达到联合通过**。三工况共同通过数最高的是 **5.70/1.00 µm，109/200**。GF180 的 7 个合法尺寸均未通过确定性筛选。历史归档中，直流误差合格且开启最快的 **11.85/0.50 µm** 在慢角仍需 **40.51 ns**。后来重跑了预算与慢角波形，20 ps 步长复核为 **40.79 ns**。本次局部失配抽样覆盖 SKY130 的确定性入围尺寸。 [预算与细步长复核](#仿真前先写下启动预算)

### 同一样本的两项测量

用原生测试台的器件尺寸和 275 fF 负载，在 ngspice 39 中用种子 `20261210` 生成 200 个向量。每个向量分别为参考管和镜像管设置 `vth0`、`toxe`、`voff` 的局部偏差。三个尺寸、TT/FF/SS 以及每个样本的 DC 和瞬态分析都沿用这些向量。零扰动样本对照原 DC 曲线与开启时间。

每个样本先扫 0.40–1.20 V 的 81 个点，取最大绝对电流误差。再固定输出为 0.80 V，从参考电流达到 99% 开始计时，检查输出何时进入该样本直流值的 ±1% 并保持到 300 ns 观察窗结束。最后进带时间在相邻样点间插值。三工况共同通过数按样本编号取交集。

| 每管 W/L (µm) | TT 联合 | FF 联合 | SS 联合 | 三工况共同 | 慢角最慢开启 |
|---|---:|---:|---:|---:|---:|
| 2.80 / 0.50 | 59/200 | 38/200 | 67/200 | 24/200 | 37.8 ns |
| 5.70 / 1.00 | 127/200 | 123/200 | 134/200 | **109/200** | 39.4 ns |
| 11.05 / 1.00 | 115/200 | 109/200 | 131/200 | 105/200 | 39.9 ns |

三个尺寸的 200 个样本在所测三工况都通过了开启。11.05/1.00 µm 慢角的 `s013` 和 `s068` 进带区间夹在 39.91–40.11 ns，用最大步长 0.02 ns 再仿，均约 39.92 ns 进带。`s013` 的全范围误差仍为 12.71%，`s068` 的误差为 3.80%。[逐样本结果](joint-275ff.csv)

![三种尺寸在各工况的全范围误差与开启时间，左下浅色区同时满足 8% 和 40 ns](images/first-use-275ff-joint.png)

### 让失配门槛参与选型

在 `requirements.json` 中填入 `min_joint_pass_pct`（大于 0 且不超过 100），可让确定性通过的尺寸继续按三工况联合通过数筛选。百分比按固定样本数向上取整，例如 50% 要 100/200 颗通过。满足门槛的尺寸再比较两管总栅面积。省略该字段时，沿用确定性选型，并在有实测数据时单列失配结果。

同一份 275 fF 归档去掉门槛，SKY130 选中面积最小的 2.80/0.50 µm，对应 24/200。门槛为 50% 时，5.70/1.00 µm 与 11.05/1.00 µm 均达到要求，前者两管面积较小而入选。首用题取 100% 检查整批样本，程序保留 **5.70/1.00 µm** 供诊断。GF180 当前缺少局部失配数据。它在其他规格下通过确定性工况时，显式失配要求仍显示待补测。样本通过比例适用于当前模型、向量和工况。

### 卡在哪，下一版怎样改

- **SKY130 先解决电流精度。** 从 2.80/0.50 µm 换到 5.70/1.00 µm 后，三工况联合通过由 24 颗升至 109 颗。后者在 FF 的 `s063` 样本于 1.20 V 输出 9.59 µA，比 8 µA 高 19.86%。下一版从 5.70/1.00 µm 出发，先用较长沟道降低输出电导、增加匹配面积，同时检查 0.40 V 时的输出顺从和参考节点的充电余量。
- **更大面积会拿走开启余量。** 5.70/1.00 µm 的慢角实测最慢约 39.4 ns，11.05/1.00 µm 已逼近 40 ns，而且联合通过略少。可把充电与稳态电流分开，试用启动时临时加大参考充电电流并在稳态恢复 8 µA。若系统能减小参考节点电容，再做负载对照。每个改型继续用固定向量复测两项。
- **GF180 先解决确定性开启。** 在输出误差达标的候选中，最快者慢角仍为 40.51 ns。充电时间约 `C·VGS/IREF`，后半段的一阶建立约 `ln(100)·C/gm`，其中 `C` 包括 275 fF 和两管栅电容。先对照充电辅助或参考端负载，再对确定性入围尺寸安排失配校准和抽样。

### 生成和复算 275 fF 题

```sh
python3 examples/cross-pdk-current-mirror/transfer.py run --optimize --requirements examples/cross-pdk-current-mirror/first-use.json --out work/adc-bias-275ff-joint
python3 examples/cross-pdk-current-mirror/transfer.py verify --out work/adc-bias-275ff-joint
```

有原始数据时，`verify` 只需 Python。打开输出的 `RESULTS.md` 查看确定性及联合判定。`matching-samples.csv` 中的 `draw_id` 可以对齐工况，`raw_directory` 指向含 `input.spice`、`currents.dat` 和 `startup.dat` 的批次目录。复算从原始数据重建逐样本结果。本题返回 `1`，SKY130 的诊断为联合样本不足，GF180 的诊断为慢角建立超时。用 `transfer.py open sky130 bench --out work/adc-bias-275ff-joint` 打开诊断测试台。

### 仿真前先写下启动预算

新运行在慢角器件表生成后，先写 `sky130/PRE_SIM_BUDGET.md` 与 `gf180/PRE_SIM_BUDGET.md`，再仿真两种工艺的候选。按候选宽度插值得出参考管二极管连接时的 VGS、gm，并估计参考管和 0.80 V 输出管的 Cgg。第一项 `C·VGS/IREF` 估计充电，第二项 `ln(100)·C/gm` 估计进入 1% 稳态带的时间。候选选型仍根据真实 DC、瞬态和失配结果。

实跑的 17 个尺寸中，慢角模拟值减去预算的差值约为 −4.76 至 +1.36 ns。GF180 最快候选 11.85/0.50 µm，预算为 **28.45 ns 充电 + 11.11 ns 建立**。充电已经占去约七成时限。整批候选模拟中它的慢角为 40.91 ns，最大步长收细至 20 ps 后插值为 **40.79 ns**。这个案例的有效比较变量是参考端电容、启动时注入电流和实际建立时限。SKY130 三个原始尺寸仍为 **24、109、105 / 200** 颗联合通过。后面的小节展示加入实体启动辅助后取得的结果。

改用 225 fF 的新任务时，另以两档沟道长度复跑两种工艺。两版入选尺寸的慢角分别测得 30.91 ns 和 34.31 ns，可与 LDO 共用一个前仿入口从波形复算。 [225 fF 建立试题](settling-replay/prelayout.json) · [复算命令](../../docs/TOOLS.md#从原始建立波形生成验收报告)

### 加长沟道与启动辅助的配对复测

在同一 8 µA、275 fF 测试台上重建 5.70/1.00 µm，按样本编号复现原来的 109 颗。用同一批 200 个核心失配向量比较四种几何，电流误差和开启仍用原来的 8% 和 40 ns 判据。表中计数取 TT、FF、SS 的样本交集。

| 每管 W/L (µm) | 两管栅面积 (µm²) | 直流通过 | 开启通过 | 联合通过 | 最慢开启 |
|---|---:|---:|---:|---:|---:|
| 5.70 / 1.00 | 11.40 | 109/200 | 200/200 | 109/200 | 39.40 ns |
| 5.70 / 1.25 | 14.25 | 137/200 | 0/200 | 0/200 | 41.55 ns |
| 5.70 / 1.50 | 17.10 | 154/200 | 0/200 | 0/200 | 43.87 ns |
| 8.55 / 1.50 | 25.65 | 146/200 | 0/200 | 0/200 | 44.38 ns |
| 4.00 / 2.00 | 16.00 | 188/200 | 0/200 | 0/200 | 49.91 ns |

在 1.50 µm 沟道上加宽到 8.55 µm，虽然增加了面积，实测 TT `gm/ID` 也从 14.06 升至 16.10 V⁻¹，电流误差通过数从 154 降至 146。4.00/2.00 µm 的 TT `gm/ID` 为 10.87 V⁻¹，直流通过数最高，适合作为启动辅助的对照。

给 4.00/2.00 µm 的参考节点增加一只 **1.26/2.00 µm SKY130 PMOS**，源极与体端接 VDD，漏极向参考节点充电。测试台在 8 µA 参考开始上升时给出低有效的 `assist_n`，12 ns 后撤除低电平。12 ns 与 18 ns 的脉冲都通过名义开启条件，取较短窗口复跑统计。主镜像两管继续沿用原向量，辅助管另按固定种子加入独立局部失配。计时仍从主参考电流达到 99% 开始。

加辅助后，TT、FF、SS 的联合通过数分别为 **189、188、197**，三工况共同通过 **188/200**。相对原基线新增 **79 颗**，原通过的 **109 颗**均保住。慢角最差由 49.91 ns 降至 38.24 ns，同一尺寸的逐样本直流判定保持一致。三只管总栅面积为 18.52 µm²，测试台提供启动控制。FF 的辅助支路峰值约 62.85 µA，输出最大绝对峰值约 25.76 µA（`s123`）。图中的 `s057` 有最大的相对过冲，冲到自身稳态电流的 3.18 倍。过冲出现在建立完成前，交付时应按 ADC 前级允许的启动电流与过冲另行核对。

![同一慢角样本的进带时间，以及快角样本的输出过冲](images/refine-275ff-transient.png)

下面的 `--baseline` 接收前一节 275 fF 的原始证据目录，也可使用配对失配包中的 `evidence`。重建时用 Python、Xschem 和 ngspice，已有原始结果时两条 `verify` 命令只需 Python。尺寸对照由 Xschem 导出，辅助 PMOS 与外部控制时序写在实测 SPICE 测试台的 `input.spice` 中。

```sh
python3 examples/cross-pdk-current-mirror/refine_275ff.py run --baseline work/adc-bias-275ff-joint --out work/adc-bias-275ff-sizes
python3 examples/cross-pdk-current-mirror/startup_assist.py run --sizes work/adc-bias-275ff-sizes --candidate length-2p00 --out work/adc-bias-275ff-assist
python3 examples/cross-pdk-current-mirror/refine_275ff.py verify --out work/adc-bias-275ff-sizes
python3 examples/cross-pdk-current-mirror/startup_assist.py verify --out work/adc-bias-275ff-assist
```

### 启动限流降低快角过冲

把辅助支路改为 `VDD → PMOS → 高阻多晶硅电阻 → IREF`，让电阻限制给 275 fF 的充电电流。在原辅助管上单纯把脉冲缩到 9 ns，慢角名义建立变为 40.89 ns。在 2.52/0.50 µm 的辅助管上串入 0.35/18 µm 的电阻，8 ns 脉冲的快角名义输出峰值反而升至 44.45 µA。增大串联电阻后，选两组峰值和建立时间都有余量的组合做配对复测。

| 辅助支路 | 多晶硅 W/L (µm) | 条带 W×L (µm²) | FF 输出峰值 | 注入 IREF 峰值，FF / 三工况最高 | SS 最慢建立 | 三工况共同通过 |
|---|---:|---:|---:|---:|---:|---:|
| 1.26/2.00 µm PMOS，12 ns | — | — | 25.76 µA | 62.85 / 62.85 µA | 38.24 ns | 188/200 |
| 2.52/0.50 µm PMOS，6 ns | 0.35 / 50 | 17.50 | **10.78 µA** | **27.71 / 28.67 µA** | **33.68 ns** | **188/200** |
| 2.52/0.50 µm PMOS，7 ns | 0.35 / 65 | 22.75 | 9.91 µA | 21.54 / 22.35 µA | 34.98 ns | 188/200 |

两组限流版的 TT、FF、SS 分别通过 189、188、197 颗，保住原来全部 188 个通过编号。200 颗均通过 40 ns，余下 12 颗卡在 0.40–1.20 V 内的 8% 误差。50 µm 版比 65 µm 版少用 5.25 µm² 的电阻条带，慢角多留 1.31 ns 余量。65 µm 版适合优先降低充电峰值的测试目标。两版三只 MOS 的总栅面积均为 17.26 µm²。表中的面积为尺寸乘积，接触孔和间距另计。

![同一快角样本的输出和 IREF 注入电流，以及同一慢角最慢样本进带时间](images/shaping-275ff-transient.png)

表中统计使用 0.2 ns 最大步长。将各版的极值样本用 0.02 ns 最大步长复跑，50 µm 版分别测得 10.74 µA、28.63 µA 和 33.69 ns。直接辅助版的快角关断尖峰对步长更敏感，同一编号的 IREF 峰值变为 66.55 µA。

辅助控制仍由测试台给出。SKY130 高阻多晶硅模型与 MOS 使用同一锁定版本，保留电阻温度项、寄生电容、独立的体电阻和接触电阻局部偏差。三工况使用同一种全局电阻模型。Xschem 工程导出核心镜像，辅助管、电阻和脉冲在实测 SPICE 测试网表中连接。

从仓库根目录运行，`--previous` 指向本页上一节的直接辅助仿真输出，也可以用离线复算包的 `direct` 目录。`--out` 指向新的输出目录。

```sh
python3 examples/cross-pdk-current-mirror/startup_shaping.py run --previous work/adc-bias-275ff-assist --out work/adc-bias-275ff-shaping --paired poly50-6ns poly65-7ns
python3 examples/cross-pdk-current-mirror/startup_shaping.py verify --out work/adc-bias-275ff-shaping
```

用 `summary.json` 查看各角峰值和 `paired_vs_direct` 的得失编号，用 `paired-*/matching-samples.csv` 找到对应的网表与波形。已有输出时，`verify` 只需 Python。

### 拆开静态失配和输出电压敏感度

以 50 µm 高阻多晶硅、6 ns 辅助的 188/200 版为基线。每条 DC 曲线用 `E(V) = 100 × (IOUT(V)/8 µA − 1)` 表示带符号误差，并拆成 `E(0.80 V)` 与 `E(V) − E(0.80 V)`。再减去名义点的误差，估计失配对 0.80 V 偏差的贡献。最终验收直接取原始 0.40–1.20 V 曲线的最大绝对误差。

基线的 12 个失败编号都在 FF 超限。`s063` 在 0.80 V 已偏高 **8.92%**。另外 11 个样本的中心点在限值内，到区间端点时，电压变化再沿偏差方向增加约 **2.81–3.10 个百分点**，把误差推过 8%。名义 FF 曲线从 0.40 V 到 1.20 V 的变化为 **5.95 个百分点**。加长沟道用于减少输出电导，同时增加匹配面积。

| 核心每管 W/L (µm) | 两管栅面积 (µm²) | FF 名义误差跨度 | FF 输出峰值 | FF 最大相对超调 | SS 最慢建立 | 联合通过 |
|---|---:|---:|---:|---:|---:|---:|
| 4.00 / 2.00 | 16.00 | 5.95 个百分点 | 10.78 µA | 27.95% | 33.68 ns | 188/200 |
| **4.00 / 2.50** | **20.00** | **4.81 个百分点** | **8.55 µA** | **0.87%** | **39.01 ns** | **199/200** |
| 5.00 / 2.50 | 25.00 | 5.15 个百分点 | 8.57 µA | <0.01% | 38.04 ns | 195/200 |

沿用同一启动支路和原 200 个核心失配向量。4.00/2.50 µm 版的 TT、FF、SS 分别通过 199、199、200 颗，保住全部 188 个原通过编号，救回 11 颗。FF 的 0.80 V 电流误差标准差从 2.69 降至 2.08 个百分点。`s063` 的 0.80 V 误差回到 **+6.86%**，FF 的 1.20 V 仍有 **+9.13%**。加长到 3.00 µm 的另一候选在 SS 名义建立为 43.35 ns，因此停在名义筛选。4.00/2.50 µm 版的 FF 辅助注入峰值为 27.73 µA，原 4.00/2.00 µm 版为 27.71 µA。

用 0.02 ns 最大步长重跑 4.00/2.50 µm 版的极值样本。SS `s111` 建立时间为 **39.03 ns**。FF `s063` 的输出峰值为 **8.55 µA**，相对超调最大的 `s134` 复查为 **0.60%**。

![原来失败的同一批 12 个样本，在快角加长沟道前后的带符号静态误差](images/static-275ff-dc.png)

`--previous` 指向上一节完整的启动限流输出目录，内含 `paired-poly50-6ns`。有原始数据时，`verify` 只需 Python，从原波形重算每个通过编号与失败原因。

```sh
python3 examples/cross-pdk-current-mirror/static_accuracy.py run --previous work/adc-bias-275ff-shaping --out work/adc-bias-275ff-static --paired w4-l2p5 w5-l2p5
python3 examples/cross-pdk-current-mirror/static_accuracy.py verify --out work/adc-bias-275ff-static
```

### 只加长输出管降低电压敏感度

以 4.00/2.50 µm、50 µm 电阻和 6 ns 辅助版为基线。初筛将两管长增至 2.85 µm，`s063` 的 FF 静态误差可进入 8%，但为满足慢角开启而延长脉冲后，快角输出峰值升到 16.05 µA。参考管继续用 **4.00/2.50 µm**，从固定参考偏置的输出管扫描中选取 **4.12/2.65 µm**，启动支路继续采用 50 µm 和 6 ns。Xschem 原生网表和仿真工作点分别回读两只管的尺寸。

| 指标 | 两管 4.00/2.50 µm | 输出管 4.12/2.65 µm |
|---|---:|---:|
| `s063` 在 FF、0.80 V 的误差 | +6.86% | +5.55% |
| `s063` 在 FF、1.20 V 的误差 | +9.13% | **+7.70%** |
| FF 名义全范围误差跨度 | 4.81 个百分点 | 4.56 个百分点 |
| FF 输出峰值 | 8.55 µA | **8.44 µA** |
| FF 最大相对超调 | 0.87% | **<0.01%** |
| SS 最慢建立 | 39.01 ns | **39.61 ns** |
| 原 200 颗三工况联合通过 | 199/200 | **200/200** |

`s063` 从 0.80 V 到 1.20 V 的误差增量由 **2.26** 降到 **2.14 个百分点**。输出长沟道降低了电压敏感度，重新选宽同时把 0.80 V 的工作点偏差拉低。原 199 个通过编号全部保住。全部三工况、200 个样本的最大绝对电流误差是 TT 的 7.76%。SS 最慢样本 `s111` 用 20 ps 最大步长复测为 **39.62 ns**，距 40 ns 约 0.38 ns。两管总栅面积由 **20.00** 增至 **20.92 µm²**。

![快角 s063 的静态误差与慢角 s111 的建立时间在只加长输出管前后的实测对照](images/compliance-275ff.png)

`--previous` 指向本页静态误差归因的原始输出目录，`verify` 从原始网表、DC 曲线和瞬态数据重算基线、候选与通过编号。

```sh
python3 examples/cross-pdk-current-mirror/output_sensitivity.py run --previous work/adc-bias-275ff-static --out work/adc-bias-275ff-compliance --trial out2p65-w4p12-6ns
python3 examples/cross-pdk-current-mirror/output_sensitivity.py verify --out work/adc-bias-275ff-compliance
```

### 扩展 PVT 与高电源开启过冲

冻结参考管 4.00/2.50 µm、输出管 4.12/2.65 µm 和 50 µm、6 ns 启动支路。按 `pvt-275ff.json` 分别组合 TT、SS、FF、SF、FS，−40、27、85 °C，以及 1.62、1.80、1.89 V。1.89 V 是当前试验采用的高电源点。主参考由理想 8 µA 电流源提供，电源变化施加在实际辅助 PMOS 和脉冲驱动上。[SKY130 1.8 V 器件模型范围](https://skywater-pdk.readthedocs.io/en/main/rules/device-details.html)

**45/45 名义点**均满足 8% 和 40 ns。名义最坏误差为 FS、85 °C、1.62 V 的 **3.48%**，名义最慢建立为 SS、85 °C、1.62 V 的 **39.35 ns**。从新条件中选两个偏斜角和出现最大名义启动峰值的快冷高电源点，用原来的同一批 200 个局部失配向量复核。

| 新工况 | 最坏静态误差 | 最慢建立 | 输出峰值 | 最大相对过冲 | 8% 与 40 ns 联合通过 |
|---|---:|---:|---:|---:|---:|
| FS / 85 °C / 1.62 V | 7.69% | 39.26 ns | 8.32 µA | <0.01% | 200/200 |
| SF / −40 °C / 1.89 V | 7.70% | 17.29 ns | 9.36 µA | 14.30% | 200/200 |
| FF / −40 °C / 1.89 V | 7.70% | 18.31 ns | 9.78 µA | 19.48% | 200/200 |

三组新条件共同通过的仍是原来的 200 个编号。上表的相对过冲按各样本自己的稳态电流计算。FF、−40 °C 的整批输出峰值从 **1.80 V 时的 8.44 µA** 增加到 **1.89 V 时的 9.78 µA**。余下的扩展 PVT 点保留名义结果。

![扩展工况中各工艺角的名义建立和过冲，以及原 200 颗在三个重点工况的极值](images/expanded-pvt-275ff.png)

```sh
python3 examples/cross-pdk-current-mirror/pvt_screen.py run --previous work/adc-bias-275ff-compliance --out work/adc-bias-275ff-pvt
python3 examples/cross-pdk-current-mirror/pvt_screen.py paired --nominal work/adc-bias-275ff-pvt --out work/adc-bias-275ff-pvt-paired --condition fs_85C_1.62V --condition sf_-40C_1.89V --condition ff_-40C_1.89V
python3 examples/cross-pdk-current-mirror/pvt_screen.py verify --out work/adc-bias-275ff-pvt-paired
```

使用新目录保存扩展筛选和抽样。`summary.json` 记录每个工况的测值与原始文件路径，各重点工况在 `paired` 下保存逐样本 CSV。验证已有证据只需 Python。

参考节点反馈版由两只 NMOS 调节充电通路。同一批 200 颗在六个工况全部通过，FF 高电源的最大相对过冲由 19.48% 降至 0.031%，SS 低电源最慢建立为 38.47 ns。[反馈支路、波形和复算命令](STARTUP_PVT.md)

进一步缩小辅助 PMOS 并在源端限流，同一批 FF 高电源的辅助电源峰值从 191.05 µA 降到 51.39 µA。六个工况仍共同通过 8% 和 40 ns，SS 最慢建立为 38.98 ns。[供电峰值、六工况结果与逐颗复算](STARTUP_PVT.md#降低辅助电源的开启电流)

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
