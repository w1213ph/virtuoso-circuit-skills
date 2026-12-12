# 顶板采样与单调电容切换 SAR ADC

**复现整篇论文时，先看 [C.-C. Liu 10 位异步 SAR 整机](PROJECT.md)。** 这里有从论文图号到 Virtuoso 子电路、整机测试台和 Spectre 结果的对应关系。下面保留原来的 8 位同步教学路线，方便逐位对照。

从 C.-C. Liu 等人的单调切换方法出发，在 ngspice 搭建差分 CDAC、采样开关和由顶板电压触发的逐位判决。示例取 8 位和 1 V 差分量化跨度，适合逐步打开测试台读波形。论文中的芯片用 0.13 µm CMOS 实现 10 位、50 MS/s。[JSSC 2010 原文](https://sscas.ee.ncku.edu.tw/web/files/journal/2010JSSC_A_10-bit_50-MS-s_SAR_ADC_with_a_Monotonic_Capacitor_Switching_Procedure.pdf) · [DOI 条目](https://doi.org/10.1109/JSSC.2010.2042254)

先在本页复算 256 个理想码中心，再按需进入 [SKY130 采样与比较器单测](FRONTEND.md) 或 [差分 CDAC 接入后的连续转换前仿](INTEGRATION.md)。联调页提供真实逐位判决、参考恢复与电容尺寸对照。

## 从顶板波形理解每一位

1. 采样阶段将两侧 CDAC 底板接到参考电压，输入通过差分开关充到两侧顶板。
2. 采样断开后先用两侧顶板直接比较，得到最高位。每次比较后，将较高一侧当前权重电容的底板从参考切到地，另一侧保持。最后一位判决后输出 `VALID`。
3. 从 `conversion.dat` 同时核对有效码、逐位比较符号和顶板阶跃。共模随电容依次放电下降。比较器的输入共模范围应由原论文相应动态比较器和后续晶体管级验证支撑。

## 运行和复算

在仓库根目录运行。规格中的 `reference_V` 在此例为 0.5 V，对应差分输入区间 −0.5 至 +0.5 V。测试自动依次施加 256 个理想码中心。[规格](requirements.example.json)

```sh
python examples/monotonic-sar-adc/sar.py run --out work/sar-monotonic
python examples/monotonic-sar-adc/sar.py verify --out work/sar-monotonic
```

`run` 使用 ngspice，`verify` 从保存的瞬态重新计算逐码和逐位结果。两条命令都用[共用验收工具](../../docs/TOOLS.md#先选工具)检查结果。`ACCEPTANCE.md` 汇总码字、逐位判决和顶板阶跃，`conversion/codes.csv` 按输入码中心给出输出码和最终共模，`conversion/input.spice` 可查看每片电容和开关。

实际 ngspice 运行复算了 **256 个码中心与 2,048 次逐位判决**，码字和比较符号全部一致。下图取实测码 165 的一帧。八条虚线对应比较时刻，绿色区域对应有效码字。[完整逐码表](evidence/codes.csv)

![码 165 的实测顶板电压、下降共模和有效窗口](evidence/conversion-165.png)

本页的整机练习使用理想单位电容、行为比较器和同步时钟，验收覆盖电荷重分配、判决极性和逐位时序。
