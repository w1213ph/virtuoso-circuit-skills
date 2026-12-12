# 从 C.-C. Liu 的论文搭建 10 位异步 SAR ADC

给 Agent 一条可执行的需求。

> 用我已经配置的 SMIC18 环境复现 Liu 的单调切换 SAR。保持 1.2 V、50 MS/s，先用双轨版检查第 725 码和 511/512 邻域，再比较 1 V 和固定 1.013 V 参考。给我可编辑的原理图和测试台，分别报告超时、码差、频谱与各路功耗。

[论文原文，JSSC 2010](https://sscas.ee.ncku.edu.tw/web/files/journal/2010JSSC_A_10-bit_50-MS-s_SAR_ADC_with_a_Monotonic_Capacitor_Switching_Procedure.pdf) · [DOI](https://doi.org/10.1109/JSSC.2010.2042254) · [顶层 symbol](liu/symbol.png) · [原生测试台](liu/mim-bench.png) · [逐帧对照](liu-dual-frames.csv) · [全码中心](liu-centers.csv) · [8 位入门版](README.md)

![双轨整机。左侧差分采样，中间动态比较，右侧控制，上下是对称的分段 MIM 阵列](liu/dual-adc.png)

**建议从 `--dual` 开始。** 18 张原生原理图、17 个 symbol，展开 420 只 MOS。两个阵列由 PDK 的 MIM 构成。TT 下固定 1.013 V 参考，1024 个码中心逐个读对。切到统计器件后，首批 4 个失配样本出现了明显的整段偏移。下面的标称数字、噪声试验和失配诊断分别给出。

## 先追一帧

在仓库根目录运行。下列前两条只用 Python 标准库。

```sh
sar=examples/monotonic-sar-adc/liu.py
python3 "$sar" ideal
python3 "$sar" draft --dual --oa work/dual-draft
python3 "$sar" ideal --fft
```

1. 看 `example_725`。VIP 为 0.80849609375 V，VIN 为 0.39150390625 V。首个判决为 1，正侧最高位底板放电，理想 TP 下降 0.5 V。十次比较、九次切换，理想输出 `1011010101`。末位只读数。
2. 打开 `drawing.json` 的 `LIU10_ADC`。XIN 连接两条顶板，XCMP 输出 OP、ON、VALID。XSAR 回送 CLKC，并向上下两个 DAC 发出各九条控制线。
3. 进入测试台。SAMP 每隔 20 ns 拉高 4 ns。下降沿读取输入，CLKC 低时比较。每个 VALID 后检查相应 STEP，最后一级产生 DONE。下一帧开始前约 0.25 ns 检查输出和 DONE 的保持。阶梯源可能已切到下一输入，不能把读数时刻的输入当作本帧采样值。

![差分输入、外部偏置、采样时钟、参考及 11 个观测负载](liu/mim-bench.png)

`ideal` 按理想二进制阵列遍历 1024 个码中心。每边 511 个切换单元和 1 个固定单元，每个 4.8 fF。理想平均开关能量为 255.5 Cu·Vref²。`--fft` 用 NumPy 算理想量化器，差分峰值 0.999 V。原生双轨版的差分峰值为 0.95 V。

## 用真实工艺重建和复测

使用有授权的 PDK、Virtuoso、SI、Spectre 和 Python。按[本地配置示例](../smic18-bias-mirror/cadence.example.json)另存 `site.json`，设置真实工具、工艺库、模型和基础库表。工作目录要新建，基础库表中应没有同名 `LIU10_DEMO`。各版本在独立目录打开。下面的命令接续前面的 `sar` 变量。

```sh
python3 "$sar" build --dual --site site.json --oa work/dual
python3 "$sar" verify --dual --oa work/dual
python3 "$sar" run --dual --site site.json --oa work/dual --case anchor --out work/point
python3 "$sar" replay --dual --oa work/dual --case anchor --out work/point
```

`build` 在本地创建库，Check & Save，回读端子、方向及有效 CDF，导出顶层和测试台的两套 SI。进入 `work/dual` 启动独立 Virtuoso，在 CIW 执行 `load("open.il")`，可只读打开原理图、symbol 和测试台。编辑时保留原库，在副本中操作。

`verify` 按 SI 的实际端口顺序核对子级、父级和每只器件，统计总栅宽、总栅面积及叠板面积。自定义 PDK 库名时，给离线命令加 `--pdk 实际库名`。`run` 从已保存的 SI 启动，手改 OA 后需重新导出验证。保留整个结果目录，`replay` 会核对输入、模型依赖、回执、日志和 PSF。电路定义见 [liu_circuit.py](liu_circuit.py)，图面见 [liu_views.py](liu_views.py)，解码见 [liu_sim.py](liu_sim.py)。

```sh
run_adc() {
  case_name=$1
  result=$2
  shift 2
  python3 "$sar" run --dual --oa work/dual --site site.json --timing \
    --case "$case_name" --out "work/$result" "$@"
}
run_adc edges edges-tt
run_adc mid mid-ss0 --corner ss --temperature 0
run_adc cal-sine low-noise --noise 3761 100000 10000000000
```

| 想知道什么 | 选用的 `--case` | 观察什么 |
|---|---|---|
| 哪一位来不及 | `edges`、`mid` | 分别有 8 个边界输入、16 个含中间码和端点的输入。统计十次判决与终值是否同时成立 |
| 固定参考能否矫正增益 | `calibrated`、`ramp`、`cal-ramp` | 24 点修调复测、1 V 与 1.013 V 各 1024 个码中心。目标码始终按 2 Vpp 差分输入量程计算 |
| 码宽和跳变 | `linearity`、`cal-linearity` | 连续上升斜坡，每 LSB 八点，两端各多四码。先看超时、回退和饱和，再看端点拟合与未观测码 |
| 比较两频 | `sine`、`high`，或前加 `cal-` | 分别取 100 点和 101 点，相干频点为 500 kHz 和 9.901 MHz。`cal-` 固定参考 1.013 V |
| 接近论文频谱长度 | `long-low`、`long-high`，或前加 `cal-` | 单次连续 32769 帧，核查启动帧后取 32768 点。频点序号 327 和 6553，约 498.962 kHz 和 9.999084 MHz |

长记录会产生数十 GB 的文本波形，先核对磁盘空间。每个工况用不同的结果目录。分析按块读取并检查重叠帧。超时保留在总数里，频谱需要连续有效的转换。可在 `run`、`replay` 使用同一组 `--noise 种子 下限Hz 上限Hz` 参数，留意日志中的实际频带。

## 在 Virtuoso 里直接改正弦激励

要打开与高频复测相同的测试台，在建库时选 `--bench cal-high`。下面的 `--compact` 使用 419 只 MOS。控制链共用一级反相器，并在粗位增加一只随位状态变化的栅负载，给最高位底板留出建立时间。

```sh
python3 "$sar" build --compact --bench cal-high --site site.json --oa work/tone
python3 "$sar" run --compact --oa work/tone --site site.json --case cal-high --timing --out work/hf
python3 "$sar" replay --compact --oa work/tone --case cal-high --timing --out work/hf
```

![两只反向正弦源、采样时钟、参考和输出观测负载](liu/sine-bench.png)

两只 `vsin` 的偏置均为 0.6 V，瞬态幅度分别为 +475 和 −475 mV，参考为 1.013 V。检查首帧，随后取 101 点中的第 20 个频点。原生台保留 SI 的实际源，切换频率或参考要在新目录用对应的 `--bench` 建库。也可选 `cal-sine`、`cal-long-low` 或 `cal-long-high`。未选 `--bench` 时保留第 725 码的原生台，由运行命令在仿真副本里生成所选激励。

实测 `cal-high` 共有 102 帧，和从直流台派生的同条件整机逐码一致。扩大真实器件参数显示后，正弦源的频率与幅度说明曾重叠。把说明移到上方后再看实际父图，两层 SI 逐字节不变。手改 OA 后需重新导出 SI，旧回执只对应旧图。

## 从原图辨认控制和阵列

| 原文依据 | 本例的原生视图 | 阅读顺序 |
|---|---|---|
| 图 2、10，单调切换 | [分段阵列](liu/mim-bank.png) · [在顶层中的位置](liu/mim-placed.png) | TP、TM、TL 三段经两只桥接电容互连。SAMP 高时先预充内部节点 |
| 图 7，采样 | [采样级](liu/track.png) · [自举](liu/boot.png) | 两侧自举 MIM 各 20 × 20 µm、796 fF。两只直通和两只交叉耦合各 5 fF |
| 图 8，比较器 | [比较器](liu/cmp.png) | PMOS 输入对与共用尾支路在上，再生对和复位管在下。RP、RN 交叉处不相连。VB 外接 60 mV |
| 图 9、10，异步决策 | [控制链](liu/dual-control.png) · [实际父级](liu/dual-placed.png) | 由 PREV 和 STEP 连接找位序。第一行 D9 至 D5，第二行 D4 至 D0 |
| 本例的双轨实现 | [一位控制](liu/dual-tap.png) · [保持器](liu/dual-store.png) · [最低位](liu/dual-lsb.png) | 等待下一位时更新 READY。判决期间保持选通，只有当前位能写入。两侧独立捕获。最低位不再驱动底板 |

![双轨控制原生图，先读上方脉冲、预充与复位，再沿两行实体导线追踪位序](liu/dual-control.png)

论文的修订版使用定制小电容。本例工艺的 MIM 选 8 × 8 µm、127.36 fF。照搬 512 单元会把采样负载放大很多。这里按 4+3+2 位分段，桥接尺寸为 8 × 9.14 和 8 × 10.67 µm。按实际 CDF 和端子连接消去浮动节点，估计每边输入等效约 2.038 pF。叠板面积每边 1822.48 µm²，含两只自举电容共 4444.96 µm²。420 只 MOS 的总栅面积约 269.46 µm²。多指器件的 w 已含指宽和指数量，m 只计一次。布线、间距、匹配和器件包围仍需额外面积。

## 为什么完成转换还会差 23 码

![原始和改进方案在相同第 40 帧的两次判决，重点看最高位底板与第二次比较的先后](liu/handoff.png)

早期 [706 管版](liu/adc.png) 能在 500 kHz 正弦下完成 101 帧，短记录 SNDR 只有 37.65 dB。目标为 790 的第 40 帧读到 767。第二次比较释放时 P 侧 B9 尚有约 535 mV。只看 DONE 会漏掉这个错误。[分段延时](liu/staged.png)减轻部分码差，输入 780 仍读到 767。

[透明锁存](liu/latch.png)提前驱动位选择，[576 管 MIM 版](liu/mim-control.png)在同一帧把 B9 降到约 2 mV，读到 794。剩下的增益偏差可用固定参考复测。SS 27 °C 下这版仍有 8/8 帧超时。双轨版让当前位直接捕获比较脉冲，由真实的存储状态推进，SS 同一组 8/8 完成，1 V 时仅 2 个准确。再看 SS 0 °C 的 `mid`，最晚 DONE 达 19.52 ns，距末段读数很近。

旧结果保留在[早期逐帧表](liu-frames.csv)和[锁存及 MIM 对照](liu-mim-frames.csv)。无选项时兼容 706 管版，`--baseline`、`--staged`、`--latch`、`--mim`、`--mim-tuned` 分别保留初始时序、分段时序、透明锁存、MIM 迁移及合并尺寸版。重建与回放须选择相同版本。

## 与论文实测对照

[论文图 14–16 和表 II](https://sscas.ee.ncku.edu.tw/web/files/journal/2010JSSC_A_10-bit_50-MS-s_SAR_ADC_with_a_Monotonic_Capacitor_Switching_Procedure.pdf)给出 0.13 µm 芯片在 1.2 V、50 MS/s 下的结果。下表其余各行是 SMIC18 晶体管级前仿，TT 27 °C、1.9 Vpp 差分、共模 0.6 V。结果按低频 / 高频排列。

| 条件 | SNDR，dB | SFDR，dB | 功耗，mW |
|---|---:|---:|---:|
| 论文近 500 kHz / 10 MHz | 57.00 / 56.50 | 65.90 / 64.60 | 0.826，剔除输出缓冲 |
| 576 管，1 V 参考，短记录 | 61.47 / 61.19 | 70.37 / 72.50 | 0.830 / 0.839 |
| 420 管，1 V 参考，短记录 | 61.34 / 61.51 | 70.44 / 71.21 | 0.606 / 0.610 |
| 420 管，1.013 V 参考，短记录 | 60.96 / 61.88 | 70.45 / 73.83 | 0.611 / 0.614 |
| 420 管，1.013 V，短记录加瞬态噪声，种子 3761 | 60.51 / 61.35 | 67.90 / 70.37 | 0.611 / 0.614 |
| 419 管，1.013 V 参考，短记录 | 60.90 / 61.88 | 69.27 / 73.83 | 0.581 / 0.584 |

419 管版在标称条件下也读对了 1024 个码中心。相同参考、500 kHz 下用 5 ps 最大步长并积分全部求解点，420 和 419 管的六源净功耗分别为 0.61069 和 0.58077 mW。419 管在 SS 0 °C、FF 85 °C 的 24 点测试分别读对 22、16 点，全部按时完成。慢角下输入 255 读成 256，第二次比较释放后，顶板差分约过 240 ps 才翻转。单纯增加复位负载又会使 511 来不及稳定。

六源净功耗从第二个采样上升沿积分到最后一个，涵盖电源、参考、VB、采样时钟和两个输入源在端口的有符号功率。500 kHz、1 V 参考下，将最大步长从 20 ps 收紧至 5 ps，积分全部求解点，576 管与 420 管分别为 0.82821 和 0.60626 mW。外部理想源没有计入实际驱动器内部损耗。标称仿真使用 gear2only、moderate、reltol 5e-4、20 ps 最大步长和记录。噪声试验设 100 kHz 至 10 GHz，短记录的日志下限分别为 494.579 和 489.735 kHz。

论文 DNL 为 −0.63 至 +0.91 LSB，INL 为 −1.36 至 +1.27 LSB。[1024 个码中心](liu-centers.csv)只能检查这些输入位置的读数，不能给出跳变宽度。上表尚未包含 32768 点整机结果。没有版图寄生、实物测试、完整 PVT 覆盖或良率结论。

## 怎样确认失配来自哪里

用同一批统计器件先跑标称对照，再打开局部失配。以下例子沿用前面的 `sar` 和 `site.json`。模拟器需支持本地模型中的 `mos_mc`、`mim_mc` 和对应的统计器件。

```sh
python3 "$sar" build --dual --statistical --oa work/stat --site site.json
python3 "$sar" run --dual --statistical --oa work/stat --site site.json \
  --case calibrated --timing --out work/control
python3 "$sar" run --dual --statistical --oa work/stat --site site.json \
  --case calibrated --timing --mismatch 4 4687 --out work/draws
python3 "$sar" replay --dual --statistical --oa work/stat \
  --case calibrated --timing --mismatch 4 4687 --out work/draws
```

`--statistical` 选择统计版 MOS 和 MIM 主单元。`--mismatch` 才让模拟器抽样。用 `cal-sine`、`cal-high` 替换工况并选新目录，可检查相同样本的两种正弦。配对前核对 `receipt` 中的 `parameters_sha256` 和 `draws_sha256`，新增器件后同一随机种子可能已对应不同的失配。

在独立统计器件库中，逐个核对尺寸、D/G/S/B、两端电容、失配开关和测试台。固定 1.013 V，按相同 24 个输入对照。标称 24/24 准确，联合 MOS 与 MIM 失配的 4 个样本分别为 1、1、1、15 个准确，96 帧全部完成。诊断时每次只屏蔽一组局部扰动，核对参数名与抽样向量文件的哈希相同。屏蔽比较器 12 只 MOS 的失配后 96/96 准确，单独屏蔽 MIM 后仍只有 17/96 准确。该对照只用于定位，不计入整机性能。

在[统计整机原始码及边沿结果](liu-statistical.csv)中，样本 0 是标称对照。4 个失配样本的低频短记录 SNDR 仍有 60.76–61.29 dB，去掉直流后看不出整段偏移。932 帧的 9320 个判决沿中，7 次在 VALID 过半时未达到一高一低的 80% / 20% 电平。检查 `cal-sine`、样本 4、第 70 帧的末位。VALID 后 100 ps，两路互斥输入中较低的一路也达到 0.972 V，存下 D0=1，和该判决沿方向相反。全帧仍输出 DONE，46 读成 47。表中建立时间留空表示观察窗内没有稳定进入要求的电平。仅用四个样本不能估计良率。

## 用四个输入选择实际底板接线

`--preset K` 在轻载控制的两侧阵列加入低三位预置开关和首拍等待，共 459 只 MOS。K 可取 −7 到 +7。图中 K3B 至 K1B 为低有效，权重 4、2、1。正值接 P 侧，负值接 N 侧。采样时选中的底板先拉低，首拍前恢复，再按比较结果切换。`--preset 0` 保留全部开关作为同一硬件的对照。

![正侧权重 4 的预置引脚接低，其他预置引脚接高](liu/preset-adc.png)

```sh
python3 "$sar" build --preset 0 --statistical --oa work/zero --site site.json
python3 "$sar" run --preset 0 --statistical --oa work/zero --site site.json \
  --case cal-spread --mismatch 16 16577 --out work/train
python3 "$sar" run --preset 0 --statistical --oa work/zero --site site.json \
  --case calibrated --timing --mismatch 16 16577 --out work/untrimmed
```

`cal-spread` 只测 109、618、405、914。每个抽样用四个输出相对目标的平均偏差取反，舍入到整数，半码取最近偶数，限于 ±7。检查 `frames.json` 中的 `estimate` 和 `clipped`。超时或输出饱和时不给估计。下面以本次第 9 个样本的 +5 为例，其他工艺或模型应以自己的估计为准。

```sh
python3 "$sar" build --preset 5 --statistical --oa work/plus5 --site site.json
python3 "$sar" run --preset 5 --statistical --oa work/plus5 --site site.json \
  --case calibrated --timing --repeat-draw work/train 9 --out work/retest9
python3 "$sar" replay --preset 5 --statistical --oa work/plus5 \
  --case calibrated --timing --repeat-draw work/train 9 --out work/retest9
```

`--repeat-draw` 从原始回执取种子，保留编号，核对模型依赖、参数名和实际抽样向量。回放需同时保留原始抽样目录。取 K=0 的样本可直接复用同一组未调结果。

[独立 16 组样本逐帧表](liu-preset.csv)保留所有选码读数和另一组 24 个验证输入，功耗列是各次完整运行的六源均值。384 帧全部完成，准确帧由 134 增至 291，平均绝对误差从 1.365 降至 0.242 LSB，最大误差从 5 降至 1 LSB。功耗从 0.59001 增到 0.59653 mW。第 2 组 K=0，输入 513 时两路判决数据同时超过 0.96 V，D1 出现底板异常，读成 514。该帧保留在两边统计中。此处假设外部选码后固定接线，未模拟片上校准控制器或存储器，不能据此估计良率。

后续优先验证连续斜坡与 32768 点正弦、互斥捕获和上电瞬态。满幅交替输入的 5 ps 诊断中，419 管原版的阵列预充管在首帧出现约 0.94 V 漏极对体端正向压差。扩大预充管并调整阱连接可降低该峰值，也改变了桥接后的实际位权。改版仍在试验，公开原版保留这一限制，未做器件可靠性签核。
