# Virtuoso Circuit Skills

[English](README.md) · **简体中文** · [第一次使用](docs/BEGINNER.md) · [13 个工程案例](skills/paper-to-virtuoso/references/case-index.md) · [![自动化测试](https://github.com/w1213ph/virtuoso-circuit-skills/actions/workflows/check.yml/badge.svg?branch=main)](https://github.com/w1213ph/virtuoso-circuit-skills/actions/workflows/check.yml)

**面向 Cadence Virtuoso 的模拟与混合信号 IC 智能设计系统。**

从一句设计需求、一篇论文或已有电路出发，和 AI Agent 一起选拓扑、用实际 PDK 定尺寸，在 Spectre 里跨工况验证、定位失效。你可以直接在 Virtuoso 里打开**可编辑的晶体管级原理图、功能符号和测试台**，改一组偏置、换一个负载，再跑一次仿真。

[![四组 Virtuoso 原生电路和前仿结果，分别是两级运放、稳压器、双平衡混频器和 SAR ADC](docs/showcase/circuits.png)](examples/README.md)

[▶ 观看 72 秒演示（MP4）](https://github.com/w1213ph/virtuoso-circuit-skills/raw/refs/heads/main/docs/showcase/walkthrough.mp4) · [没有 Cadence 也能体验](docs/BEGINNER.md#先下载看图和复算) · [查看仿真结果](docs/VALIDATION.md)

## 从一句设计需求到器件尺寸的取舍

> 用 180 nm CMOS 设计一款 1.8 V 全差分 OTA，每端对地接 2 pF，直流增益超过 80 dB。跨工艺角检查差模和共模环路稳定性，在达标方案里尽量降低最坏工况的静态功耗。

在[两级全差分 OTA 工程](examples/smic18-ota-sizing/OTA.md)里，Agent 根据 **8688 个 MOS 工作点**选择器件尺寸，搭建八组候选电路。四组在三个工况下全部达标，最省电的方案最低带载增益为 **81.97 dB**。

如果再把输入等效噪声限制在 40 µV RMS 以内，最省电的方案就超标了。将沟道长度从 1.0 µm 增至 1.5 µm，再按偏置电流重选管宽，噪声达标了。代价是最高静态功耗增加 1.72 µW，MOS 总栅面积翻了一倍多。

| 三组工况下的设计取舍 | 优先省电 | 优先降低噪声 |
|---|---:|---:|
| 最大输入等效噪声，10 Hz 至 100 kHz | 54.95 µV RMS | **39.85 µV RMS** |
| 最高静态功耗 | **22.30 µW** | 24.02 µW |
| MOS 总栅面积 | **49.05 µm²** | 108.75 µm² |

[看输入差分对](examples/smic18-ota-sizing/input-pair.png) · [顺着主信号和反馈读整张图](examples/smic18-ota-sizing/ota.png) · [看带载测试台](examples/smic18-ota-sizing/bench.png)

## 原理图要让接手的人一眼看懂

主信号从左到右，配对器件对齐，反馈路径沿导线就能找到。每个模块有能表达功能的符号，放到上层后还要看接线是否自然。下面这条 [10 µA 自启动偏置支路](examples/smic18-mos-stages/BIAS.md)，从电流源符号展开到晶体管，再接回测试台，断电后重新上电，检查它能否再次启动。

![用保存的 Virtuoso 原生视图展示电流源符号、晶体管原理图和断电重启测试台](docs/showcase/generation.gif)

## 真正接到电路里，会遇到哪些问题？

| 电路 | 仿真里看到了什么 |
|---|---|
| [低压差稳压器](examples/smic18-mos-stages/README.md#直驱-ldo) | 满载相位裕量达到 72°。换到上电测试，参考电压还没开始升，输出就已经有了电压。 |
| [双平衡混频器](examples/smic18-mos-stages/README.md#双平衡混频器) | 对调本振两端，1 MHz 输出幅度几乎没变，极性却反了。只看幅度就会漏掉这个问题。 |
| [10 位、50 MS/s SAR ADC](examples/monotonic-sar-adc/PROJECT.md) | 420 管版本在标称 TT 下读对了全部 1024 个码中心。另一次带噪声的仿真中，[一帧偏了 4 个码](examples/monotonic-sar-adc/liu/d3.svg)，沿波形追到两侧电容底板同时放电。 |

## 工程交付到哪一步？

项目的长期目标是贯通从规格到流片的设计流程。当前覆盖**原理图设计与前仿验证**，各案例分别给出工作点、PVT、失配或噪声分析，以及可复测的工况和数据。实际流片前仍需完成版图、物理验证、寄生提取、后仿真和最终签核。

[从自己的需求开始](docs/BEGINNER.md) · [准备 Virtuoso 环境](docs/SETUP.md) · [可选的连接工具](https://github.com/Arcadia-1/virtuoso-bridge-lite) · [来源说明](NOTICE) · [GPL-3.0](LICENSE)
