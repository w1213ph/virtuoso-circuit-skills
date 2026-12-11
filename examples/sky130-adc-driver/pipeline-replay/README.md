# ADC 驱动器的 8 位与 10 位前仿复算

两组数据使用同一版 SKY130 单端驱动器 `long-plus2-tg2`，采样电容 1.50 pF，跟踪 85 ns，保持 25 ns。输入在 0.85 V 与 1.05 V 间双向跳变，量化跨度为 1 V。8 位测试三组配对 PVT，10 位在 SS、85 °C、1.62 V 复测。两组的原生 DUT 及慢角两套仿真网表一致。[冻结尺寸](../frozen-sizing.example.json) · [生成与运行命令](../README.md#从规格运行并验收冻结尺寸)

在仓库根目录运行。复算读取归档数据，只需 Python 3。

```sh
python skills/paper-to-virtuoso/scripts/check_prelayout.py check --plan examples/sky130-adc-driver/pipeline-replay/8bit/recorded.json --markdown
python skills/paper-to-virtuoso/scripts/check_prelayout.py check --plan examples/sky130-adc-driver/pipeline-replay/10bit/recorded.json --markdown
```

| 规格 | 半 LSB | 复算结果 | 退出码 |
|---|---:|---|:---:|
| 8 位，TT／SS／FF | 1.953125 mV | 18/18 通过。最小 PM 73.67°，最慢跟踪 69.375 ns，最大保持误差 1.265 mV。 [逐项报告](8bit/ACCEPTANCE.md) | `0` |
| 10 位，SS | 0.48828125 mV | 3/6 通过。双向跟踪到 85 ns 仍未建立，下跳保持误差 0.9312 mV。两种环路及上跳保持通过。 [逐项报告](10bit/ACCEPTANCE.md) | `1` |

各目录保存规格、回读的原生网表、实际求解器输入与输出、操作点、复数返回比及采样波形。发布时把网表中的模型路径改为相对文件名，并统一日志换行。两份归档的波形和判定均沿用实跑。离线复算逐项核对证据哈希和原始测量。重新仿真通过上面的案例命令准备锁定模型。通过范围对应这些工作点和输入跳变。[LDO 和 ADC 的实际前仿结果](../../../docs/VALIDATION.md#从规格到真实前仿与自动验收)

若要验证完整的 1 V 输入跨度，可从相同尺寸与三个工作点加跑直流扫描。 [静态误差和实际超限曲线](full-scale-static/README.md)
