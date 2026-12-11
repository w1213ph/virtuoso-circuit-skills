# 前仿验收报告

本计划还有需要复核的测量。

| 测试 | 指标 | 实测 | 已确认的限值 | 判定 |
|---|---|---:|---|---|
| point-001-dc-midpoint_offset | ADC 静态中点偏移 | -2.36256 mV | <= 5 mV，>= -5 mV | 通过 |
| point-001-dc-gain_error | ADC 静态增益误差 | -1.73859 % | <= 1 %，>= -1 % | 超限 |
| point-001-dc-endpoint_residual | ADC 静态端点拟合残差 | 5.09536 mV | <= 1.95312 mV | 超限 |
| point-002-dc-midpoint_offset | ADC 静态中点偏移 | -27.5986 mV | <= 5 mV，>= -5 mV | 超限 |
| point-002-dc-gain_error | ADC 静态增益误差 | -6.65914 % | <= 1 %，>= -1 % | 超限 |
| point-002-dc-endpoint_residual | ADC 静态端点拟合残差 | 43.6458 mV | <= 1.95312 mV | 超限 |
| point-003-dc-midpoint_offset | ADC 静态中点偏移 | -5.13775 mV | <= 5 mV，>= -5 mV | 超限 |
| point-003-dc-gain_error | ADC 静态增益误差 | -2.07249 % | <= 1 %，>= -1 % | 超限 |
| point-003-dc-endpoint_residual | ADC 静态端点拟合残差 | 8.47354 mV | <= 1.95312 mV | 超限 |

- `point-001-dc-endpoint_residual` 的最大端点拟合残差位于输入 1.3 V。校准前最大绝对误差 11.0555 mV。
- `point-002-dc-endpoint_residual` 的最大端点拟合残差位于输入 1.29 V。校准前最大绝对误差 60.8942 mV。
- `point-003-dc-endpoint_residual` 的最大端点拟合残差位于输入 1.32 V。校准前最大绝对误差 15.5002 mV。
