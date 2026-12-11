# 前仿验收报告

本计划的验收项均通过。

| 测试 | 指标 | 实测 | 已确认的限值 | 判定 |
|---|---|---:|---|---|
| point-001-track-up | ADC 跟踪建立 | 24.375 ns | <= 85 ns | 通过 |
| point-001-hold-up | ADC 保持误差余量 | 1.38154 mV | >= 0 mV | 通过 |
| point-001-track-down | ADC 跟踪建立 | 36.125 ns | <= 85 ns | 通过 |
| point-001-hold-down | ADC 保持误差余量 | 0.471167 mV | >= 0 mV | 通过 |
| point-001-dc-midpoint_offset | ADC 静态中点偏移 | -1.49088 mV | <= 5 mV，>= -5 mV | 通过 |
| point-001-dc-gain_error | ADC 静态增益误差 | -0.0689601 % | <= 1 %，>= -1 % | 通过 |
| point-001-dc-endpoint_residual | ADC 静态端点拟合残差 | 0.772087 mV | <= 1.95312 mV | 通过 |
| point-002-track-up | ADC 跟踪建立 | 49.375 ns | <= 85 ns | 通过 |
| point-002-hold-up | ADC 保持误差余量 | 1.76252 mV | >= 0 mV | 通过 |
| point-002-track-down | ADC 跟踪建立 | 79.625 ns | <= 85 ns | 通过 |
| point-002-hold-down | ADC 保持误差余量 | 0.742943 mV | >= 0 mV | 通过 |
| point-002-dc-midpoint_offset | ADC 静态中点偏移 | -1.88718 mV | <= 5 mV，>= -5 mV | 通过 |
| point-002-dc-gain_error | ADC 静态增益误差 | -0.208544 % | <= 1 %，>= -1 % | 通过 |
| point-002-dc-endpoint_residual | ADC 静态端点拟合残差 | 1.43167 mV | <= 1.95312 mV | 通过 |
| point-003-track-up | ADC 跟踪建立 | 27.125 ns | <= 85 ns | 通过 |
| point-003-hold-up | ADC 保持误差余量 | 1.13374 mV | >= 0 mV | 通过 |
| point-003-track-down | ADC 跟踪建立 | 55.625 ns | <= 85 ns | 通过 |
| point-003-hold-down | ADC 保持误差余量 | 0.279206 mV | >= 0 mV | 通过 |
| point-003-dc-midpoint_offset | ADC 静态中点偏移 | -1.00336 mV | <= 5 mV，>= -5 mV | 通过 |
| point-003-dc-gain_error | ADC 静态增益误差 | -0.07079 % | <= 1 %，>= -1 % | 通过 |
| point-003-dc-endpoint_residual | ADC 静态端点拟合残差 | 0.394043 mV | <= 1.95312 mV | 通过 |
| point-001-loop_0001 | ADC 环路相位裕量 | 94.5269 deg | >= 60 deg | 通过 |
| point-001-loop_0002 | ADC 环路相位裕量 | 93.1626 deg | >= 60 deg | 通过 |
| point-002-loop_0001 | ADC 环路相位裕量 | 87.2962 deg | >= 60 deg | 通过 |
| point-002-loop_0002 | ADC 环路相位裕量 | 73.1313 deg | >= 60 deg | 通过 |
| point-003-loop_0001 | ADC 环路相位裕量 | 100.71 deg | >= 60 deg | 通过 |
| point-003-loop_0002 | ADC 环路相位裕量 | 83.4272 deg | >= 60 deg | 通过 |

- `point-001-dc-endpoint_residual` 的最大端点拟合残差位于输入 0.92 V。校准前最大绝对误差 1.83568 mV。
- `point-002-dc-endpoint_residual` 的最大端点拟合残差位于输入 1.14 V。校准前最大绝对误差 2.92991 mV。
- `point-003-dc-endpoint_residual` 的最大端点拟合残差位于输入 0.93 V。校准前最大绝对误差 1.35731 mV。
- `point-001-loop_0001` 在 8.85472e+07 Hz 下降交越 0 dB。
- `point-001-loop_0002` 在 4.15337e+07 Hz 下降交越 0 dB。
- `point-002-loop_0001` 在 2.16426e+07 Hz 下降交越 0 dB。
- `point-002-loop_0002` 在 1.61482e+07 Hz 下降交越 0 dB。
- `point-003-loop_0001` 在 4.40346e+07 Hz 下降交越 0 dB。
- `point-003-loop_0002` 在 2.81505e+07 Hz 下降交越 0 dB。
