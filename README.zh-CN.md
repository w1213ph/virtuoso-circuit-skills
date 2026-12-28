# Virtuoso Circuit Skills

[English](README.md) · **简体中文** · [第一次使用](docs/BEGINNER.md) · [下载 v1.0](https://github.com/w1213ph/virtuoso-circuit-skills/releases/tag/v1.0) · [![自动化测试](https://github.com/w1213ph/virtuoso-circuit-skills/actions/workflows/check.yml/badge.svg?branch=main)](https://github.com/w1213ph/virtuoso-circuit-skills/actions/workflows/check.yml)

**和 AI 一起在 Cadence Virtuoso 里设计模拟与混合信号 IC。**

从一句需求、一篇论文或已有电路出发，和 Agent 一起选拓扑、用实际 PDK 定尺寸，搭建**可编辑的原理图、功能符号和测试台**。在 Spectre 里跨工况比较候选方案，把超限的指标追到具体器件，再决定下一版改哪里。

**已经在用 [Virtuoso Bridge](https://github.com/Arcadia-1/virtuoso-bridge-lite)？** 可以沿用现有连接。Bridge 让 Agent 操作 Cadence，这套 Skills 帮它做工程判断，包括选哪种电路、怎样测、失效后该改尺寸还是换结构。也可使用本机终端或 SSH。

[▶ 72 秒演示](https://github.com/w1213ph/virtuoso-circuit-skills/raw/refs/heads/main/docs/showcase/walkthrough.mp4) · [13 个工程案例](skills/paper-to-virtuoso/references/case-index.md) · [6 项离线体验](docs/BEGINNER.md#先下载看图和复算) · [前仿证据](docs/VALIDATION.md)

| [![两级全差分 OTA](docs/showcase/ota.png)](examples/smic18-ota-sizing/OTA.md) | [![直驱 LDO](docs/showcase/ldo.png)](examples/smic18-mos-stages/README.md#直驱-ldo) |
|:---:|:---:|
| [两级全差分 OTA](examples/smic18-ota-sizing/OTA.md) · [原理图](examples/smic18-ota-sizing/ota.png) · [测试台](examples/smic18-ota-sizing/bench.png) | [直驱 LDO](examples/smic18-mos-stages/README.md#直驱-ldo) · [原理图](examples/smic18-mos-stages/ldo-core.png) · [测试台](examples/smic18-mos-stages/ldo-bench.png) |
| [![双平衡混频器](docs/showcase/mixer.png)](examples/smic18-mos-stages/README.md#双平衡混频器) | [![10 位 SAR ADC](docs/showcase/adc.png)](examples/monotonic-sar-adc/PROJECT.md) |
| [双平衡混频器](examples/smic18-mos-stages/README.md#双平衡混频器) · [原理图](examples/smic18-mos-stages/gilbert-n-core.png) · [测试台](examples/smic18-mos-stages/gilbert-n-bench.png) | [10 位 SAR ADC](examples/monotonic-sar-adc/PROJECT.md) · [原理图](examples/monotonic-sar-adc/liu/dual-adc.png) · [测试台](examples/monotonic-sar-adc/liu/sine-bench.png) |

## 从一句设计需求到器件尺寸的取舍

> 用 180 nm CMOS 设计一款 1.8 V 全差分 OTA，每端对地接 2 pF，直流增益超过 80 dB。跨工艺角检查差模和共模环路稳定性，在达标方案里尽量降低最坏工况的静态功耗。

[两级全差分 OTA 工程](examples/smic18-ota-sizing/OTA.md)根据 **8688 个 MOS 工作点**确定八组候选尺寸。四组在三个工况下全部达标，最省电的方案最低带载增益为 **81.97 dB**。

把输入等效噪声限制在 **40 µV RMS** 以内，就只剩两组达标。将沟道长度从 1.0 µm 增至 1.5 µm，再按偏置电流重选管宽，噪声达标的代价是最高静态功耗增加 1.72 µW，MOS 总栅面积翻了一倍多。若收紧到 30 µV，八组都不合格。

| 三组工况下的设计取舍 | 优先省电 | 优先降低噪声 |
|---|---:|---:|
| 最大输入等效噪声，10 Hz 至 100 kHz | 54.95 µV RMS | **39.85 µV RMS** |
| 最高静态功耗 | **22.30 µW** | 24.02 µW |
| MOS 总栅面积 | **49.05 µm²** | 108.75 µm² |

[看输入差分对](examples/smic18-ota-sizing/input-pair.png) · [看共模检测](examples/smic18-ota-sizing/cmfb-detector.png) · [看功能符号](examples/smic18-ota-sizing/ota-symbol.png)

**怎样区分传播延迟和真正的迟滞？** [查看 SKY130 和 GF180 上的八种施密特触发器设计](examples/cross-pdk-schmitt/README.md#中文复盘)。四种方法都通过了相同的检查，设计在栅面积和保持电流之间做出了不同取舍。

## 原理图要让接手的人一眼看懂

主信号从左到右，配对器件对齐，反馈路径沿导线就能找到。每个模块有能表达功能的符号，放到上层后还要看接线是否自然。下面这条 [10 µA 自启动偏置支路](examples/smic18-mos-stages/BIAS.md)，从电流源符号展开到晶体管，再接回测试台，断电后重新上电，检查它能否再次启动。

![用保存的 Virtuoso 原生视图展示电流源符号、晶体管原理图和断电重启测试台](docs/showcase/generation.gif)

## 真正接到电路里，会遇到哪些问题？

| 电路 | 仿真里看到了什么 |
|---|---|
| [电流镜跨工艺迁移](examples/cross-pdk-current-mirror/README.md) | 同为 250 fF 负载，把 SKY130 尺寸直接搬到 GF180，慢角建立需要 41.31 ns。按 GF180 器件数据重选尺寸后降到 37.91 ns，满足 40 ns 要求。 |
| [低压差稳压器](examples/smic18-mos-stages/README.md#直驱-ldo) | 满载相位裕量达到 72°。换到上电测试，参考电压还没开始升，输出就已经有了电压。 |
| [双平衡混频器](examples/smic18-mos-stages/README.md#双平衡混频器) | 对调本振两端，1 MHz 输出幅度几乎没变，极性却反了。只看幅度就会漏掉这个问题。 |
| [10 位、50 MS/s SAR ADC](examples/monotonic-sar-adc/PROJECT.md) | 420 管版本在标称 TT 下读对了全部 1024 个码中心。另一次带噪声的仿真中，[一帧偏了 4 个码](examples/monotonic-sar-adc/liu/d3.svg)，沿波形追到两侧电容底板同时放电。 |

## 工程交付到哪一步？

项目的长期目标是贯通从规格到流片的设计流程。当前覆盖**原理图设计与前仿验证**，各案例分别给出工作点、PVT、失配或噪声分析，以及可复测的工况和数据。实际流片前仍需完成版图、物理验证、寄生提取、后仿真和最终签核。

[从自己的需求开始](docs/BEGINNER.md) · [准备 Virtuoso 环境](docs/SETUP.md) · [通用性评测](docs/BENCHMARK.md) · [来源说明](NOTICE) · [GPL-3.0](LICENSE)
