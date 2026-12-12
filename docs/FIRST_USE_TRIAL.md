# 第一次用一个 agent 为 ADC 设计电路

可以先开图和复算，再试着改一项规格。想让 agent 从空目录生成工程，把下面的偏置题交给它。第一个入口只需要浏览器和 Python 3，重新生成使用 Linux、Xschem 和 ngspice。 [开图和复算](#先打开一份做好的电路) · [从空目录重新设计](#从空目录重新设计)

## 先打开一份做好的电路

1. 下载并解压 v1 示例，在根目录打开 `index.html`。从两种工艺的测试台找出 `IREF`、`IOUT` 和 `VSS`。[下载 v1 示例](https://github.com/w1213ph/virtuoso-circuit-skills/releases/download/adc-bias-first-use-v1/adc-bias-275ff.zip)
2. 在解压目录运行 `python bias.py`。v1 保存确定性工况。本题返回 `1`；`evidence/RESULTS.md` 中的 GF180 最接近候选在慢角用 40.51 ns 建立，超过 40 ns，可以打开对应波形。
3. 想改规格时，可以在包内 `my-bias.json` 把 `reference_load_fF` 改成 200，再用下面的命令生成新目录。用 `verify` 核对新报告。

```sh
python bias.py run --out work/my-bias-200ff
python bias.py verify --out work/my-bias-200ff
```

## 偏置支路

> 请用 `w1213ph/virtuoso-circuit-skills` 从新目录给 ADC 设计一条偏置支路。把外部 8 µA 参考电流复制到向地拉电流的支路。参考节点接 **275 fF**。输出在 **0.40–1.20 V** 时，电流误差最多 **8%**。输出固定在 **0.80 V** 时，从参考电流达到 99% 起算，输出电流要在 **40 ns** 内进入并保持在稳态值的 **±1%**。请在 SKY130 和 GF180 各做三组确定性工况。本练习还要求固定批次中 **200/200** 个局部失配样本在三个工况同时满足两项指标，再比较合格尺寸的两管栅面积。若样本超限或缺少模型覆盖，给我可编辑的诊断电路、对应波形和下一步改法。请说明哪个节点接 275 fF、怎样打开及复算。

拿到交付后，自己打开两种工艺的测试台，找到 `IREF`、`IOUT` 和 `VSS`。按报告复算至少一项判定，并记下打开的是 Xschem 原生图还是浏览器里的预览。

### 从空目录重新设计

让 agent 在新工作目录检出仓库，记下提交号，再从仓库根目录逐条执行。首次 `run` 会下载锁定版本的模型。`first-use.json` 包含 `min_joint_pass_pct`，本题设为 `100`，对应固定样本的验收要求。用其他通过比例时，在需求文件填入用户确认的数值。每次重新设计使用一个尚不存在的 `--out` 目录，后续 `verify` 和 `open` 使用同一个目录。

```sh
python3 examples/cross-pdk-current-mirror/transfer.py run --optimize --requirements examples/cross-pdk-current-mirror/first-use.json --out work/adc-bias-first-use
python3 examples/cross-pdk-current-mirror/transfer.py verify --out work/adc-bias-first-use
python3 examples/cross-pdk-current-mirror/transfer.py open sky130 bench --out work/adc-bias-first-use
python3 examples/cross-pdk-current-mirror/transfer.py open gf180 bench --out work/adc-bias-first-use
```

`run` 和 `verify` 返回 `0` 表示两种工艺各有候选满足所请求的指标。返回 `1` 表示至少一种工艺没有合格候选，仍可用 `open` 打开诊断图。返回 `2` 时回查输入、工具或证据。打开 `work/adc-bias-first-use/RESULTS.md` 查每个尺寸的联合计数，用 `matching-samples.csv` 找同一编号的 DC 与开启原始数据。想先在文件管理器找到可编辑图，可在 `open` 命令末尾加 `--locate`。[275 fF 联合验证与改法](../examples/cross-pdk-current-mirror/README.md#275-ff-首次试用题的判定范围) · [本地工具与离线模型准备](../examples/cross-pdk-current-mirror/README.md#复跑前面的-250-ff-对照)

先打开两种工艺各自的 `PRE_SIM_BUDGET.md`，看参考端电容占去了多少开启时间。再读 `RESULTS.md` 对照实际建立，找到 GF180 最快尺寸超限的原始波形。需要继续改启动支路时，可沿案例看 SKY130 的改型和扩展 PVT 实测。[仿真前预算](../examples/cross-pdk-current-mirror/README.md#仿真前先写下启动预算) · [扩展 PVT](../examples/cross-pdk-current-mirror/README.md#扩展-pvt-与高电源开启过冲)

### 怎样读三阶段结果

| 从哪里开始 | 报告能说明什么 |
|---|---|
| 已发布的 v1 ZIP | 对照确定性波形，复算通过范围与 GF180 的慢角超限。 |
| 当前源码的 275 fF 尺寸搜索 | SKY130 的三个确定性入围尺寸最高联合通过数为 109/200。要求 100% 时可打开该候选的诊断图。GF180 的七个合法尺寸均未通过确定性筛选。 |
| 后续带启动反馈与限流的 SKY130 改型 | 复查完整充电路径，并在六个指定工况用原 200 颗验证。此处的 200/200 对应另建并复测的电路。 |

需要继续追查结果时，在案例中打开对应阶段。 [逐样本计数与尺寸取舍](../examples/cross-pdk-current-mirror/README.md#同一样本的两项测量) · [后续启动改型与工况](../examples/cross-pdk-current-mirror/STARTUP_PVT.md#降低辅助电源的开启电流)

## 采样驱动器

> 给我的 8 位 ADC 设计一个 SKY130 采样驱动器。量化范围 1 V，输入在 0.85 V 和 1.05 V 间变化，采样电容 1.25 pF。用 85 ns 跟踪，再保持 25 ns，两个方向上采样电容的误差都要在半个 LSB 内。跟踪和保持状态的相位裕度都至少 60°。请比较两组尺寸，给我能打开的电路和波形。如果两组都超限，指出最差的那次测量，说明下一步该检查哪里。

可以从空目录直接生成，也可以先下载 7 位、1 pF 示例，让 agent 用上述新规格重新设计。请在测试台找到采样电容所在的节点，用自己的话说明放大器输出与采样电压的区别，并从原始波形复算至少一项判定。[下载 7 位示例](https://github.com/w1213ph/virtuoso-circuit-skills/releases/download/adc-driver-7bit-v1/adc-driver-7bit.zip) · [提交自定义采样规格](../examples/sky130-adc-driver/README.md)

这道试用题的建立验收覆盖上述两种电平和两个阶跃方向。若要评估整个输入范围或校准后的精度，再分别约定静态扫描范围、残余非线性和动态建立指标。 [指定输入区间内的静态分解与复验](../examples/sky130-adc-driver/README.md#precision)

也可以继续要求 agent 把这份 8 位工程做到达标。记录先改哪一支电流镜、哪次测量促使它再改开关，以及达标后付出的栅面积。若从已经优化好的压缩包开始，请在记录中注明是复核成品还是换了规格重新设计。[优化版与可编辑电路](https://github.com/w1213ph/virtuoso-circuit-skills/releases/download/adc-driver-precision-v1/adc-driver-8bit-optimized.zip)

手上已有达标尺寸时，可以先让 agent 只改采样电容并复测，再与相同新负载下重新定尺寸的方案比较。记录决定下一步的实际工况和波形。[按已有电路修改负载](../examples/sky130-adc-driver/README.md#change-load)

## 尝试独立设计一个稳压器

> 请带我比较仓库里的两种 SKY130 低压差稳压器。输入为 1.50–1.89 V，输出为 1.20 V，负载为 10 µA–1 mA。帮我在测试台找到输出测量点和外部电容，按同一组工况核对原先通过、后来恢复和出现退化的项目，并从输出频谱复算一次噪声。最后告诉我你会选哪个版本，哪条实测结果决定了选择。

先下载并解压包含这道练习的开发分支。已有本地克隆时，使用 `codex/prelayout-voltage-evidence` 分支。进入含有 `examples` 文件夹的仓库根目录，确认能找到 `examples/sky130-ldo/review.py`。[下载练习所在分支 ZIP](https://github.com/w1213ph/virtuoso-circuit-skills/archive/refs/heads/codex/prelayout-voltage-evidence.zip)

用 Python 3 运行下面两条命令。第一条从已有缓冲驱动版出发评估直接驱动版，第二条反过来核对会失去哪些原通过工况。读取退出码 0 和表格后，按 `--json` 列出的工况键在测量归档中定位数值。

```sh
python examples/sky130-ldo/review.py
python examples/sky130-ldo/review.py --baseline direct --json
```

打开父级测试台截图，沿 `VOUT` 找到负载及串联 ESR 的外部电容。环路最差条件可从表格下面的同工况对照定位。完成后记下自己是复核已有结果，还是用开源模型重新仿真。也可以保留原规格，从空目录独立搭建，按同一份记录表交付。[父级测试台截图](../examples/sky130-ldo/direct/TB_LDO.sch.png) · [对照结果与重跑命令](../examples/sky130-ldo/README.md#复跑和复算) · [完整规格与预留验收](LDO_TRIAL.md)

## 用同一入口复算建立时间和相位裕量

若想先熟悉规格和结果的对应关系，可用 225 fF 偏置与 33 nF LDO 的前仿练习。两道题用相同的命令和报告格式，从各自的原始波形复算建立时间。可以在计划副本中收紧时限，核对是哪条工况超限。[前仿复算命令与两份计划](TOOLS.md#从原始建立波形生成验收报告)

再用同一条 `replay` 命令复算环路。先在 LDO 测试台找到反馈和外部负载，再看直驱与缓冲版各自在什么频率交越 0 dB。接着打开采样驱动的测试台，分别复算跟踪和保持。记录你查看的探针、状态、交越频率和通过条件。[命令、实测数据与判定](TOOLS.md#从复数返回比复算相位裕量)

准备换成自己的条件时，先用 `expand` 生成工况计划，核对需要跑多少点，以及温度、电源和负载是否按题设配对。[LDO 工况展开练习](TOOLS.md#从规格生成前仿工况)

已有冻结尺寸时，可以用公开规格直接生成真实测试台并运行。初次复算先看同一 ADC 驱动器的 8 位通过和 10 位超限，确认限值改变后是哪几项没过。 [规格、执行命令与两组证据](../examples/sky130-adc-driver/pipeline-replay/README.md)

## 记录这次试用

完成后，用自己的话留下一份简短的试用记录。以下信息便于下一位使用者或维护者找到具体卡点。

| 要记录的事 | 你实际看到或做了什么 |
|---|---|
| 起点 | 从空目录生成、下载后改规格重跑，还是仅复核已有工程？记录仓库提交或 ZIP 版本、工具版本和相对输出目录。工具准备与设计复算分别记录大约用时。 |
| 从需求到测试台 | 哪些条件需要你确认？在实际测试台的哪个节点读到了负载值？ |
| 打开电路 | 记录所看版本的核心和测试台路径、用 Xschem 原生图还是浏览器预览，并指出实际测量节点。 |
| 工艺与取舍 | W/L 取自哪一行器件表？面积统计了哪些器件？哪条波形决定了取舍？ |
| 独立复核 | 记录你实际使用的复算命令、返回结果，以及能定位到原始数据的路径。 |
| 需要帮助的地方 | 哪一步向维护者求助、得到了什么提示？全程自己完成可填 0 次。 |

完成、求助后完成或中途卡住，都可以在 GitHub 提交一份记录。卡在安装阶段时，写下最后执行的命令和现象即可。表单只需所选公开试用题的信息。参加者可以正常查阅仓库，并与一个 agent 协作。[提交我的试用记录](https://github.com/w1213ph/virtuoso-circuit-skills/issues/new?template=first-use.yml)

维护者按实际参加者去重，分别记录从空目录独立生成、修改已有工程后独立重跑、复核已有结果的人数。每组记录是否需要他人提示、在哪一步卡住。维护者复跑和 CI 另记。[查看已提交的试用记录](https://github.com/w1213ph/virtuoso-circuit-skills/issues?q=is%3Aissue%20in%3Atitle%20%22%E9%A6%96%E6%AC%A1%E8%AF%95%E7%94%A8%22)
