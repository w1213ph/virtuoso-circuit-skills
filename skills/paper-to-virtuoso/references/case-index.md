# 按电路和现象找案例

先在本页定位与你当前任务一致的条目，再打开对应的案例章节。图纸和测值使用各例的工艺、负载和工况。

新工程用 [`new_task.py`](../../../docs/TOOLS.md#建立一份任务记录) 生成自己的 `TASK.md`。交付时在该页补工程打开入口和验收链接。若将工程整理为公开案例，在下面相应类别加一条指向 `examples/<案例>` 内 Markdown 入口的链接。规格、复跑步骤和证据留在案例目录，本页保留适用条件与入口。公共仓库检查会标出尚未挂入索引的案例。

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
| 两级全差分 OTA | 确认每侧负载、两种共模、差分步幅、功耗和建立约束。分别测差模与共模稳定性，覆盖上电和双向阶跃。[从实际 PDK 设计整机](../../../examples/smic18-ota-sizing/OTA.md) |
| 差分跟踪合格、平均电平漂移 | 先在零差分时核对支路电流，隔离共模检测，再查输入共模和输出摆幅的联合边界。[共模检测诊断](../../../examples/smic18-ota-sizing/OTA.md#定位共模误差并修正检测管尺寸) |
| 满幅建立、失配和修调 | 用实际负载测两个方向，并持续量到保持窗口结束。冻结校准规则和实际随机向量，比较同样本新增与退化，记录器件面积。[满幅建立](../../../examples/smic18-ota-sizing/OTA.md#满摆幅建立与局部失配) · [配对与面积](../../../examples/smic18-ota-sizing/OTA.md#匹配面积与共模偏置的取舍) · [原生修调](../../../examples/smic18-ota-sizing/TRIM.md) |
| 带内噪声 | 先确认输入/输出参考、单边谱单位、积分频带和真实负载。[复算噪声](../../../docs/TOOLS.md#从一份噪声谱复算带内电压) · [同一 OTA 的三档预算](../../../examples/smic18-ota-sizing/OTA.md#输入噪声会怎样改变选型) |
| 复制 ADC 外部偏置 | 确认参考电流、参考端负载和建立判据。搜索限定于已测尺寸并保留超限诊断。[SMIC18 与 Maestro](../../../examples/smic18-bias-mirror/README.md) · [SKY130](../../../examples/sky130-current-mirror/README.md) · [SKY130/GF180 重定尺寸](../../../examples/cross-pdk-current-mirror/README.md) |
| ADC 采样驱动器 | 按位数、实际步幅与时序作预算。比较导通时的静态误差和双向采样，再冻结通过标称检查的版本测慢角失配。[从规格到优化](../../../examples/sky130-adc-driver/README.md#precision) · [改负载](../../../examples/sky130-adc-driver/README.md#change-load) · [独立样本](../../../examples/sky130-adc-driver/MATCHING.md) |
| 自举采样开关 | 确认源阻抗、输入范围、保持负载、时钟和采样时刻。从实际下降沿复算失真，并从全波形检查端压。[开关对照](../../../examples/sky130-bootstrap-switch/README.md) |
| 可编程增益 | 从配置位追到导通支路和后级测量点，分别测每码增益和切码建立。[四档增益实测](../../../examples/sky130-programmable-gain/README.md) |
| LDO 拓扑 | 核对最低输入、满载时功率管所需栅压与驱动范围。对照环路、启动和卸载，检查补偿电容面积和静态电流。[真实两拓扑](../../../examples/sky130-ldo/README.md) |
| 动态比较器 | 在独立库按相同负载、输入极性和初始相位复测。原生 Maestro 历史和统计结果分别检查。[原生复跑](../../../examples/dynamic-comparator/README.md#从空目录复跑) |
