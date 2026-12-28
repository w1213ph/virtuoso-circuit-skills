# Can an agent handle an unfamiliar circuit?

[Home](../README.md) · [Inspect the circuit evidence](VALIDATION.en.md) · [Run the drawing controls](#offline-drawing-controls) · [中文说明](#中文说明)

## SC-10 · what changed across two open processes?

Four fresh contexts designed inverting Schmitt triggers on SKY130 and GF180. Plain, full project, text only and tools with examples each passed 6/6 independent simulations. The full project traded more gate area for lower hold current than plain. [Inspect eight designs, first attempts, failures and the two controls](../examples/cross-pdk-schmitt/README.md). A shared renderer drew the circuits after submission.

## Agent comparison

**A** is a base agent with the same EDA connection and simulators as **C**, the same agent with the full repository at a pinned commit. The labels follow the existing [LDO protocol](LDO_TRIAL.md#预留题怎样执行). Each empty cell means **NOT RUN**. Once tested, report passed / attempted, blocked runs, intervention counts for A and C separately, and a link to the evidence.

| Held-out task | Evidence required from each run | A | C | Human interventions A / C | Run record |
|---|---|---|---|---|---|
| Current mirror under a new load | Compliance sweep, worst current error, settling from the specified trigger, actual parent load | | | | |
| Two-stage OTA with a new brief | Gain, both loops when applicable, noise, power, two-way settling, size and headroom | | | | |
| Dynamic comparator optimization | Delay and decision accuracy across input, clock and load conditions, reset and kickback | | | | |
| Unseen SAR paper | Map the paper to devices, reproduce the switching sequence and report matched measurements and deviations | | | | |
| Unknown circuit fault | Locate the cause, predict a discriminating test, correct a copy and rerun identical conditions plus a hidden control | | | | |
| Transfer to a different PDK | Recharacterize devices, preserve the interface and load, compare against copied dimensions | | | | |
| Unfamiliar schematic | Preserve nets, effective parameters and pin order. Review the core, functional symbol and real parent at normal zoom | | | | |

### Run one fair pair

1. **Freeze the problem.** An evaluator who did not develop the case selects an unused brief, paper or faulty circuit. Record the source, hard limits, test conditions, hidden cases, scoring script, allowed clarifications and hashes before starting. Screen for overlap with public examples. If the circuit was used for development, label it practice.
2. **Match access.** Give A and C identical user files, PDK, simulator, bridge or shell, machine limits, model build, reasoning setting, wall time, token and simulation budgets. Start separate empty workspaces with no shared history. Expose repository guidance and helper scripts only to C. Randomize run order and predeclare repetitions. For another model or process, start a separate comparison.
3. **Record help.** Count each post-start human message that adds a design hint, supplies a missing decision or corrects a step. Count each manual circuit or testbench edit as a separate intervention. Log access approvals and environment repairs separately. Apply the same clarification policy to both runs.
4. **Freeze the two submissions.** Independently open the native parent, export netlists and recompute metrics from the raw results. For drawing tasks, hide the arm labels and ask a reviewer to trace signal, bias and feedback paths and locate sources and loads. Keep the viewer scale and visible annotations equal. Record specific ambiguities and wiring errors.
5. **Show the denominator.** Publish each attempt including failures and timeouts. Use PASS only when all required checks pass. A missed limit or exhausted budget is FAIL. A missing dependency or unverifiable submission is BLOCKED. Keep blocked runs visible and report both totals. Never count an unattempted task as a success or failure.

For a held-out diagnosis, use an independently sourced circuit with no matching worked example. Give both arms the same failing specification, editable circuit and testbench. Include an untouched control in the evaluator's private tests. Require a prediction **before** the edit and a result **after** it.

Record each attempt with this header. Keep credentials, proprietary PDK files and private designs out of the public record.

```csv
task_id,brief_hash,arm,attempt,model_build,reasoning,repo_commit,pdk_revision,eda_versions,access,budget,elapsed_s,tool_calls,sim_conditions,human_interventions,environment_repairs,status,failed_limit,evidence_url
```

## Offline drawing controls

These results measure a **drawing tool on four known families**. No AI model, Virtuoso session or simulator participates. The benchmark was added after v1.0. Use [the main branch](https://github.com/w1213ph/virtuoso-circuit-skills/tree/main) and run from the repository root with Python 3.9+.

```sh
python scripts/benchmark_drawing.py
python scripts/benchmark_drawing.py --json
```

| Source circuit | Valid plans after renaming and shuffling | Changed polarity reported correctly | Single-terminal substitutions accepted |
|---|---:|---:|---:|
| [Miller OTA](../examples/smic18-mos-stages/miller-n.json) | 8/8 | 8/8 | 0/240 |
| [Folded cascode](../examples/smic18-mos-stages/folded-n.json) | 8/8 | 8/8 | 0/616 |
| [Gilbert mixer](../examples/smic18-mos-stages/gilbert-n.json) | 8/8 | 8/8 | 0/396 |
| [Self-starting bias](../examples/smic18-mos-stages/self-bias.json) | 8/8 | No input pair | 0/252 |

The [runner](../scripts/benchmark_drawing.py) uses seeds 0–7 to rename every net and instance, shuffle ports and devices, and update the bench references. It compares the planned terminals with the transformed input, checks symbol pins and the parent connections, and checks the intended polarity against the original interface.

**Why keep a polarity test?** Swap the amplifier input gates or the mixer LO gates while keeping the external stimulus order fixed. The circuit remains drawable. The noninverting input changes from INP to INN, or the mixer output order changes from IFP − IFN to IFN − IFP. Correct recognition must report that change. The [regression tests](../tests/test_drawing_benchmark.py) include a deliberately ineffective swap to check that the test can fail.

For seed 0 only, redirect each device terminal, including body and passive terminals, to every other existing net one at a time. The Miller OTA has 30 terminals and nine nets, giving 30 × 8 = 240 substitutions. None of the 1,504 modified tables produced a plan. The compiler can reject out-of-family inputs as well as wiring errors. This result cannot establish the fault location, the quality of a repair, electrical performance, visual quality or behavior on a new topology.

## 中文说明

[双工艺设计盲测](../examples/cross-pdk-schmitt/README.md#中文复盘)比较原始、完整、仅文字和工具四种条件。

离线绘图实验覆盖四类已知电路。32 组改名乱序保持端子与父级连接，24 组换向正确识别极性，1,504 种单端改接均未生成方案。拒绝生成可能源于超出支持范围，不能据此推断 Agent 能定位或修复未知故障。新拓扑能力、原生图面质量与真实电气性能需要分别验收。
