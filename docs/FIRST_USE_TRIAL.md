# 第一次用一个 agent 为 ADC 设计电路

在空目录把仓库链接和下列任意一道题交给一个能读写工程、运行命令的 agent。用 Linux、Python 3、Xschem 和 ngspice 可以本地生成和前仿，也可以在自己的 GitHub fork 提交规格。请记录实际打开的是原生编辑器还是预览图。[项目仓库](https://github.com/w1213ph/virtuoso-circuit-skills)

## 偏置支路

> 我要给 ADC 复制外部 8 µA 参考电流，输出支路向地拉电流。参考节点接 **275 fF**，输出在 **0.40–1.20 V** 时电流误差最多 **8%**。输出固定在 **0.80 V**，参考电流达到 99% 后，希望 **40 ns** 内进入并保持在稳态值的 **±1%**。请分别试 SKY130 和 GF180 的三组示例工况。在每种工艺里，选两管栅面积最小的达标版本；如果都超限，请指出哪次测量说明了原因。给我可以打开的图和可以复算的结果。

**从空目录重新设计**时，让 agent 检出仓库，并在有 Python 3、Xschem 和 ngspice 的 Linux 环境中，从仓库根目录运行下面的命令。首次运行会下载锁定版本的模型。`first-use.json` 对应上面的 275 fF、40 ns 规格。

```sh
python3 examples/cross-pdk-current-mirror/transfer.py run --optimize --requirements examples/cross-pdk-current-mirror/first-use.json --out work/adc-bias-first-use
python3 examples/cross-pdk-current-mirror/transfer.py verify --out work/adc-bias-first-use
python3 examples/cross-pdk-current-mirror/transfer.py open sky130 bench --out work/adc-bias-first-use
python3 examples/cross-pdk-current-mirror/transfer.py open gf180 bench --out work/adc-bias-first-use
```

请逐条执行。`run` 和 `verify` 返回 `0` 时，两种工艺都找到达标尺寸。返回 `1` 时，测量已完成，至少一种工艺在搜索范围内全部超限，仍可打开诊断图和复算。返回 `2` 时，检查命令输出中的输入、工具或证据问题。`open` 自动定位达标或诊断版本，`--locate` 只打印可编辑文件路径。查看 `work/adc-bias-first-use/RESULTS.md`，找到每种工艺的 `IREF` 负载、`IOUT` 测量节点，以及报告链接的最差原始波形。[本地工具与离线模型准备](../examples/cross-pdk-current-mirror/README.md#复跑前面的-250-ff-对照)

**要先看一次交付**，直接下载这道题的 ZIP，解压并用浏览器打开 `index.html`。可以点开实际测试台、最差工况的误差曲线和原始数据。在解压目录运行 `python bias.py` 复算，Windows 也只需 Python 3。冻结示例的 GF180 建立时间超过 40 ns，因此这份包正常复算时返回 `1`。改规格重新建图时，修改包内的 `my-bias.json` 并按页面命令运行。试用记录请注明采用的起点。[下载 275 fF 实测工程](https://github.com/w1213ph/virtuoso-circuit-skills/releases/download/adc-bias-first-use-v1/adc-bias-275ff.zip)

## 采样驱动器

> 给我的 8 位 ADC 设计一个 SKY130 采样驱动器。量化范围 1 V，输入在 0.85 V 和 1.05 V 间变化，采样电容 1.25 pF。用 85 ns 跟踪，再保持 25 ns，两个方向上采样电容的误差都要在半个 LSB 内。跟踪和保持状态的相位裕度都至少 60°。请比较两组尺寸，给我能打开的电路和波形。如果两组都超限，指出最差的那次测量，说明下一步该检查哪里。

可以从空目录直接生成，也可以先下载 7 位、1 pF 示例，让 agent 用上述新规格重新设计。请在测试台找到采样电容所在的节点，用自己的话说明放大器输出与采样电压的区别，并从原始波形复算至少一项判定。[下载 7 位示例](https://github.com/w1213ph/virtuoso-circuit-skills/releases/download/adc-driver-7bit-v1/adc-driver-7bit.zip) · [提交自定义采样规格](../examples/sky130-adc-driver/README.md)

也可以继续要求 agent 把这份 8 位工程做到达标。记录先改哪一支电流镜、哪次测量促使它再改开关，以及达标后付出的栅面积。若从已经优化好的压缩包开始，请在记录中注明是复核成品还是换了规格重新设计。[优化版与可编辑电路](https://github.com/w1213ph/virtuoso-circuit-skills/releases/download/adc-driver-precision-v1/adc-driver-8bit-optimized.zip)

## 尝试独立设计一个稳压器

如果要检验 agent 在陌生拓扑上的能力，可以从空目录尝试公开的 SKY130 LDO 开发题。题目给出输入、负载、外部电容和验收条件，可用来比较不同拓扑，并练习复算启动、环路和器件余量。公开开发题和独立保管的预留验收采用同一份记录口径。[LDO 题目与预留验收流程](LDO_TRIAL.md)

## 记录这次试用

完成后，用自己的话留下一份简短的试用记录。以下信息便于下一位使用者或维护者找到具体卡点。

| 要记录的事 | 你实际看到或做了什么 |
|---|---|
| 起点 | 从空目录生成、下载后改规格重跑，还是仅复核已有工程？记录仓库提交、已装工具和大约用时。 |
| 从需求到测试台 | 哪些条件需要你确认？在实际测试台的哪个节点读到了负载值？ |
| 打开电路 | 打开了哪个版本的核心和父级？指出输入、输出以及实际测量节点。 |
| 工艺与取舍 | W/L 取自哪一行器件表？面积统计了哪些器件？哪条波形决定了取舍？ |
| 独立复核 | 记录你实际使用的复算命令、返回结果，以及能定位到原始数据的路径。 |
| 需要帮助的地方 | 哪一步向维护者求助、得到了什么提示？全程自己完成可填 0 次。 |

完成、求助后完成或中途卡住，都可以在 GitHub 提交一份记录。卡在安装阶段时，写下最后执行的命令和现象即可。表单只需所选公开试用题的信息。参加者可以正常查阅仓库，并与一个 agent 协作。[提交我的试用记录](https://github.com/w1213ph/virtuoso-circuit-skills/issues/new?template=first-use.yml)

维护者按实际参加者去重，分别记录从空目录独立生成、修改已有工程后独立重跑、复核已有结果的人数。每组记录是否需要他人提示、在哪一步卡住。维护者复跑和 CI 另记。[查看已提交的试用记录](https://github.com/w1213ph/virtuoso-circuit-skills/issues?q=is%3Aissue%20in%3Atitle%20%22%E9%A6%96%E6%AC%A1%E8%AF%95%E7%94%A8%22)
