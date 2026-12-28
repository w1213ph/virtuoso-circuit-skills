# 工具用法与常见问题

[双工艺施密特触发器](../examples/cross-pdk-schmitt/README.md)用 `transfer_measure.switching_window` 处理秒、伏单位的输入输出，分别报告翻转间距和保持。`plan_mos.py --inputs in` 按连接识别串并联和取样点。读快照时 `--masters` 支持 `{"lib/fet":{"type":"NMOS","terminals":{"D":"drain","G":"gate","S":"source","B":"bulk"}}}`，库名与器件名联合匹配优先。端子映射不替代有效 CDF 核对。

以下命令从仓库根目录运行，离线工具使用 Python 3.9+ 标准库。原生 symbol 的 SKILL 在 Virtuoso 内执行。动态比较器的原生入口在已配置 Cadence 和 SMIC18 的 Linux 主机上直接启动 Virtuoso、SI 和 Spectre。

## 先选工具

| 工具 | 输入 | 得到什么 |
|---|---|---|
| [离线演示](../demo.py) | `python demo.py` 查看入口，接 `symbols`、`ota`、`bias`、`mixer`、`ldo` 或 `sar` | 符号预览、原生绘图草稿、稳压器对照或 SAR 逐帧诊断。后两项支持 `--json` |
| [10 位 SAR 整机](../examples/monotonic-sar-adc/PROJECT.md) | `python examples/monotonic-sar-adc/liu.py records --table` 复算整机输出，`ideal` 查看理想判决 | 六组频谱、五组斜坡、首个最大码差帧。原生建库和前仿另需本机 SMIC18 配置 |
| [`run_native.py`](../examples/dynamic-comparator/README.md#从空目录复跑) | 比较器案例的本地 Cadence、PDK 和工况配置 | 两套原生 OA、gm/ID 表、PSF 和逐工况测量报告 |
| [`render_symbols.py`](#预览-18-个参考-symbol) | 仓库自带参考数据 | 18 个 SVG 预览 |
| [`emit_symbols.py`](#在-virtuoso-中生成原生-symbol) | 新库名、目标库目录、真实技术库名 | 创建 18 个原生 symbol 的 `.il` 文件 |
| [`new_task.py`](#建立一份任务记录) | 项目前缀、任务类型、新目录、可选电路类别 | 项目索引、待确认的需求、验收记录、前仿计划和分类目录 |
| [`check_prelayout.py`](#核对和比较前仿记录) | 前仿计划、输入文件、证据 | 生成工况计划，复算波形或测量表，并比较同条件的候选 |
| [`draw_stage.py`](../examples/smic18-mos-stages/README.md) | SMIC18 四端表、无源支路和测试条件 | 同时生成核心、symbol 和父级。用 `--verify` 核对，`--decks` 准备分析，`--psf` 读[偏置重启](../examples/smic18-mos-stages/BIAS.md)或混频结果 |
| [`clock_load` 与 `reference_buffer.py`](../examples/smic18-mos-stages/REFERENCE.md) | 整周期电流、允许压降或已保存的跟随器 | 分频率阻抗估算、原生核心和负载台、反馈探针与 STB、AC、噪声分析正文 |
| [分压选型与驱动回放](../skills/paper-to-virtuoso/references/physical-sizing.md#按负载选择器件) | 合法单元、实际阻值、带符号的瞬态负载 | 成组尺寸、静态代价、充放电电荷和各采样时刻压降 |
| [`review_views.py`](#把核心和真实父级放在同一页) | 保存的原生视图和父级实例 | 可离线查看的单页或多组图，含局部、端子和参数对照 |
| [`audit_electrical.py`](#比较重排前后的电气数据) | 两份完整电气回读 JSON | 参数、master、端子网络和端口的差异报告 |
| [`compare_netlists.py`](#比较重排前后的电气数据) | 两份原生 Spectre 或 SPICE 网表 | 保留子电路范围、端序及执行指令的文本比较结果 |
| [`scripts/check_repo.py`](#检查仓库与工具) | 当前仓库文件 | 检查本地链接、案例首页登记、参考数据和发布文件 |

比较器入口位于 `examples/dynamic-comparator/`。通用电路工具位于 `skills/paper-to-virtuoso/scripts/`，可用 `--help` 查看参数。仓库维护工具直接从 `scripts/` 运行。[目录职责](PROJECT_STRUCTURE.md#文件放在哪里)

## 从规格生成前仿工况

把已确认的工艺角、温度、电源、负载等离散取值写到 `required_sweeps` 的 `axes`。同一项指标、限值、探针和测量方法写一次，放在该组 `test_template`。下面用 LDO 的已测范围生成新的前仿计划。

```sh
mkdir -p work/ldo-conditions
cp examples/sky130-ldo/stability-plan.example.json work/ldo-conditions/draft.json
python skills/paper-to-virtuoso/scripts/check_prelayout.py expand --plan work/ldo-conditions/draft.json --out work/ldo-conditions/prelayout.json
```

这个例子要求 **324 个工况**。`expand` 用工况轴自动生成测试 ID、实际条件和文件路径，输出计划文件和覆盖数。路径可用 `$` 加花括号引用轴名，例如 `ac/` 下以 `${corner}` 开头的测试目录。输入和输出计划放在同一目录，实际相对路径见[模板](../examples/sky130-ldo/stability-plan.example.json)。固定值放在 `test_template.conditions`。如果温度和电源随工艺角成组给定，就按每组各写一条 `required_sweeps`，组内再展开。例如三个指定 PVT 点各测跟踪、保持，只需六项。

有原生网表后用 `snapshot` 核对输入和计划覆盖，有扫频或波形后用 `replay` 或 `check` 判定实测。逐工况复算时给每个点一个独立的原始文件路径，共用的模型和测试台定义可在 `reference_inputs` 记录。`required`、`planned` 和 `missing` 分别指要求数、列入计划的工况数和缺口。选择工艺角和极端条件时，以目标 PDK 支持的模型与项目确认的工作范围为准。 [真实矩阵对照](VALIDATION.md#工况计划与真实矩阵的对照)

## 从规格运行前仿和自动验收

准备锁定的 [SKY130 模型与 LDO 无源器件](../examples/sky130-ldo/README.md#重新仿真)后，在仓库根目录运行。每次使用一个新输出目录。

```sh
python examples/sky130-ldo/run.py direct --mos work/ldo-models/mos --passives work/ldo-models/passives --plan examples/sky130-ldo/prelayout.example.json --out work/ldo-prelayout
python skills/paper-to-virtuoso/scripts/check_prelayout.py check --plan work/ldo-prelayout/recorded.json --markdown

python examples/sky130-adc-driver/run_plan.py --spec examples/sky130-adc-driver/prelayout.example.json --sizing examples/sky130-adc-driver/frozen-sizing.example.json --models work/ldo-models/mos --out work/adc-prelayout
python skills/paper-to-virtuoso/scripts/check_prelayout.py check --plan work/adc-prelayout/recorded.json --markdown
```

LDO 计划写明工艺角、温度、供电、负载、电容、ESR 和验收限值。命令将展开的工况用于生成实际仿真网表。ADC 输入文件写明位数、量化范围、电容、时序、相位裕量与配对 PVT，命令用冻结尺寸从 Xschem 重新导出核心和采样负载，再生成跟踪、保持及双向阶跃测试。

两种电路共用工况展开、仿真调度和证据查验。一个实际仿真可以支持多项测量，例如 LDO 的双向恢复分别验收。输出目录保存原始规格、展开后的 `prelayout.json`、实际网表和求解日志、绑定证据的 `recorded.json` 与 `ACCEPTANCE.md`。返回 `0` 表示计划达标，返回 `1` 表示记录里有超限或缺证项目，返回 `2` 可按出错提示检查输入或准备工具。[两种电路的实跑回执](VALIDATION.md#从规格到真实前仿与自动验收) · [可离线复算的 8 位与 10 位数据](../examples/sky130-adc-driver/pipeline-replay/README.md)

ADC 驱动还可在规格中声明 `full_scale_static`，把输入区间、静态偏移、增益误差及端点拟合残差纳入同一验收。 [用 1 V 输入范围复跑和离线复算](../examples/sky130-adc-driver/pipeline-replay/full-scale-static/README.md)

## 从原始建立波形生成验收报告

先确认计时起点、误差带、观察终点和时限，再把它们写入已有的 `prelayout.json`。下面两个例子提供实测 ngspice 波形的相关列和对应测试网表，复算使用 Python 标准库。

```sh
python skills/paper-to-virtuoso/scripts/check_prelayout.py replay --plan examples/cross-pdk-current-mirror/settling-replay/prelayout.json --markdown
python skills/paper-to-virtuoso/scripts/check_prelayout.py replay --plan examples/sky130-ldo/settling-replay/prelayout.json --markdown
```

| 测试 | 如何确定计时起点 | 怎样算建立 |
|---|---|---|
| 225 fF ADC 偏置 | `trigger` 指定 `i(vbias)` 向下穿过 −7.92 µA，即参考电流达到 8 µA 的 99%。相邻采样点间做线性插值。 | 以每个工艺自己的直流输出电流为目标。取最后一次进入 ±1% 且保持到 300 ns 的采样时刻。 |
| 33 nF、0.68 Ω LDO | `start_s` 为负载斜坡结束时刻。加载 201 µs，卸载 402 µs。 | 取最后一次进入 1.176–1.224 V 且保持至本段结束的采样时刻。 |

在 `recompute` 中使用 `settling_time`，将 `signal` 设为波形列名，`target` 和 `tolerance` 填该列的原始单位。`start_s` 或 `trigger` 二选一。`stop_s` 和 `max_step_s` 用秒。报告的时间单位由测试条目的 `unit` 决定。建立时间的验收阈值填在 `target.limits`，签认状态填在 `target.confirmed`。观察窗内始终未建立时，报告给出时间下界，只有在窗口已覆盖时限时才判超限。

把示例目录复制到自己的工作目录后，可在 `replay` 时附加同目录的新输出路径 `--out recorded.json`，把测值、测试定义与原始证据摘要保存在一份可复核的计划里。再运行 `check --plan recorded.json --markdown` 核对该记录。要在同一波形上测试新的时限，用一份 `results` 为空的新计划修改目标。 [偏置计划](../examples/cross-pdk-current-mirror/settling-replay/prelayout.json) · [LDO 计划](../examples/sky130-ldo/settling-replay/prelayout.json)

## 从复数返回比复算相位裕量

在一组固定负载、偏置和工况下保存被测环路的复数返回比。用实际探针的定义填写符号和扫频范围。下面两份练习用 Python 复算，所用网表和扫频数据都在对应目录。

```sh
python skills/paper-to-virtuoso/scripts/check_prelayout.py replay --plan examples/sky130-ldo/stability-replay/prelayout.json --markdown
python skills/paper-to-virtuoso/scripts/check_prelayout.py replay --plan examples/sky130-adc-driver/stability-replay/prelayout.json --markdown
```

LDO 练习返回 `1`，因为直驱版 74.59° 通过，缓冲版 1.15° 低于 55°。采样驱动器的跟踪 98.34°、保持 74.50° 都通过 60°，返回 `0`。报告列出实际 0 dB 交越频率。加 `--out 同目录中的新文件.json` 可保存测值与证据摘要，再用 `check --plan 同目录中的新文件.json` 回读验证。[直驱与缓冲版对照](../examples/sky130-ldo/README.md#从返回比复算相位裕量) · [采样驱动器跟踪与保持](../examples/sky130-adc-driver/README.md#复算跟踪与保持的相位裕量)

在测试的 `recompute` 中选择 `loop_phase_margin`，结果 `unit` 写 `deg`。CSV 必须含正值递增的 `frequency_Hz`，另外通过 `real` 和 `imag` 指定同一返回比的实部与虚部列。`return_sign` 按探针定义取 `1` 或 `-1`，使负反馈的返回比在低频为接近正实数。`range_Hz` 填扫频的起点和终点。每十倍频 60 点时，`max_step_decades` 可设为 `0.0167`，给导出频率的小数舍入留出余量。更改测量条件、符号或文件后，用计划副本生成新的回执。

工具沿频率展开相位，在对数频率上对增益和相位插值。只有一个下降的 0 dB 交越，并且扫频从高于 0 dB 开始、低于 0 dB 结束时，才用该交越的相位加 180° 判定。低频相位离零达到 10° 时向低频多扫。交越落在正相位分支时另查探针符号和采样密度。−210° 的裕量为 −30°，+150° 不自动记为 330°。符号不符、多次交越或贴到 0 dB 又折返会生成 `LOOP_REVIEW_REQUIRED`，报告保留观察到的交越。起止频率或相邻点间距不符时，提示补齐扫频。报告检验该次小信号测量。宽范围负载、其他环路和大信号建立按各自测试验收。

## 从一份噪声谱复算带内电压

在已有测试的 `measurement` 说明旁增加 `recompute`。例如对差分输入噪声，可使用下列配置，将该测试的 `unit` 设为 `uV RMS`，并在结果的 `evidence` 中记录同名 CSV 的 SHA-256。

```json
{"method":"band_noise_rms","file":"spectrum.csv","axis":"frequency_Hz","density":"input_V_per_sqrt_Hz","density_unit":"V/sqrt(Hz)","band_Hz":[10,100000]}
```

默认沿用线性功率积分。若两种插值的 RMS 相差超过 1%，报告会提示加密扫频。对明确服从幂律的正频率、正功率区间，在 recompute 中声明 `"interpolation":"log-log"` 可逐段按幂律积分，含 1/f 和截断带边。两种插值接近也可能漏掉窄峰。

CSV 第一行为列名。幅度谱密度列以 `_V_per_sqrt_Hz` 结尾，功率谱密度列以 `_V2_per_Hz` 结尾并配 `V2/Hz`。程序将单边幅度谱平方，在实际频率轴上线性插值功率，积分后开方，再换算到指定的 RMS 单位。测量频率须严格递增并覆盖整个频带。只给输出端频谱时，先按同一工况每个频点的差分增益折回输入端，再核验输入等效指标。

`MEASUREMENT_MISMATCH` 会同时给出原报告数值和复算值。`INVALID_SPECTRUM` 给出缺失频带、列名、单位或数据行原因。通过数值一致性核对后，以复算值判定硬指标；修改频带、端口或密度类型会使旧测量失效。已有只含摘要的计划仍能按原字段核验。仿真出处和端口接法需由原生回读建立。[可运行的原生示例](../examples/smic18-ota-sizing/OTA.md#输入噪声会怎样改变选型)

从仓库根目录运行 `python scripts/benchmark_noise_replay.py` 可重放 12 个固定用例。另有 `python scripts/check_noise_reference.py --ngspice ngspice`，它实际仿真两个 RC 电路，将带内输出噪声和全扫频积分分别与解析式核对。

## 从原始点复算器件电压余量

沿用 `check_prelayout.py` 的 `snapshot` 和 `check`。先把 DUT 网表和测试台列入输入，固定要测的端子、网格或时间窗。保存原始数据后，在结果的 `evidence` 记录原波形及转换 CSV 的 SHA-256。将测试的 `target.limits` 设为 `{">=":0}` 可检查余量是否非负。

- `mos_saturation_margin` 从直流工作点复算最小的 |VDS| − |VDSAT|。CSV 的识别列由 `axes` 指定，值按 CSV 原文匹配，要求每个组合恰好一行。两个电压列的后缀必须同结果单位一致，可用 `_V` 或 `_mV`。按同一电路把适用饱和要求的器件列进网格。输出给出最差工况、两项电压及负余量点数。
- `terminal_voltage_margin` 用两个 `_V` 节点列计算有符号端压，先减 `negative` 再与 `bounds_V` 的上下限比较。CSV 的 `time_s` 严格递增并覆盖 `window_s`，窗口内检查最大采样间隔。除最差时刻、端压和余量，还按相邻点线性插值给出低于下限、超过上限的累计秒数及最长连续越界时间（`below_s`、`above_s`、`longest_excursion_s`）。采样点之间可能有漏掉的尖峰，诊断阈值不能代替工艺许可。

```json
{"method":"mos_saturation_margin","file":"points.csv","vds":"vds_mV","vdsat":"vdsat_mV","axes":{"corner":["tt","ss","ff"],"device":["MCTP","MCTN"]}}
```

```json
{"method":"terminal_voltage_margin","file":"step.csv","positive":"source_V","negative":"body_V","bounds_V":[-5.5,0.2],"window_s":[0,0.000018],"max_step_s":6.25001e-11}
```

第二段示例使用厚栅 PMOS 的源区对阱电压与开关案例的工程预算。给实际电路填写工艺器件、端压方向、上下限来源，以及窗口和所测事件。分别给需要检查的 VGS、VGD、VGB、VDS 和体端相关的有符号压差建立测试。原始数据缺行、重行、非有限值、时间窗不完整或时间步过大时，返回 `INVALID_VOLTAGE_DATA`，由报告标为 `BLOCKED`。摘要值与复算值不符则为 `MEASUREMENT_MISMATCH`。[SMIC18 原始工作点](../examples/smic18-ota-sizing/HEADROOM.md) · [SKY130 工程预算与模型有效范围](../examples/sky130-bootstrap-switch/README.md)

## 从完整工况表复算 PVT 和 Monte Carlo

在已有 `check_prelayout.py` 计划的 `recompute` 中声明要验收的全部组合。CSV 中的轴值按文本匹配，`1.80` 和 `1.8` 是不同标签。若若干值绑在一起，例如某个模型角同时绑定电压、温度，使用一列唯一工况名，另在测试条件或输入文件中记录其完整定义。每个组合须有且仅有一行，有测值时填 `run_status=measured`，求解失败时填 `run_failed` 并留空数值列。结果的 `evidence` 绑定 CSV 和相关仿真证据的 SHA-256。

以下计划片段从同一负载的多个工况取最大的建立时间，测试的 `unit` 使用 `ns`，硬指标用上限。检查最小相位裕度时用 `"sense":"min"` 和下限。双边约束可分别声明最小值和最大值两个测试。

```json
{"method":"pvt_worst_case","file":"pvt.csv","axes":{"condition":["tt_1p80_27","ss_1p62_85","ff_1p80_n40"]},"value":"settling_ns","sense":"max"}
```

Monte Carlo 的 CSV 包含 `draw_id`。一个 ID 对应一组实际抽样参数，跨工况沿用同一 ID。先冻结工况、校准规则、抽样参数与分母，再在 `metrics` 给每个参与判定的测值定义单位和限值。预先声明实际计划使用的样本集合。每个样本的所有工况和全部指标通过才计为一个联合通过，测试的 `unit` 用 `%`，`target.limits` 填所需通过比例。

```json
{
  "method": "mc_statistics",
  "file": "draws.csv",
  "axes": {"draw_id": ["seed-1", "seed-2"], "condition": ["tt", "ss"]},
  "metrics": {
    "offset_mV": {"unit": "mV", "limits": {">=": -1, "<=": 1}},
    "power_uW": {"unit": "uW", "limits": {">": 0, "<=": 25.22}}
  }
}
```

报告列出失败样本及超限的工况。求解失败留在分母并阻断验收，缺行、重行、超出声明的轴和非有限数值也会阻断。每个工况的均值、样本标准差、均值 ±3σ 和 Cpk 使用完成了全部工况的样本。单边限值只计算对应方向的能力指数。样本数不足时标准差为空，标准差为零或指标包含等值要求时 Cpk 为空。分布描述和能力指数供诊断，实测判定使用逐样本的联合通过率。95% Wilson 区间只有在各抽样结果可以视为相互独立且同分布时才用于推断。对两版设计做配对比较时，先核对抽样参数向量及对应关系，再用 `paired_outcomes.py` 计算保住、新增和丢失的通过样本。[OTA 的配对复算与实际校准条件](../examples/smic18-ota-sizing/HEADROOM.md)

## 核对 MOS 器件和读取 Spectre 数据

[器件表示例](../skills/paper-to-virtuoso/assets/mos-masters.json)按 `库名/器件名` 描述实际 D/G/S/B 端子名、未旋转引脚坐标、每用户单位数据库格数及必需 CDF 字段。先复制到工作目录，按实际主符号填写。下列命令只生成只读检查文件。

```sh
python skills/paper-to-virtuoso/scripts/native_drawing.py --masters my-mos.json --out check-masters.il
```

在能找到对应库的独立 Virtuoso 图形会话加载生成文件。逐个核实 `MASTER_CHECK_OK`，失败时检查日志。`plan_mos.py --masters my-mos.json` 可复用同一份端子映射。检查限于每端一个引脚图形的四端 MOS。字段存在仍需结合实例回读确认回调后的尺寸、单位与 SI 端序。既有 SMIC18 布局模板保留原网格。

[共享绘图函数](../skills/paper-to-virtuoso/scripts/native_drawing.py)包括 `pulse_levels`、`pulse_timing`、`place`、`pin`、`draw_wire`、`matched_value_note` 和 `view_procedure`。新图显式传端口表、库名和实际 DBU。`runtime(masters)` 提供对应的 SKILL 函数。先在专用库核对生成的图及直接父级。

新工程直接从 `skills/paper-to-virtuoso/scripts` 导入共享函数。保留同级 `assets` 目录。原生 SI 导出和回读见 [native_si.py](../skills/paper-to-virtuoso/scripts/native_si.py)，SMIC18 专用的 MOS 与串联电阻几何见 [smic18_devices.py](../skills/paper-to-virtuoso/scripts/smic18_devices.py)。

```python
from pathlib import Path
from native_si import exported, hierarchy, outward_leads

# Read existing SI output in run/TB_AMP/{si.stdout,netlist}.
text = exported(Path("run"), "TB_AMP")
definitions, bench = hierarchy(text)
print(bench["XDUT"])
```

Use the cell and instance names from the saved design. `exported` joins continuation lines. Hash the original file for a byte comparison. `hierarchy` reads scalar SI cards and explicitly overridden PCell defaults. It rejects ambiguous assignments and unresolved defaults. Use `compare_netlists.py` for supported deck comparisons. 将 `outward_leads(shapes, instance, directions)` 的方向设为父级坐标系下各引脚的外向单位向量。先按名字检查是否重复，再验证端子、参数和引出线。仅有结构读数不能证明仿真行为。

从保存后的实例读取同一坐标系下的 G、B 端和包围盒。栅端和体端水平或垂直相对时，沿 G 到 B 的方向越过器件再折回原接点。仅引出电源标签时省略 `return_to`，将网名放在末端。下面的格距和余量仅为示例。

```python
from straight_routes import bulk_lead

points = bulk_lead(gate, bulk, bbox, grid=1/16, clearance=1/8, return_to=tap)
```

Use transformed pin positions and the saved instance box in user units. The tap must be outside the box on the same column (or row after rotation) as B. Check nearby wires and inspect expanded CDF text with `review_views.py prepare --large --detail`. 核对邻线和展开后的参数，整页缩放可能隐藏文字。

[波形读取](../skills/paper-to-virtuoso/scripts/spectre_psf.py)和 [Spectre 运行与依赖记录](../skills/paper-to-virtuoso/scripts/spectre_backend.py)均在 `skills/paper-to-virtuoso/scripts`。在 CAD 主机上，`spectre_backend.analysis` 按原始网表和作业记录复核单个分析。[Maestro 读取器](../skills/paper-to-virtuoso/scripts/ade_history.py)面向一个固定设计点，分别读保存状态、执行网表与结果库。多点扫描需另行按点对应。[两级 OTA](../examples/smic18-ota-sizing/OTA.en.md)同时演示原位复测和移动归档核对。

```python
from pathlib import Path
from spectre_psf import read_psf

dc = read_psf(Path("psf/dc.dc"), None, ["XDUT.M1:gm"])
loop = read_psf(Path("psf/stb.stb"), "freq", ["loopGain"], allow_complex=True)
step = read_psf(Path("psf/tran.tran"), "time", ["IN", "OUT"])
```

按实际文件名与保存信号替换示例。缺失结束标记、重复数据段、单点缺少请求的信号或非有限数值会报错。还要对照网表核验扫频范围、预期网格、激励和日志。二进制 PSF、蒙特卡洛索引与多维扫描不能直接作为单次结果读取。长帧 SAR 仍用原分块流程。

## 从四端连接识别配对支路

`--inputs` 按测试台的激励顺序填写栅极网名。单端镜像负载级会把感测支路排在左侧，让输出或下一级从右侧接出。

```sh
python skills/paper-to-virtuoso/scripts/plan_mos.py examples/dynamic-comparator/topology.json --inputs INP INN
python skills/paper-to-virtuoso/scripts/plan_mos.py examples/smic18-ota-sizing/fd01/stage.json --miller-paths
```

`--miller-paths` 只沿 MOS 栅漏之间的单个电容或串联 RC 追线。`nets` 和 `via` 按栅至漏排序，中间结点连向端口或第三只器件时不按纯串联处理。原生快照可用 `--masters` 提供本工艺的 NMOS、PMOS、C、R 映射，端子分别为 D/G/S/B 和 PLUS/MINUS。先确认实际级反相，再用 [`miller_zero`](../skills/paper-to-virtuoso/scripts/first_order_budget.py) 和本工况下被跨接管的跨导估计零点。配对 CDF 值相同才合并标注，手改后要重新读回。

输出 `groups` 是按电气功能配对的实例，`columns` 从左到右，每条主支路从输入管列到上一级负载，`nets` 给出追线的中间节点。该例的第二列为 `MNINP → MNQ_N → MPQ_N`，对应 `INP → XP → OUTN`。中心列是尾管。工具只给出组织关系，落图仍需实际 symbol 锚点、文字尺寸和布线空间。

[自偏置网络](../examples/smic18-mos-stages/BIAS.md)使用含 `resistors` 的连接表，`draw_stage.py` 不传 `--inputs`。先沿源极找电阻链，再由输出支路决定负载方向。其他启动接法请保留原连接另行绘制。

也可传入下节导出的单个晶体管级 schematic 快照。默认识别 `n18`、`p18` 及其 `_ckt` 版本，两级例子可含一只 `mim2`。使用 `--masters masters.json` 替换 MOS 映射时，例如 `{"my_n":"NMOS","my_p":"PMOS"}`，先确认端子确为 `D/G/S/B`。简单电流镜省略 `--inputs`，只允许一个栅漏短接的参考管。

有完整尺寸和测试台条件时，可从[四端表直接画到测试台](../examples/smic18-mos-stages/README.md)。例如 `python examples/smic18-mos-stages/draw_stage.py examples/smic18-mos-stages/six-p.json --inputs A B --out work/six-demo` 生成绘图脚本。该例 B 侧负载栅漏短接，`nets.noninverting` 为 B。在具备 SMIC18 的站点加 `--cds-lib` 可建新库并核对保存视图与两份 SI 网表。

静态互补 CMOS 门按上下拉网络识别反相器、与非门和或非门。[门形和理想逻辑表](../examples/smic18-mos-stages/README.md#数字控制端用什么门形)与实际测试台输入一起生成。

对[两级放大器](../examples/smic18-mos-stages/README.md#带米勒补偿的两级放大器)，先查 `nets.interstage` 驱动的 `groups.gain_branch`，再核对 `nets.plates` 的实际极板顺序。九管和十一管时钟锁存器沿用上例的专用生成器。未识别时先核对完整子电路边界和端子，不要删器件去套示例。

同样是九管或十一管，[折叠级](../examples/smic18-mos-stages/README.md#折叠共源共栅-ota)会在输入漏端接入互补共栅管的源端。`columns` 给出两条外侧电流支路、输入对和尾管的位置关系。选择[分压反馈夹具](../examples/smic18-mos-stages/README.md#两档-pga-的反馈路径)后再核对 `PGA18_TAP` 子图、其独立 SI 与父级嵌入的器件卡。手动调管后可[从有效 CDF 刷新尺寸说明](../examples/smic18-mos-stages/README.md#手改尺寸后刷新白色说明)。

`--verify 已保存目录 --decks 新目录` 先复核原生导出，再按电路生成 Spectre 输入。给新目录提供本地 `models.scs` 后运行仿真。[直驱 LDO](../examples/smic18-mos-stages/README.md#直驱-ldo)按夹具生成直流、环路或瞬态分析，兼容 `--ldo-decks`。[双平衡混频器](../examples/smic18-mos-stages/README.md#双平衡混频器)按 `--inputs RF正 RF负 LO正 LO负` 建图，使用 `--verify 已保存目录 --mixer-psf 波形文件` 从 PSF ASCII 读取差频和和频。

## 只读导出与检查父级引线

在已配置库映射和目标 PDK 的独立 Virtuoso 工程中，先生成要读取的单个 saved view 的 SKILL。为脚本和 JSON 指定新路径，将脚本交给该工程的 Virtuoso 进程加载。

```sh
python skills/paper-to-virtuoso/scripts/emit_audit_skill.py --lib DEMO --cell TB_OTA --view schematic --script build/read-ota.il --snapshot build/ota-snapshot.json --include-geometry
```

导出完成后日志出现 `VCS_AUDIT_SNAPSHOT_WRITTEN`。执行 SKILL 的工作目录须能解析 `--snapshot` 的路径，或直接写运行 Cadence 的主机上的绝对路径。用 `--view symbol` 可导出已保存的 symbol。快照保留实例 master、已保存属性和逐个端子网络，可作为 `audit_electrical.py` 的实际读回。加 `--include-geometry` 会记录 DBU、变换后的端口锚点与原生图形。

检查父级首段线时，`directions.json` 用父级画面坐标填写要核对的端口。旋转、镜像后的锚点取自实际实例。

```json
{"XDUT":{"INP":"left","OUTP":"right","VDD":"up","VSS":"down"}}
```

```sh
python skills/paper-to-virtuoso/scripts/audit_schematic_geometry.py --snapshot build/ota-snapshot.json --directions directions.json
```

程序报告斜线、不同网络的接触、交叉、重叠和指定端口的首段方向。返回 0 表示这些检查通过，1 表示有图形发现，2 表示输入无法检查。不同网名的交叉提示画面可能难读，电气连接仍以回读网名和网表为准。完整审图还需查看标签、器件留白和清晰度。

需要安排目视复查时，在同一命令后追加 `--readability`。如已知有效画布的像素宽高，也可直接指定视口。

```sh
python skills/paper-to-virtuoso/scripts/audit_schematic_geometry.py --snapshot build/ota-snapshot.json --viewport 1580 1030
```

`readability.inspect` 给出网线穿过其他文字框、文字框互叠的候选位置。框坐标采用原始用户单位，忽略边沿的两 DBU。用文字、网名和坐标回到原生图检查。优先移标注或调整相邻器件间隔，复查同一父级的全图和局部。`missing_boxes` 表示缺框而未查的文字数。

`readability.crossings` 对每处异网交叉给出网名、用户坐标、覆盖该点的接点椭圆框编号以及距最近接点中心的 DBU 距离。快照没有可用椭圆框时距离为 `null`。空列表不能证明两网独立，仍需核对截图、回读端子和 SI 网表。有交叉时依然返回 1。

`fit_estimates` 按整图适窗后的文字框短边从小到大排序，未扣除窗口留边。实际字高、笔画、动态 CDF、实例名和图形轮廓仍需目视确认。`path` 只用正交中心线提供提示，原有不支持线型的报告仍保留。阅读提示不改变退出码。

### 把核心和真实父级放在同一页

[五管例子](../examples/smic18-mos-stages/README.md)完成原生建库后，可以为工程师生成本地读图页。下例从仓库根目录运行。默认本地与 CAD 主机共用同一路径。跨主机加 `--cad-dir /absolute/fresh/folder`，先在 CAD 主机建该空目录并加载本地生成的 `capture.il`，再将导出的 JSON、PNG 和 READY 复制回含 target.json 的本地 `--out` 目录。

```sh
tool=skills/paper-to-virtuoso/scripts/review_views.py
python "$tool" prepare --core STAGE18_DEMO/MOS_STAGE --parent STAGE18_DEMO/TB_MOS_STAGE/XDUT --detail M3 --neighbor analogLib/gnd --cdf w fw l fingers m vdc idc c --out work/reading
```

在能找到目标 `cds.lib` 的独立图形会话中，用 `load("/absolute/path/to/work/reading/capture.il")` 加载脚本。它只读打开保存后的视图，导出核心、M3 局部、symbol、实际父级中的 XDUT 局部和父级全图。脚本会关闭自己打开的图窗，不退出会话。发现已有同名输出时保留原文件。等 CIW 打印 `VCS_REVIEW_CAPTURED` 后再执行下条命令。

```sh
python "$tool" page --after work/reading --out work/reading.html
```

页面内嵌原生 PNG，离线即可打开。按数字选图，展开表格把子模块端口逐个对到父级网名。静态文字与线段检查只覆盖列出的 master。`--neighbor` 可重复，例如额外检查接地符号或邻近模块。`--detail` 可省略。`--cdf` 从核心和父级的实例读取列出的有效参数，能查到有默认值但未写入实例属性的沟道长度等。字段名依 PDK 和器件而定。省略该选项只列出快照中的部分显式属性。

对照时，两次的 `--cdf` 字段集合要相同。展开“器件、端子和所列参数”可查实例名、库、单元名、端子网名与参数变化。默认忽略位置和朝向，数值按原始写法比较，`1u` 和 `1000n` 也会列为变化。两次都没读到的字段不会出现在差异表里。先看清单确认字段覆盖，再查网表、模型和仿真设置。

若全图缩放让部分 PDK 文字消失，在较大的独立图形桌面给 `prepare` 加 `--large`。它同时放大只读窗口和导出尺寸，实测在 3200 × 2080 桌面导出 2960 像素宽的图。小屏幕可继续用 `--detail` 查局部。下面用同一工具检查 PGA 反馈电阻，同时带入旁边的 OTA 和地符号。

```sh
python "$tool" prepare --large --core STAGE18_DEMO/PGA18_TAP --parent STAGE18_DEMO/TB_MOS_STAGE/XTAP --detail R3 --neighbor STAGE18_DEMO/MOS_STAGE --neighbor analogLib/gnd --cdf w fw l fingers m vdc c r segL segW --out work/taps
```

重排前后各用新目录导出。给 `page` 加 `--before work/previous` 可以用左右键切换和并排比较，两版要选择同名的核心、父级、实例和局部。允许不同库。两次取景独立，不能用截图尺寸推断器件大小。页面列出可疑交叉和压字等提示，不能证明连通或性能。导出目录和页面可能含项目网名、参数、截图和本地路径，仅在工程授权范围使用。

### 把多个单元装在一个本地图册里

在 `work/sheets.json` 里列出已导出的目录。路径相对该清单。每组有唯一的 `title` 与 `after`。有旧图时加 `before`。可以用 `guide` 提一个读图问题，`start` 可选 `core`、`detail`、`symbol`、`placed`、`parent`。只有实际导出过的局部才能选。两组不同尺寸也可用 `labels` 标出真实含义。

```json
[
  {"title": "输入级", "after": "reading", "guide": "哪一路信号通过镜像负载到达输出？"},
  {"title": "父级引线", "before": "previous", "after": "reading", "start": "placed", "labels": ["初稿", "重排"]}
]
```

```sh
python skills/paper-to-virtuoso/scripts/review_views.py book --index work/sheets.json --out work/review.html
```

选择顶部的电路名称切换。点图可在该位置放大，拖动查看邻近图元。并排放大按画面比例定位，两张图可分别拖动。键盘左右键切换版本。可用 `review.html#2/placed/both` 直接查看第二组的父级局部对照。所有图片和表格保存在文件内，分享前核对每一组的授权范围。

### 找可以直连的折返线

给 `audit_schematic_geometry.py` 加 `--readability`。`readability.inspect` 中的 `aligned_pin_detour` 会列出两端 `terminals`、直线路径 `at`、原线段图元 `shapes`、需保留的网标 `label_shapes` 和预计缩短的 `saved_dbu`。例如同高度的比较器输出和负载之间绕了五段，原长 580 DBU，直线只需 380 DBU。图元序号只对本次快照有效。

只考虑同一网内恰有两个单锚点、线段连成单一路径、首尾引出方向能保留的情况。跳过分叉、全局网、散段、途中网标、与其他导线或器件相碰的路径。实际图元超出包围框、动态文字或自定义约束仍需看原生画面。工具只给建议。确认可直连后，在生成器里整条重画，保留网名和接点，重新保存并核对端子、网表与附近走线。

### 量导线与 symbol 的实际间距

先用上面的只读导出程序为父级和子模块各取一次 `--include-geometry` 快照。父级用 `--view schematic`，被实例化的单元用 `--view symbol`。例如动态比较器的父级是 `TB_CMP18_CMP_DYNAMIC`，子模块是 `CMP18_CMP_DYNAMIC`。

```sh
python skills/paper-to-virtuoso/scripts/audit_schematic_geometry.py --snapshot build/bench.json --symbol build/comparator.json --clearance-dbu 10
```

每个目标 master 提供一次 `--symbol`。程序按库名与 cell 名查找所有匹配实例，将图形变换到父级，并用每个回读引脚复核变换。未匹配或端点不符时退出 2。只提供 `--symbol` 会提示接触轮廓、引脚或静态字框的位置。可选的 `--clearance-dbu` 还列出小于指定间距的线段。例中 10 DBU 是测试值，按实际画面和连线格点选择。

先看 `readability.inspect` 中的 `wire_on_symbol` 或 `wire_near_symbol`。用父级用户坐标 `at`、最近的图形位置 `near` 和网名定位。正常从同网端口向外引出的首段允许接触自己的引脚，转折和回绕仍要查。两个端口同高且中间无遮挡时，优先删掉折返，直接水平连接。改动后重做保存检查和逐端对照。

`symbol_text_overlap` 表示同一 symbol 内的静态字框交叠，`symbol_stroke_through_text` 表示图形线段穿过静态字框。位置和字框按实例朝向换算到父级。按实际文字宽度重排引脚后重画父级，避免缩小字号来掩盖拥挤。

`symbol_outline_crossing` 提示同一条闭合折线内部的交叉。`symbol_lead_gap` 提示存在闭合轮廓的 symbol 中，单段引脚线的内端与其他线段或图形边界相隔超过 1 DBU。圆弧与反相圆按包围框估计，断开的触点可能有意保留。请看实际用途后再决定是否改图。

`readability.symbols.checked` 列出已查实例。检查按线段中心、图形折线和文字框计算，跳过选择框。圆弧等仅以包围框近似，`skipped` 是未处理的图元，`dynamic_labels` 是待在父级查看的动态文字。只有加载的 master 参与，未展开嵌套符号。间距提示不改变电气结果或退出码。

## 预览 18 个参考 symbol

```sh
python skills/paper-to-virtuoso/scripts/render_symbols.py --out build/reference
```

打开 `build/reference/` 中的 SVG。预览与原生生成器使用同一份图形数据；浏览器的字体、配色和显示与 Virtuoso 不完全相同。

## 在 Virtuoso 中生成原生 symbol

这条命令只生成 `.il` 脚本。执行它需要你已有可用的 Virtuoso 环境和技术库。

### 1. 确定三个目标值

| 参数 | 如何填写 |
|---|---|
| `--library` | 尚不存在的新专用库名，全大写字母、数字和下划线，例如 `DEMO_CIRCUIT_SYMBOLS` |
| `--lib-path` | **运行 Virtuoso 那台机器上的**绝对目录；目标目录必须尚不存在，父目录须可写 |
| `--tech-library` | 在那个 Virtuoso 进程中可读取的真实技术库名 |

当前生成器采用 Linux 绝对库路径和参考 **DBU=160**。目标技术库必须匹配；其他 DBU 需先适配生成器与坐标，再在专用库验证。不要为了运行示例修改真实 PDK。

### 2. 生成文件

将下面两个占位值换成实际值。命令写成单行，可在 PowerShell 或常见 Linux shell 使用：

```sh
python skills/paper-to-virtuoso/scripts/emit_symbols.py --library DEMO_CIRCUIT_SYMBOLS --lib-path /path/to/isolated/DEMO_CIRCUIT_SYMBOLS --tech-library YOUR_TECH_LIBRARY --out build/reference-symbols.il
```

`SKILL_GENERATED_NOT_EXECUTED` 表示文件生成完成，尚未写入 Cadence。`--out` 是运行 Python 机器上的文件位置，与 `--lib-path` 所指的目标机器目录不同。

### 3. 在专用会话执行

检查生成文件；若 Python 和 Virtuoso 在两台机器，把 `.il` 复制到 Virtuoso 可读的位置。在独立工作目录启动专用 Virtuoso，确认 `cds.lib` 能找到技术库，然后在该专用 CIW 加载文件：

```lisp
load("/path/to/reference-symbols.il")
```

这里使用复制后的实际路径。脚本会创建新库及其中的 18 个 symbol，拒绝覆盖已有库或目标目录。运行成功会打印 `VCS_PASS NATIVE_REFERENCE_SYMBOLS 18`。

从 Library Manager 打开 `DEMO_CIRCUIT_SYMBOLS/CTDSM_OTA_FF/symbol` 等视图，回读接口并检查画面。脚本不创建下层模拟 schematic，也不自动把新库注册到你日常项目的 `cds.lib`；跨进程使用时，需由连接工具或 AI 按[安装规则](../skills/paper-to-virtuoso/references/migration.md)确认映射。

若执行中途失败，保留日志和已创建的专用库，先查失败点。不要把目标库删掉后反复重跑，也不要改用真实工程库名绕过保护。

## 建立一份任务记录

```sh
python skills/paper-to-virtuoso/scripts/new_task.py --project AFE --mode paper --out work/afe
```

`AFE` 是你自定的大写项目缩写。`--mode` 可选：`paper` 论文复现、`design` 按功能搭建工程、`redraw` 整理图、`environment` 迁移环境、`export` 导出。没有论文时把示例中的 `paper` 换成 `design`。Agent 可用 `--brief` 将用户原话写入 `requirements.json` 的 `purpose`，再根据工程和用户确认的条件填写指标。例如：

```sh
python skills/paper-to-virtuoso/scripts/new_task.py --project AFE --mode design --brief "传感器放大器要在 ADC 的采样窗口内建立，实际负载待确认。" --out work/afe-design
```

已确定电路类别时可加 `--family`。例如下面的任务会预填复制倍率、输出顺从范围、电源和温度范围、失配判据、开启时间等待确认问题。具体数值由实际工程及用户需求确定。

```sh
python skills/paper-to-virtuoso/scripts/new_task.py --project ADC_BIAS --mode design --family bias-mirror --brief "给 ADC 复制 8 µA 参考电流。" --out work/adc-bias
```

生成内容：

```text
work/afe/
  TASK.md                 项目索引，按阶段链接规格、工程与证据
  requirements.json       待填写的需求
  acceptance.json         待填写的验收结果
  DESIGN_PLAN.md          paper/design 的阶段、机制、接口和验证记录
  prelayout.json          paper/design 的前仿测试、目标与结果
  optimization-candidates.csv  paper/design 的空候选表，按需使用
  CONNECTION.local.json   本地连接占位信息，不提交凭据
  evidence/               检查证据
  screenshots/            实际画面
  netlists/               原生网表
  simulation/             实际仿真资料
  backup/                 备份
```

`EMPTY_TASK_CREATED` 表示记录目录创建完成。电气修改和仿真字段初始为 `false`，按用户当前请求记录实际范围。`acceptance.json` 带本任务项目前缀和模式，各项初始待验证。继续任务时直接读取已有目录。设计记录按[工程流程](../skills/paper-to-virtuoso/references/paper-reproduction.md)填写，候选表按[优化方法](../skills/paper-to-virtuoso/references/optimization.md)使用。

重新接手时，从 `TASK.md` 的当前进度定位下一步和相关结果。整理成公开案例时，在[按电路找工程](../skills/paper-to-virtuoso/references/case-index.md#按电路找工程)登记案例目录的 `README.md`，公共仓库检查会核对首页链接。

## 核对和比较前仿记录

展开时，模板 `conditions` 中的固定条件会转入 `fixed_conditions`，与扫描轴一起参与覆盖计算和条件摘要。手写计划可直接提供 `fixed_conditions`。旧的展开文件若只剩扫描轴，需从原模板重新展开才能恢复固定条件。以 [LDO 计划](../examples/sky130-ldo/stability-plan.example.json) 为例，把一个测试的参考改为 0.7 V 后，原 0.6 V 要求只覆盖 323/324。

报告用 `status` 保留具体原因，`disposition` 给出 PASS、FAIL、BLOCKED、NOT_RUN 或 NOT_APPLICABLE。只有未运行的诊断项可以用 `role: diagnostic` 和 `not_applicable_reason` 说明为何不适用，例如没有共模环路的单端测试电路。应测硬指标缺数据时保持未运行或阻塞，不能通过豁免变成达标。

若要在 SMIC18 中直接生成原理图、扫器件并运行瞬态，[动态比较器原生入口](../examples/dynamic-comparator/README.md#从空目录复跑)会在仿真前生成快照，测量后调用下列比较工具，并写出可阅读的 `RESULTS.md`。下列命令也可单独核对其他电路的前仿记录。

给任务填写[前仿计划](../skills/paper-to-virtuoso/references/simulation.md#前仿计划与指标记录)。相对于计划文件指定实际 DUT 输入及需要保持一致的测试台、模型、工况和测量程序等参考输入。已有任务可复制[空模板](../skills/paper-to-virtuoso/assets/prelayout-template.json)到自己的任务目录再填写。

```sh
python skills/paper-to-virtuoso/scripts/check_prelayout.py snapshot --plan work/afe/prelayout.json
python skills/paper-to-virtuoso/scripts/check_prelayout.py check --plan work/afe/prelayout.json
python skills/paper-to-virtuoso/scripts/check_prelayout.py compare --plan work/afe/candidate/prelayout.json --baseline work/afe/baseline/prelayout.json
```

| 命令 | 何时运行及如何看结果 |
|---|---|
| `snapshot` | 原生仿真前捕获当前测试定义和声明文件的摘要。将输出的 `context_sha256` 随本次仿真一同保存 |
| `replay` | 对有 `recompute` 且尚无结果的条目直接从保存的原始数据测量。按同一验收定义出 JSON 或 Markdown 报告。[开箱练习](#从原始建立波形生成验收报告) |
| `check` | 写入测值和证据后核对限值。`RECORDED_LIMITS_MET` 表示记录覆盖测试且符合确认的阈值。无结果显示 `NOT_RUN`，输入或条件变更显示 `STALE_RESULT` |
| `compare` | 测试与参考输入一致、实测证据可比时，输出基线、候选和差值。`passing_variants` 列出通过全部已确认限值的版本，可用于按面积等设计要求选型。比较条件不一致时列表为空。`candidate_limits_met` 单独表示候选的结果 |

命令默认输出 JSON。`replay` 与 `check` 可用 `--markdown` 输出阅读版。退出码 `0` 表示快照可用、记录符合限值或两组结果可比较。退出码 `1` 时按报告查看缺证、超限或不可比的原因。实际仿真、网表与原生图面验收在目标工艺和工具中完成。

在 `prelayout.json` 中，正式指标沿用默认设置。用于观察内部节点或用理想替代定位问题时，可将该条测试标记为 `"role": "diagnostic"`。`check` 显示诊断值及证据状态，`compare` 用两份计划中相同的正式指标选型。只有诊断的计划返回 `REVIEW_REQUIRED`。[模式与测试用途](../skills/paper-to-virtuoso/references/simulation.md#模式负载与测试用途)

### 检查控制码和工况是否跑全

需要逐码验收时，可在 `prelayout.json` 顶层加入以下字段。这里要求在 `RXIN` 节点记录四个码和三个工艺角，共 12 种组合。每条正式测试的 `metric` 和 `conditions` 应填写对应的指标、端口、码位和工况。

```json
{
  "required_sweeps": [{
    "metric": "max_gain_error_dB",
    "axes": {"port": ["RXIN"], "code_B1_B0": ["00", "01", "10", "11"], "corner": ["tt", "ss", "ff"]}
  }]
}
```

`snapshot` 可在仿真前发现少列的组合。`check` 返回需要的组合数、正式测试已列的组合数和最多八个缺项示例，并继续核对每一项的原始证据与限值。相同工况重复登记只计一次。只测内部端口或只登记诊断项时，相应的正式组合仍缺失。`compare` 要求两版声明相同的范围并列齐组合。可以给温度等条件填数值，保留前导零的码字用字符串。[可执行案例](../examples/sky130-programmable-gain/README.md)

## 比较重排前后的电气数据

`compare_netlists.py` 支持带 `section=tt` 等选择的外部 include 语句。遇到内嵌 Spectre `library` 或 `section` 定义会停止比较，避免参数在不同工艺角之间移动后仍被判为相同。模型文件内容需单独核对。

先用你的连接工具或原生 SKILL，从修改前后的 OA 数据库导出完整快照，保存为 `work/afe/before.json` 和 `work/afe/after.json`。本仓库的比较器不负责自动采集 OA；字段与示例见[回读格式](../skills/paper-to-virtuoso/references/acceptance.md#电气回读-json)。

```sh
python skills/paper-to-virtuoso/scripts/audit_electrical.py --before work/afe/before.json --after work/afe/after.json --report work/afe/electrical-check.json
```

输出 `supplied_electrical_data_equal: true` 表示提供的数据一致。坐标变化不算电气差异；参数、端子网络、master 或端口方向变化会列入 `differences`。仍需核对 CDF 默认值和原生网表。

从实际 OA 前后分别生成原生 Spectre 网表，再比较：

```sh
python skills/paper-to-virtuoso/scripts/compare_netlists.py --before work/afe/before.scs --after work/afe/after.scs
```

`BYTE_IDENTICAL` 表示两份文件字节相同。`SUPPORTED_STATEMENTS_EQUIVALENT` 表示在支持的语法范围内语句等价。工具保留子电路作用域、端序、语言切换、参数和模型声明顺序。只在同一段内重排简单 Spectre 实例。形如 `net23` 的局部网至少需两个实例的端子位置相符，若在端口、全局声明、保存表达式等处出现就保留原名。外部探针依赖网名时加 `--strict-names`。

差异返回 `1`，不完整或不支持的条件块等返回 `2`。工具不展开模型或 include，行为一致性须单独复测。支持引号外的 `//` 行尾注释和显式 SPICE 模式下空白后的 `$`、`;` 注释。

若本次明确重命名了 cell，创建经审阅的 `work/afe/cell-map.json`：

```json
{"cells": {"OLD_OTA": "AFE_OTA", "OLD_TOP": "AFE_TOP"}}
```

回读和 Spectre 网表比较可加 `--cell-map work/afe/cell-map.json`。回读还支持 `libraries` 映射，网表映射针对 master 名。Spectre PCell 自动编号可用实际前缀 `--pcell-prefix` 比较，保留完整定义和参数。SPICE 比较保留实际名称及参数。

## 检查仓库与工具

```sh
python scripts/check_repo.py
python -m unittest discover -s tests -v
```

第一条预期 `issues: []`；第二条预期测试通过。这些是仓库工具的检查，与你的新电路是否达标分别记录。已有仓库未修改时，使用者通常只需检查一次；详细验证范围见 [VALIDATION.md](VALIDATION.md)。

## 常见问题

| 现象 | 怎么处理 |
|---|---|
| 找不到 `python` | 检查 Python 安装；按实际环境使用 `python3` 或 Windows 的 `py` |
| 找不到 `scripts/…` | 进入包含本仓库 `README.md` 的根目录，再运行命令 |
| AI 读不到 GitHub | 下载仓库，提供 AI 可读取的本地位置 |
| 目标库或目录已存在 | 新建任务使用另一个未占用的库/路径；已有任务先检查已完成内容 |
| 提示 DBU 不匹配 | 当前原生参考要求 160；由 AI 适配并在专用库验证，保留实际技术库设置 |
| `.il` 已生成，Library Manager 中没有新库 | 生成与执行是两步；确认已在专用 Virtuoso 执行、查看日志及该进程库映射 |
| 有 SVG/symbol，但电路没有功能 | 参考生成器只创建 symbol；模拟电路需要按论文和实际 PDK 另行搭建 |
| 比较器通过，仍担心连接 | 核对快照是否包含全部端子/属性，再检查实际 CDF、原生网表和 GUI |
| 下载后仓库哈希检查失败 | 确认文件未被改写；自行修改内容会使发布清单失效，保留差异再排查 |

## 给 schematic 加工程注释

`emit_schematic_notes.py` 从 JSON 生成追加原生文字/注释边框的 SKILL，仅处理现有 schematic，不编辑器件、wire、pin 或 symbol。先适配坐标、条件及数值，备份并在隔离图中加载；同 owner 重复添加会拒绝。完整命令、成功标记与回退见[工程原理图规范](../skills/paper-to-virtuoso/references/engineering-schematic.md#可直接使用的注释模板)。
