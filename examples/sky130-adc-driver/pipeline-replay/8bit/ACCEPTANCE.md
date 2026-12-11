# 前仿验收报告

本计划的验收项均通过。

| 测试 | 指标 | 实测 | 已确认的限值 | 判定 |
|---|---|---:|---|---|
| point-001-track-up | ADC 跟踪建立 | 26.125 ns | <= 85 ns | 通过 |
| point-001-hold-up | ADC 保持误差余量 | 1.8405 mV | >= 0 mV | 通过 |
| point-001-track-down | ADC 跟踪建立 | 24.125 ns | <= 85 ns | 通过 |
| point-001-hold-down | ADC 保持误差余量 | 1.39346 mV | >= 0 mV | 通过 |
| point-002-track-up | ADC 跟踪建立 | 50.625 ns | <= 85 ns | 通过 |
| point-002-hold-up | ADC 保持误差余量 | 1.59877 mV | >= 0 mV | 通过 |
| point-002-track-down | ADC 跟踪建立 | 69.375 ns | <= 85 ns | 通过 |
| point-002-hold-down | ADC 保持误差余量 | 1.02194 mV | >= 0 mV | 通过 |
| point-003-track-up | ADC 跟踪建立 | 36.375 ns | <= 85 ns | 通过 |
| point-003-hold-up | ADC 保持误差余量 | 0.68841 mV | >= 0 mV | 通过 |
| point-003-track-down | ADC 跟踪建立 | 23.875 ns | <= 85 ns | 通过 |
| point-003-hold-down | ADC 保持误差余量 | 1.48749 mV | >= 0 mV | 通过 |
| point-001-loop_0001 | ADC 环路相位裕量 | 74.4814 deg | >= 60 deg | 通过 |
| point-001-loop_0002 | ADC 环路相位裕量 | 101.177 deg | >= 60 deg | 通过 |
| point-002-loop_0001 | ADC 环路相位裕量 | 74.4964 deg | >= 60 deg | 通过 |
| point-002-loop_0002 | ADC 环路相位裕量 | 98.3442 deg | >= 60 deg | 通过 |
| point-003-loop_0001 | ADC 环路相位裕量 | 73.6737 deg | >= 60 deg | 通过 |
| point-003-loop_0002 | ADC 环路相位裕量 | 95.0881 deg | >= 60 deg | 通过 |

- `point-001-loop_0001` 在 9.38781e+07 Hz 下降交越 0 dB。
- `point-001-loop_0002` 在 4.50139e+07 Hz 下降交越 0 dB。
- `point-002-loop_0001` 在 4.5814e+07 Hz 下降交越 0 dB。
- `point-002-loop_0002` 在 2.06841e+07 Hz 下降交越 0 dB。
- `point-003-loop_0001` 在 7.09633e+07 Hz 下降交越 0 dB。
- `point-003-loop_0002` 在 3.11223e+07 Hz 下降交越 0 dB。
