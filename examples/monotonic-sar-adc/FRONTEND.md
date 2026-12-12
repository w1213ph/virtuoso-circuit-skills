# SAR 的自举开关与低共模动态比较器

以论文图 7 和图 8 为参考，使用锁定的 SKY130 模型与 ngspice 分别运行采样和判决测试台。目标是配套 [8 位单调切换案例](README.md) 的 1 V 差分范围和 20 ns 跟踪。正常位周期为 8 ns。[论文原文与电路图](https://sscas.ee.ncku.edu.tw/web/files/journal/2010JSSC_A_10-bit_50-MS-s_SAR_ADC_with_a_Monotonic_Capacitor_Switching_Procedure.pdf#page=5)

## 自举采样开关

两个支路各带 1.28 pF MIM 等效 CDAC 顶板负载。两路电压在 0–0.50 V 之间反向切换，信号源各串 50 Ω。自举电容先预充，跟踪时底板随输入，顶板给厚栅 NMOS 主开关提供升高后的栅压。在 SKY130 中选用受控阱和互补底板开关，并比较论文中的升压底板与串联栅放电形式。

从第一次冷启动采样开始，分别观察关断前、关断后及每周期末端的差分采样误差。1 V、8 位的半 LSB 为 1.953125 mV。仿真还包含关断后全差分输入反向跳变，用于看清关断馈通与交叉电容的影响。在每个工况同时核对自举预充、栅源驱动、关断残余栅压、六种有符号 MOS 端压及 MIM 两板电压。 [SKY130 器件模型区间](https://skywater-pdk.readthedocs.io/en/main/rules/device-details.html)

TT、SS、FF 三组配对工况中，选用 0.8 ns 时钟边沿的受控阱版本，关断后最坏差分误差 **1.140 mV**，约 67 ns 保持结束时 **1.123 mV**。峰值正向结压 **0.19245 V**，在 TT 冷启动时由 `XWREF` 决定，低于本例 0.20 V 的工程预算。厚栅 PMOS 模型公布的有符号 `VBS` 范围从 0 V 开始，冷启动的 `VBS = −0.19245 V` 在诊断文件单独保留。论文式升压底板候选在同样负载下实测约 **0.247 V**，交叉电容 4 fF 的对照也造成保持误差超限。当前入选版的交叉电容设为 0 fF。

## 低共模动态比较器

PMOS 输入对上方串接偏置电流源 `MB` 与时钟开关 `M7`。`CLKC` 为高时复位内部节点，两个输出为高，`VALID` 为低。`CLKC` 降低后，交叉耦合 NMOS 使两个内部节点再生，反相器输出及 NAND 给出判决和 `VALID`。测试台设置相对电源的 `MB` 偏置，并给三个输出各加 5 fF 负载。

从 250 mV 共模按位下降，补测 0.977 mV 共模。一侧可以达到 0 V。九个共模点均测 ±半 LSB，两种输入极性均复核输出互补、有效时刻及下一位前的复位。判决时限取 8 ns 位周期内的 6 ns。偏置由测试台提供。实际 CDAC 接入后的比较窗和逐位结果可见[连续转换前仿](INTEGRATION.md)。

入选偏置为 `VDD − 1.20 V`。三个配对工况共 **54/54 次判决通过**，最慢 **3.906 ns**，出现在 FF、250 mV 共模。复位和有效输出均按实测电平验收。两部分结果使用 12.5 ps 的最大步长复算。

![实际自举采样与接近地电位的比较器输出](evidence/transistor-front.png)

## 运行和复算

在仓库根目录运行，默认使用 [SAR 规格](requirements.example.json)。首次运行准备并校验开源器件模型。已有相同模型时，可用 `--core-models` 和 `--switch-models` 指向已校验目录。

```sh
python examples/monotonic-sar-adc/front_end.py run --out work/sar-front
python examples/monotonic-sar-adc/front_end.py verify --out work/sar-front
```

每个候选包含 `tt`、`ss`、`ff` 的实际 `input.spice`、`wave.dat` 和逐工况诊断。`verify` 从波形重算采样误差、端压和判决，再用共用检查器复查 `recorded.json`。三角均有合格的自举候选和比较器才返回 `0`。初筛保留的超限候选也可回读。
