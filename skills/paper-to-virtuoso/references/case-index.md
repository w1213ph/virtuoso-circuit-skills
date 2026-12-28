# 按电路和现象找案例

知道电路类型时，从下面的工程表打开对应首页。已知失败现象或画图问题时，直接选相应章节。图纸和测值使用各例的工艺、负载和工况。

[按电路找工程](#按电路找工程) · [按失效现象找证据](#电路与失效现象) · [看原生图面与层次](#原生图面与层次)

## 按电路找工程

| 电路 | 工艺与工程形式 | 案例首页 |
|---|---|---|
| 跨工艺 ADC 偏置 | SKY130 / GF180，Xschem 与 ngspice | [跨工艺偏置](../../../examples/cross-pdk-current-mirror/README.md) |
| 施密特触发器 | SKY130 / GF180，反相器与关闭反馈对照 | [迟滞、延迟及双向保持](../../../examples/cross-pdk-schmitt/README.md) |
| ADC 偏置电流镜 | SKY130，Xschem 与 ngspice | [SKY130 电流镜](../../../examples/sky130-current-mirror/README.md) |
| ADC 偏置电流镜 | SMIC18，Virtuoso 与 Maestro | [SMIC18 偏置电流镜](../../../examples/smic18-bias-mirror/README.md) |
| 自启动、温度跟踪与多路偏置 | SMIC18，Virtuoso 与 Spectre | [从 10 µA 需求到故障对照](../../../examples/smic18-mos-stages/BIAS.md) |
| 电流镜、差分级、镜像负载与折叠共源共栅 OTA、两级放大器、两档 PGA、静态控制门 | SMIC18，按连接绘图，可选分压反馈夹具 | [可换输入的 MOS 级](../../../examples/smic18-mos-stages/README.md) |
| Gilbert 混频器、差分本振、IF 极性 | SMIC18，四端连接推导换向支路，真实正弦台和变频复测 | [双平衡混频器](../../../examples/smic18-mos-stages/README.md#双平衡混频器) |
| 两级全差分 OTA | SMIC18，Virtuoso 与 Maestro | [全差分 OTA](../../../examples/smic18-ota-sizing/README.md) |
| 六管 OTA 图面示例 | 55 nm，原生 Virtuoso 图面 | [六管 OTA](../../../examples/engineering-ota/README.md) |
| ADC 采样驱动器 | SKY130，Xschem 与 ngspice | [采样驱动器](../../../examples/sky130-adc-driver/README.md) · [规格与通过／超限复算](../../../examples/sky130-adc-driver/pipeline-replay/README.md) · [宽输入改型](../../../examples/sky130-adc-driver/wide-input/README.md) |
| C.-C. Liu 论文整机 | 10 位异步 SAR，迁移定制小电容、从真实接点排位、分辨锁存与底板建立、用全源功耗比较尺寸 | [从论文到 MIM 整机](../../../examples/monotonic-sar-adc/PROJECT.md) |
| 单调切换 SAR ADC | 差分开关电容、SKY130 采样、比较和参考恢复 | [从顶板采样到逐码验收](../../../examples/monotonic-sar-adc/README.md) · [晶体管级开关与比较器](../../../examples/monotonic-sar-adc/FRONTEND.md) · [CDAC 联调与尺寸对照](../../../examples/monotonic-sar-adc/INTEGRATION.md) |
| 自举采样开关 | SKY130，Xschem 与 ngspice | [自举开关](../../../examples/sky130-bootstrap-switch/README.md) |
| 可编程增益级 | SKY130，Xschem 与 ngspice | [四档可编程增益](../../../examples/sky130-programmable-gain/README.md) |
| 低压差稳压器 | SMIC18，Virtuoso 与 Spectre | [直驱 PMOS、反馈、负载阶跃和上电](../../../examples/smic18-mos-stages/README.md#直驱-ldo) |
| 低压差稳压器 | SKY130，Xschem 与 ngspice | [两种 LDO 拓扑](../../../examples/sky130-ldo/README.md) |
| 动态比较器 | SMIC18，Virtuoso 与 Maestro | [动态比较器](../../../examples/dynamic-comparator/README.md) |
| CTDSM18 系统级图面 | Virtuoso 历史图面与分层参考 | [CTDSM18](../../../examples/ctdsm18/README.md) |

新工程用 [`new_task.py`](../../../docs/TOOLS.md#建立一份任务记录) 生成项目自己的 `TASK.md`。整理成公开案例时，在本表登记 `examples/<案例>/README.md`。具体规格、复跑和证据放在案例目录。需要新增失效诊断时，在下面链接到相关章节。[目录职责与登记方法](../../../docs/PROJECT_STRUCTURE.md#新项目怎样接入)

## 原生图面与层次

| 要检查的内容 | 入口 |
|---|---|
| 查混频器、放大器、OTA、电流镜或传输门的经典画法 | [经典 symbol 基本库](classic-symbols.md) |
| 在多个底部端口上独立向下引线 | [SMIC18 全差分 OTA 实际带载父级](../../../examples/smic18-ota-sizing/bench.png) · [CMFB 的三个底部端口](../../../examples/smic18-ota-sizing/cmfb-symbol.png) |
| 看一个功能 symbol、核心和实际实例的关系 | [SMIC18 偏置镜](../../../examples/smic18-bias-mirror/README.md) · [原生六管 OTA](../../../examples/engineering-ota/README.md) |
| 看系统级分层与专用逻辑图形 | [CTDSM18 历史案例](../../../examples/ctdsm18/README.md) · [18 个 symbol 的几何数据](../assets/ctdsm18-symbols.json) · [父级布局数据](../assets/ctdsm18-layouts.json) |

## 电路与失效现象

| 当前任务 | 首个检查与案例入口 |
|---|---|
| 偏置的静态误差、失配与开启时间 | 确认外部参考、输出顺从范围与参考端负载。同一批样本分别量静态和开启，再按编号取通过交集。[两项联合判断](../../../examples/cross-pdk-current-mirror/README.md#同一样本的两项测量) · [静态误差归因](../../../examples/cross-pdk-current-mirror/README.md#拆开静态失配和输出电压敏感度) · [独立输出管定尺寸](../../../examples/cross-pdk-current-mirror/README.md#只加长输出管降低电压敏感度) |
| 偏置在扩展 PVT 下出现过冲 | 先算参考端充电时间，再从扩展工况里找限制开启或峰值的条件，按同一批样本复核。[仿真前预算](../../../examples/cross-pdk-current-mirror/README.md#仿真前先写下启动预算) · [扩展工况](../../../examples/cross-pdk-current-mirror/README.md#扩展-pvt-与高电源开启过冲) · [参考端反馈与输出过冲](../../../examples/cross-pdk-current-mirror/STARTUP_PVT.md) |
| 启动辅助电源电流过大 | 分开看辅助电源、参考注入和输出的峰值及发生时刻。[源端限流、六工况对照与复算](../../../examples/cross-pdk-current-mirror/STARTUP_PVT.md#降低辅助电源的开启电流) |
| 两级全差分 OTA 的稳定与建立 | 确认每侧负载、两种共模、差分步幅、功耗和建立约束。分别测差模与共模稳定性，覆盖上电和双向阶跃。[从实际 PDK 设计整机](../../../examples/smic18-ota-sizing/OTA.md) |
| 差分跟踪合格、平均电平漂移 | 先在零差分时核对支路电流，隔离共模检测，再查输入共模和输出摆幅的联合边界。[共模检测诊断](../../../examples/smic18-ota-sizing/OTA.md#定位共模误差并修正检测管尺寸) |
| 满幅建立、失配和修调 | 用实际负载测两个方向，并持续量到保持窗口结束。冻结校准规则和实际随机向量，比较同样本新增与退化，记录器件面积。[满幅建立](../../../examples/smic18-ota-sizing/OTA.md#满摆幅建立与局部失配) · [配对与面积](../../../examples/smic18-ota-sizing/OTA.md#匹配面积与共模偏置的取舍) · [原生修调](../../../examples/smic18-ota-sizing/TRIM.md) |
| 带内噪声 | 先确认输入/输出参考、单边谱单位、积分频带和真实负载。[复算噪声](../../../docs/TOOLS.md#从一份噪声谱复算带内电压) · [同一 OTA 的三档预算](../../../examples/smic18-ota-sizing/OTA.md#输入噪声会怎样改变选型) |
| ADC 采样驱动器 | 按位数、实际步幅与时序作预算。比较导通时的静态误差和双向采样，再冻结通过标称检查的版本测慢角失配。[从规格到优化](../../../examples/sky130-adc-driver/README.md#precision) · [改负载](../../../examples/sky130-adc-driver/README.md#change-load) · [独立样本](../../../examples/sky130-adc-driver/MATCHING.md) · [全输入范围复算](../../../examples/sky130-adc-driver/pipeline-replay/full-scale-static/README.md) |
| 自举采样开关 | 确认源阻抗、输入范围、保持负载、时钟和采样时刻。从实际下降沿复算失真，并从全波形检查端压。[开关对照](../../../examples/sky130-bootstrap-switch/README.md) |
| 可编程增益 | 从配置位追到导通支路和后级测量点，分别测每码增益和切码建立。[四档增益实测](../../../examples/sky130-programmable-gain/README.md) |
| LDO 拓扑 | 核对最低输入、满载时功率管所需栅压与驱动范围。对照环路、启动和卸载，检查补偿电容面积和静态电流。[真实两拓扑](../../../examples/sky130-ldo/README.md) |
| 动态比较器 | 在独立库按相同负载、输入极性和初始相位复测。原生 Maestro 历史和统计结果分别检查。[原生复跑](../../../examples/dynamic-comparator/README.md#从空目录复跑) |
