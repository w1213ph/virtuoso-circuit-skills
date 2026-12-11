"""Create a task record for work in a new directory."""

import argparse
import json
import os
import re
from pathlib import Path


ASSETS = Path(__file__).resolve().parents[1] / "assets"
DESIGN_MODES = {"paper", "design"}
CIRCUIT_QUESTIONS = {
    "bias-mirror": (
        "参考电流、复制倍率、吸电流/源电流方向和输出顺从电压范围是多少？",
        "电流误差上限是多少？用最大误差、几倍标准差还是样本联合通过率验收局部失配？",
        "实际直流电源、温度和需要覆盖的工艺角是什么？参考电流源的输出阻抗是多少？",
        "参考端和输出端各接什么负载？开启的计时起点、稳定带和时限是多少？",
        "是否规定电源抑制、噪声、功耗或器件占地上限？测量频带是多少？",
    ),
    "ota": (
        "实际电源和工况范围是多少？输入、输出共模与最大差分摆幅是多少？",
        "每个输出接什么负载，是否有采样开关或前后级阻抗？",
        "要满足哪些增益、差模/共模稳定性、双向建立、带内噪声和功耗指标？",
    ),
    "comparator": (
        "输入共模、最小可判差分、供电、负载和时钟条件是什么？",
        "延迟从哪一沿起算？输入失调、反冲、亚稳和每次判决能量怎样验收？",
    ),
    "sampling-switch": (
        "实际源阻抗、输入范围、采样负载及保持窗口是什么？",
        "怎样验收导通误差、失真、电荷注入和器件瞬态端压？",
    ),
    "adc-driver": (
        "量化范围、输入范围和实际最坏步幅是多少？跟踪、保持与采样时刻如何定义？",
        "采样电容、并联输出负载与前级源阻抗是多少？",
        "静态失调、增益误差、全范围线性和动态建立各允许多少？允许什么校准？",
    ),
    "ldo": (
        "输入范围、输出目标、负载范围、外部电容与 ESR 是多少？",
        "启动、负载阶跃、环路、静态电流、PSRR 和噪声各有哪些工况与限值？",
    ),
    "programmable-gain": (
        "各配置码的目标增益和有效的码序是什么？实际信号源及后级负载是什么？",
        "对全码范围、切码建立、噪声和功耗怎样验收？",
    ),
}


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def brief_text(value):
    # Older Linux EDA hosts may decode UTF-8 command-line bytes using the C locale.
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        try:
            value = os.fsencode(value).decode("utf-8")
        except UnicodeError as exc:
            raise argparse.ArgumentTypeError("Pass the task description as UTF-8 text") from exc
    if not value.strip():
        raise argparse.ArgumentTypeError("Provide a nonempty task description")
    return value


def task_index(project, mode, family):
    lines = [f"# {project}", "", f"任务类型 `{mode}`。先读项目规格，再按当前步骤打开下一级资料。"]
    if family is not None:
        lines.extend(["", f"电路类别 `{family}`。规格里的问题供逐项确认。"])
    lines.extend(["", "## 当前进度", "", "当前阶段为任务确认。接续工程时，在这里记录已完成的阶段、下一步和对应证据入口。"])
    lines.extend(["", "## 规格与工程", "", "- [需求、待确认项和目标库](requirements.json)"])
    if mode in DESIGN_MODES:
        lines.extend(["- [设计计划与阶段交付](DESIGN_PLAN.md)",
                      "- [优化候选表](optimization-candidates.csv)"])
    lines.extend(["", "工程生成后在这里补充实际库、cell、view 或工程打开命令。",
                  "", "## 验证与证据", "", "- [验收状态与证据记录](acceptance.json)"])
    if mode in DESIGN_MODES:
        lines.append("- [前仿工况、目标与结果](prelayout.json)")
    lines.extend(["- [只读回读与验收附件](evidence/)", "- [原生图面](screenshots/)",
                  "- [原生网表](netlists/)", "- [仿真运行目录](simulation/)",
                  "- [回退所需备份](backup/)"])
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True)
    parser.add_argument(
        "--mode", choices=["paper", "design", "redraw", "environment", "export"], required=True
    )
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--family", choices=sorted(CIRCUIT_QUESTIONS),
                        help="Prefill design questions for the selected circuit family")
    parser.add_argument("--brief", type=brief_text, help="Original task description to retain as the purpose in requirements.json")
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Z][A-Z0-9_]*", args.project):
        parser.error("Project prefix must use uppercase letters, digits and underscores")

    acceptance = json.loads((ASSETS / "acceptance-template.json").read_text(encoding="utf-8"))
    acceptance.update(task=args.project, mode=args.mode)
    templates = {}
    if args.mode in DESIGN_MODES:
        templates = {
            "DESIGN_PLAN.md": "paper-reproduction-template.md",
            "prelayout.json": "prelayout-template.json",
            "optimization-candidates.csv": "optimization-candidates.csv",
        }
    template_data = {name: (ASSETS / source).read_bytes() for name, source in templates.items()}

    try:
        args.out.mkdir(parents=True)
    except FileExistsError:
        parser.error("Task directory already exists; inspect existing work first")

    for name in ["evidence", "screenshots", "netlists", "simulation", "backup"]:
        (args.out / name).mkdir()

    requirements = {
        "project": args.project,
        "mode": args.mode,
        "purpose": args.brief,
        "interfaces": [],
        "paper": None,
        "figure_numbers": [],
        "pdk_library": None,
        "process_version": None,
        "supply_v": None,
        "bandwidth_definition": None,
        "goals": [],
        "assumptions": [],
        "open_questions": list(CIRCUIT_QUESTIONS.get(args.family, ())) if args.mode in DESIGN_MODES else [],
        "source_library": None,
        "target_library": args.project + "_DESIGN",
        "electrical_changes_authorized": False,
        "new_simulations_authorized": False,
    }
    if args.family is not None:
        requirements["circuit_family"] = args.family
    write_json(args.out / "requirements.json", requirements)
    write_json(args.out / "acceptance.json", acceptance)
    for name, data in template_data.items():
        (args.out / name).write_bytes(data)
    write_json(
        args.out / "CONNECTION.local.json",
        {
            "connection_tool": "PROVIDE_LOCALLY",
            "workspace": "PROVIDE_LOCALLY",
            "credentials": "USE_LOCAL_CREDENTIAL_PROVIDER",
        },
    )
    (args.out / "TASK.md").write_text(task_index(args.project, args.mode, args.family), encoding="utf-8")
    print("EMPTY_TASK_CREATED", args.out, "No Cadence operation or simulation was run.")


if __name__ == "__main__":
    main()
