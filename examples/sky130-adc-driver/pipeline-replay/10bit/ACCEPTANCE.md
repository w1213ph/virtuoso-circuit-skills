# 前仿验收报告

本计划还有需要复核的测量。

| 测试 | 指标 | 实测 | 已确认的限值 | 判定 |
|---|---|---:|---|---|
| point-001-track-up | ADC 跟踪建立 | > 85 ns | <= 85 ns | 超限 |
| point-001-hold-up | ADC 保持误差余量 | 0.133922 mV | >= 0 mV | 通过 |
| point-001-track-down | ADC 跟踪建立 | > 85 ns | <= 85 ns | 超限 |
| point-001-hold-down | ADC 保持误差余量 | -0.442904 mV | >= 0 mV | 超限 |
| point-001-loop_0001 | ADC 环路相位裕量 | 74.4964 deg | >= 60 deg | 通过 |
| point-001-loop_0002 | ADC 环路相位裕量 | 98.3442 deg | >= 60 deg | 通过 |

- `point-001-loop_0001` 在 4.5814e+07 Hz 下降交越 0 dB。
- `point-001-loop_0002` 在 2.06841e+07 Hz 下降交越 0 dB。
