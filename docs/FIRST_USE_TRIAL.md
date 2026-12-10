# 第一次用一个 agent 为 ADC 设计电路

第一次试用可以从下面的偏置支路开始。把整段需求复制给一个能读写文件、运行命令的 agent。准备好 Linux、Python 3、Xschem 和 ngspice 后即可生成和前仿。想先看一次可打开的交付，可以下载同一题的示例包。[项目仓库](https://github.com/w1213ph/virtuoso-circuit-skills) · [下载示例](#先打开一份做好的电路)

## 偏置支路

> 请用 `w1213ph/virtuoso-circuit-skills` 从新目录给 ADC 设计一条偏置支路。把外部 8 µA 参考电流复制到向地拉电流的支路。参考节点接 **275 fF**。输出在 **0.40–1.20 V** 时，电流误差最多 **8%**。输出固定在 **0.80 V** 时，从参考电流达到 99% 起算，输出电流要在 **40 ns** 内进入并保持在稳态值的 **±1%**。请分别试 SKY130 和 GF180 的三组示例工况，选各自搜索范围内两管栅面积最小的达标版本。一个工艺全部超限时，保留诊断版并指出决定结论的那条波形。交付可编辑的核心和测试台，告诉我如何打开、哪个节点接 275 fF，以及怎样从原始数据复算结果。

拿到交付后，自己打开两种工艺的测试台，找到 `IREF`、`IOUT` 和 `VSS`。按报告复算至少一项判定，并记下打开的是 Xschem 原生图还是浏览器里的预览。

### 从空目录重新设计

让 agent 在新工作目录检出仓库，记下提交号，再从仓库根目录逐条执行。首次 `run` 会下载锁定版本的模型。`first-use.json` 对应上面的 275 fF、40 ns 规格。每次重新设计使用一个尚不存在的 `--out` 目录，后续 `verify` 和 `open` 使用同一个目录。

```sh
python3 examples/cross-pdk-current-mirror/transfer.py run --optimize --requirements examples/cross-pdk-current-mirror/first-use.json --out work/adc-bias-first-use
python3 examples/cross-pdk-current-mirror/transfer.py verify --out work/adc-bias-first-use
python3 examples/cross-pdk-current-mirror/transfer.py open sky130 bench --out work/adc-bias-first-use
python3 examples/cross-pdk-current-mirror/transfer.py open gf180 bench --out work/adc-bias-first-use
```

`run` 和 `verify` 返回 `0` 时，两种工艺都找到通过确定性工况的尺寸。返回 `1` 时，测量已完成，至少一种工艺在搜索范围内全部超限，可以继续打开诊断图。返回 `2` 时，看命令输出中的输入、工具或证据问题。用 `work/adc-bias-first-use/RESULTS.md` 找到测量指标、限制工况以及要复算的原始数据。当前工具另对 SKY130 达到确定性规格的候选做局部失配直流检查，并记录 GF180 的统计证据状态。检查报告会分别说明确定性筛选和失配结果。[本地工具与离线模型准备](../examples/cross-pdk-current-mirror/README.md#复跑前面的-250-ff-对照)

### 先打开一份做好的电路

下载这道题的 ZIP，解压并用浏览器打开 `index.html`。可以查看测试台预览、最差工况的误差曲线和原始数据。在解压目录运行 `python bias.py` 复算，Windows 也只需 Python 3。包中 GF180 的建立时间超过 40 ns，因此复算返回 `1`。改规格重新建图时，修改包内的 `my-bias.json` 并按页面命令运行。[下载 275 fF 实测工程](https://github.com/w1213ph/virtuoso-circuit-skills/releases/download/adc-bias-first-use-v1/adc-bias-275ff.zip)

下载包里 SKY130 的“达标”对应三组确定性工况下的电流误差和开启时间。用于精密偏置时，还要按目标工艺评估局部失配、偏斜工艺角和实际参考源。

## 采样驱动器

> 给我的 8 位 ADC 设计一个 SKY130 采样驱动器。量化范围 1 V，输入在 0.85 V 和 1.05 V 间变化，采样电容 1.25 pF。用 85 ns 跟踪，再保持 25 ns，两个方向上采样电容的误差都要在半个 LSB 内。跟踪和保持状态的相位裕度都至少 60°。请比较两组尺寸，给我能打开的电路和波形。如果两组都超限，指出最差的那次测量，说明下一步该检查哪里。

可以从空目录直接生成，也可以先下载 7 位、1 pF 示例，让 agent 用上述新规格重新设计。请在测试台找到采样电容所在的节点，用自己的话说明放大器输出与采样电压的区别，并从原始波形复算至少一项判定。[下载 7 位示例](https://github.com/w1213ph/virtuoso-circuit-skills/releases/download/adc-driver-7bit-v1/adc-driver-7bit.zip) · [提交自定义采样规格](../examples/sky130-adc-driver/README.md)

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
