# 宽输入范围的 SKY130 ADC 采样驱动器

在原 `long-plus2-tg2` 单级驱动器上，慢角高输入时 `XIP` 失去饱和余量。这版在差分输入前加相同的共模平移网络，用两级放大恢复增益，输出继续驱动 1.50 pF 采样电容。慢角输入 1.45 V 时 `XIP` 的栅压约为 1.097 V，`VDS−|VDSAT|` 从 −98.8 mV 变为 +67.3 mV。[原版规格与复算](../pipeline-replay/README.md) · [改型器件选择](recipe.json)

![输入平移、输入对和两级输出的 Xschem 原生图](ADRV_OTA.sch.png)

打开 [父级原理图](views/TB_ADRV_SAMPLE.sch) 可查看闭环反馈、传输门和采样电容。`views` 中的子电路与 symbol 可一起用 Xschem 打开。原生导出的实际网表已逐器件核对端序、器件模型和参数。[父级截图](TB_ADRV_SAMPLE.sch.png) · [原生网表](native.spice) · [连接回读](native-readback.json)

## 验收结果

| 测量 | 结果 |
|---|---:|
| 静态偏移、增益与两点拟合后残差 | 9/9 通过。三个 PVT 的 0.45–1.45 V 最大残差为 0.772、1.432、0.394 mV，限值 1.953 mV。 |
| 原双向跟踪、保持及开关两状态环路 | 18/18 通过。动态步幅为 0.85–1.05 V，最慢建立 79.625 ns，最大保持误差 1.674 mV，最低 PM 73.13°。 |
| 201 点输入加密与端点环路 | 慢角 201 点仍为 1.432 mV。两端输入共 12 个跟踪／保持环路，最低 PM 64.22°。 [端点工作点与环路记录](endpoints.json) |

三个配对工作点为 TT 27 °C 1.80 V、SS 85 °C 1.62 V、FF −40 °C 1.80 V。TT 原跟踪工作点的静态电流由 72.0 µA 升至 155.7 µA。新增输入和补偿网络的电阻与 MIM 几何合计约 819 µm²。这里的验收覆盖全幅静态与指定动态步幅。[逐项报告](ACCEPTANCE.md)

## 用原始证据复算

从仓库根目录运行。命令从原始 DC 扫描、瞬态和返回比复算 27 项，退出码 `0` 表示本计划通过。

```sh
python skills/paper-to-virtuoso/scripts/check_prelayout.py check --plan examples/sky130-adc-driver/wide-input/recorded.json --markdown
```

目录中的测试网表是实际求解器输入，发布副本使用相对模型文件名。独立复算只需 Python。要用 ngspice 重算某个工况，先按 [SKY130 模型准备命令](../../sky130-ldo/README.md#重新仿真)准备锁定的 MOS 与被动模型，再在新运行目录放置测试 deck 和模型库。各工况的 `dc`、`track`、`hold` 目录及原始输出可从 [复算记录](recorded.json) 查到。
