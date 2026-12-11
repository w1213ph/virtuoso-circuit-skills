# SKY130 低压差稳压器

用外部 0.600 V 参考，将 1.50–1.89 V 输入稳到 1.20 V，负载为 10 µA–1 mA。这个开发题比较了两种晶体管级环路，并用 22 与 47 nF 外部电容、两档 ESR 验证。可以打开两套原理图，在同一组工况下重测，或直接从一份真实频谱复算最差噪声。[原始规格与验收条件](../../docs/LDO_TRIAL.md)

![直接驱动 LDO 的 Xschem 父级测试台](direct/TB_LDO.sch.png)

## 打开工程

在 Linux 的仓库根目录运行 `sh examples/sky130-ldo/direct/open.sh bench`。将 `bench` 换成 `core` 可打开核心，换成 `symbol` 可看功能图。缓冲驱动将目录名改成 `buffered`。代码和网表验证使用 Xschem 3.4.4 和 ngspice 39。两套父级中，VREF 水平向左、VOUT 水平向右，VIN 竖直向上、VSS 竖直向下。独立导出的网表逐实例核对了模型、端序、连接和几何，并与实测 DUT 相同。[直接驱动核心](direct/LDO.sch.png) · [缓冲驱动核心](buffered/LDO.sch.png) · [直接驱动的原生图审计](direct/view-evidence.json)

## 两种电路测出了什么

| 固定规格 | 直接驱动 | 增加独立栅极驱动级 |
|---|---:|---:|
| 直流输出 1.176–1.224 V 与电流门槛 | 81/81，1.19080–1.21855 V，最大静态电流 44.48 µA | 81/81，1.19093–1.20200 V，最大 45.80 µA |
| 相位裕量 ≥55°、增益裕量 ≥8 dB | 324/324，最差分别为 61.57°、44.73 dB | 0/324，最低相位裕量 1.15° |
| 双向负载阶跃 ≤120 mV、≤100 µs | 24/24，最大偏差 67.23 mV，最慢 72.73 µs | 15/24 |
| 启动峰值 ≤1.32 V、≤100 µs 建立 | 48/48，最高 1.221 V，最慢 79.18 µs | 2/48，最高 1.805 V |
| 输出噪声 10 Hz–100 kHz ≤200 µV RMS | 6/6，最高 162.32 µV RMS | 2/6，最高 604.98 µV RMS |
| 器件几何估算 | MOS 栅 60.50 µm²，多晶硅条 474.55 µm²，MIM 极板 10,999.31 µm² | MOS 栅 60.75 µm²，多晶硅条 338.51 µm²，MIM 极板 13,499.24 µm² |

功率管两版都是 16 个 5 µm × 0.15 µm 的并联单元。实测器件扫描显示 20 µm 总宽在部分低压慢角无法提供满载电流。选定直驱版在 1.50 V、满载时最低输出 1.19080 V，对应压差 309.20 mV。VREF 连接 MOS 栅，81 个直流工况中模型报告的参考端直流电流为 0。缓冲版改善了直流输出范围，额外的反相驱动级使轻载环路的相位裕量过低，当前实现保留供对照。[逐工况与器件端压数据](development-review.json) · [两端口环路测量方法](https://doi.org/10.1109/101.900125)

直接驱动的 26 pF 版曾在 SS、85 °C、1.50 V、47 nF 下卸载，耗时 120.03 µs。到 100 µs 截止时，输出仍高出规定上限 13.68 mV。增大输入对宽度至每只 18 µm，补偿换成约 22 pF 和 1.30 MΩ，并将反馈分压由 20 kΩ/20 kΩ 改成 15.872 kΩ/16.000 kΩ。较低的分压电阻提高了轻载放电电流，稍降反馈设定值也给快角轻载留下了裕量。改动合计使最慢卸载降至 72.73 µs，最大静态电流由 36.68 µA 升到 44.48 µA。22 pF 由 28 块约 19.82 µm × 19.82 µm 的 MIM 单元实现，极板规模约 0.011 mm²。几何估算还需加上实际间隔、引线和保护结构。

## 复跑和复算

从仓库根目录运行 `python examples/sky130-ldo/review.py`，用 Python 对照归档工况并复算直接驱动版的最差输出噪声。命令成功时返回 0。表中 `Kept`、`Gained` 和 `Lost` 分别表示保留、新增和丢失的通过条件，负载阶跃按上升和下降分开计数。用 `--baseline direct --json` 检查改用缓冲驱动后失去哪些条件，按工况键找到对应的已测数值。[两套逐工况记录](development-review.json)

两版在直流都为 81/81。在缓冲版最弱的同一工况（SS、85 °C、输入 1.50 V、负载 10 µA、47 nF、0.10 Ω），缓冲版相位裕量为 1.15°，直驱版为 74.59°，规格为至少 55°。按固定规格选择直驱版。两版的误差放大器、补偿及反馈取值也不同，如需归因到这些设计变量，应继续做同条件单变量对照。

报告中的 `162.317135 uV RMS` 来自 [401 点输出噪声幅度谱](output-noise.csv) 的重新积分。单独复算时也可运行 `python examples/sky130-ldo/replay_noise.py`。其余表格使用保存的原仿真测量记录。

另用 33 nF 和 0.68 Ω 复跑直接驱动版的慢角双向阶跃。用与 ADC 偏置相同的前仿工具，可从保存的 VOUT 波形量得加载 52.025 µs、卸载 62.875 µs。 [实际工况与测量计划](settling-replay/prelayout.json) · [共用复算命令](../../docs/TOOLS.md#从原始建立波形生成验收报告)

### 从返回比复算相位裕量

两版都取 SS、85 °C、输入 1.50 V、负载 10 µA、47 nF 和 0.10 Ω。原仿真用同一探针的电压与电流两种注入，在两个副本的直流工作点一致后重建返回比。各保留 0.1 Hz 到 1 GHz 的 551 个频点。用通用验收工具复算，直驱版在 8.05 kHz 交越，裕量 74.59°，缓冲版在 12.82 kHz 交越，裕量 1.15°。图画出两处交越附近的曲线，完整数据可由计划中的 CSV 打开。 [同工况测量计划](stability-replay/prelayout.json) · [共用复算命令](../../docs/TOOLS.md#从复数返回比复算相位裕量)

![慢角 LDO 直驱与缓冲版的实际返回比，标出了各自的 0 dB 交越和相位裕量](stability-replay/bode.png)

要给新规格建立完整的相位裕量计划，可复制示例的工况轴，修改已确认的角落、负载和输出电容，再用 `expand` 生成测试和路径。示例原值组合出 324 个工况，路径与本案例归档中的 `ac/` 测量目录一致。[LDO 工况计划模板](stability-plan.example.json) · [展开与核对命令](../../docs/TOOLS.md#从规格生成前仿工况)

### 重新仿真

有 ngspice 时，先用固定修订和 SHA-256 准备两类模型，再从原生导出的 DUT 网表跑同一套矩阵。

```sh
python examples/sky130-ldo/prepare_models.py --mos work/ldo-models/mos --passives work/ldo-models/passives
python examples/sky130-ldo/run.py direct --mos work/ldo-models/mos --passives work/ldo-models/passives --out work/ldo-direct
python examples/sky130-ldo/run.py buffered --mos work/ldo-models/mos --passives work/ldo-models/passives --out work/ldo-buffered
```

加 `--plan` 可从显式规格运行已声明的测试并自动验收。下面的计划包含 324 项环路 PM 和 33 nF 慢角的双向负载恢复。325 次仿真生成 326 项测量，原因是一次阶跃仿真同时保存加载和卸载。[可执行规格](prelayout.example.json) · [实际结果](../../docs/VALIDATION.md#从规格到真实前仿与自动验收)

```sh
python examples/sky130-ldo/run.py direct --mos work/ldo-models/mos --passives work/ldo-models/passives --plan examples/sky130-ldo/prelayout.example.json --out work/ldo-prelayout
```

该命令的测试台支持实际 AC 工况与既有 10 µA ↔ 1 mA 双向阶跃。环路负载、电源、温度和输出电容由计划生成，恢复带和时限由测量与目标字段指定。结果在 `work/ldo-prelayout/ACCEPTANCE.md`，原始证据可从 `recorded.json` 查到。

原开发矩阵在每个工况生成输入 deck、原始数据和日志，汇总到 `summary.json`。退出码 0 表示本次运行的性能检查及端压范围检查通过，1 表示超限或某工况未通过，2 表示运行入口错误。`--quick` 只跑 22 nF 和三个代表性工况。改了可编辑图后，需重新导出并核对 DUT 网表。父级 `TB_LDO.sch` 是名义电路，矩阵脚本从同一 DUT 网表生成实际各工况，按测量需求插入 DC 为零的反馈探针。

可从完成的矩阵里选择一条原始瞬态，把最大步长从 50 ns 减到 25 ns。以下命令复测选定版最慢的卸载工况。[三次细步长复测及波形哈希](refinement.json)

```sh
python examples/sky130-ldo/ldo_measure.py --refine-from work/ldo-direct --case load/ss_85C_1.5V_10uA_47nF_1ohm --out work/ldo-direct-refine
```

50 ns 和 25 ns 下，选定版的最慢卸载分别为 72.725 和 72.713 µs，判定一致。满载快上电应力最大的工况下，功率管最低 VGS 从 −1.888764 变为 −1.888785 V，两档结果均在引用的模型范围内。

MOS 扫描覆盖 TT、SS、FF 和三档温度，电阻和 MIM 在三角使用同一套典型 RC 参数并保留模型温度项。直接驱动版记录了有符号的 VGS、VDS、VGD、VGB、VBS、VBD。VGS、VDS、VBS 在所测工况下处于引用的 SPICE 模型范围，其他三项记录极值。此开发题的证据范围是锁定模型下的确定性前仿，独立失配、被动角落和预留题验收仍待完成。[SKY130 器件模型区间](https://skywater-pdk.readthedocs.io/en/main/rules/device-details.html) · [锁定的无源模型输入](models-passives.lock.json)
