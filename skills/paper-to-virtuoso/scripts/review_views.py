"""Capture saved Virtuoso views read-only and build a self-contained review page."""
import argparse
import base64
import json
from pathlib import Path, PurePosixPath
import secrets
import struct
import zlib

from audit_schematic_geometry import audit
from emit_audit_skill import SKILL, emit, skill_string as q
from symbol_spacing import by_name


def split_target(value, count):
    parts = value.split("/")
    if len(parts) != count or not all(p.strip() == p and p for p in parts):
        raise ValueError("Use LIB/CELL and PARENT_LIB/PARENT_CELL/INSTANCE")
    for p in parts:
        q(p)
    return parts


def roles(target):
    return ["core"] + (["detail"] if target["detail"] else []) + ["symbol", "placed", "parent"]


def capture(target, directory):
    """One file to load in a separate graphical session with saved views available."""
    lib, cell = target["core"]
    host, parent, instance = target["parent"]
    # Some PDKs suppress small CDF labels at fit zoom. Enlarge the live
    # review window as well as its export so the renderer draws those labels.
    extent, width = ("2940:1860", 2960) if target.get("large") else ("1560:960", 1580)
    lines = [SKILL, f'''
procedure(vcsReviewPicture(w box path zoom)
  w->drawGridOn=nil
  hiResizeWindow(w list(0:0 {extent}))
  hiZoomIn(w box)
  hiZoomRelativeScale(w zoom)
  hiExportImage(?fileName path ?window w ?width {width} ?fileType "png")
  unless(isFile(path) error("No image at %s" path))
)
procedure(vcsReviewInstance(cv key)
  let((hits)
    hits=setof(inst cv~>instances equal(inst~>name key))
    unless(length(hits)==1 error("Expected one instance named %s" key))
    car(hits)))
procedure(vcsReadViews() let((w inst out)
''']
    params = target.get("cdf", [])
    files = [key+".png" for key in roles(target)] + ["core.json", "symbol.json", "parent.json", "READY"]
    if params:
        files.extend(["core-cdf.json", "parent-cdf.json"])
        lines.insert(1, r'''
procedure(vcsViewParams(cv path keys)
 let((f data parm outer inner)
  f=outfile(path)
  unless(f error("Cannot create parameter output"))
  fprintf(f "{") outer=""
  foreach(inst cv~>instances
   unless(equal(inst~>libName "basic")
    data=cdfGetInstCDF(inst)
    fprintf(f "%s%s:{" outer vcsAuditJson(inst~>name)) outer="," inner=""
    when(data
     foreach(k keys
      parm=cdfFindParamByName(data k)
      when(parm
       fprintf(f "%s%s:%s" inner vcsAuditJson(k) vcsAuditJson(parm~>value))
       inner=",")))
    fprintf(f "}")))
  fprintf(f "}\n") close(f) t))
''')
    extra = target.get("neighbors", [])
    files.extend("neighbor-{}.json".format(i) for i in range(len(extra)))
    for file in files:
        lines.append('when(isFile({}) error("Choose a fresh capture folder"))'.format(q(str(directory/file))))
    for i, (other, part) in enumerate(extra):
        filename = directory/("neighbor-{}.json".format(i))
        lines.append(emit(other, part, "symbol", filename, True)[len(SKILL):])
    for key, library, name, view in (("core", lib, cell, "schematic"), ("symbol", lib, cell, "symbol"),
                                     ("parent", host, parent, "schematic")):
        lines.append(emit(library, name, view, directory/(key+".json"), True)[len(SKILL):])
        lines.append('w=geOpen(?lib {} ?cell {} ?view {} ?mode "r")'.format(q(library), q(name), q(view)))
        lines.append('unless(w error("Missing graphical view"))')
        lines.append("vcsReviewPicture(w w~>cellView~>bBox {} .92)".format(q(str(directory/(key+".png")))))
        if params and key != "symbol":
            cdf_file = q(str(directory/(key+"-cdf.json")))
            lines.append("vcsViewParams(w~>cellView {} list({}))".format(cdf_file, " ".join(q(k) for k in params)))
        if key == "parent" or (key == "core" and target["detail"]):
            focus = key == "core"
            filename = directory/("detail.png" if focus else "placed.png")
            lines.append("inst=vcsReviewInstance(w~>cellView {})".format(q(target["detail"] if focus else instance)))
            if not focus:
                lines.append('unless(equal(inst~>libName {}) && equal(inst~>cellName {}) && '
                             'equal(inst~>viewName "symbol") error("Parent does not use this symbol"))'
                             .format(q(lib), q(cell)))
            lines.append("vcsReviewPicture(w inst~>bBox {} {})".format(q(str(filename)), ".33" if focus else ".56"))
        lines.append("hiCloseWindow(w)")
    lines.append('out=outfile({}) unless(out error("Cannot complete capture"))'.format(q(str(directory/"READY"))))
    lines.append('fprintf(out "%s\\n" {}) close(out)'.format(q(target["token"])))
    lines.append('printf("VCS_REVIEW_CAPTURED\\n") t))\nvcsReadViews()\n')
    return "\n".join(lines)


def prepare(folder, core, parent, detail, neighbors=(), cdf=(), large=False, cad_dir=None):
    target = dict(core=split_target(core, 2), parent=split_target(parent, 3),
                  detail=detail, token=secrets.token_hex(12))
    if detail is not None:
        q(detail)
    target["cdf"] = list(cdf)
    if large:
        target["large"] = True
    if any(not k.strip() or k.strip() != k for k in cdf):
        raise ValueError("Expected a nonempty CDF key without surrounding spaces")
    if len(set(cdf)) != len(cdf):
        raise ValueError("Each CDF key is needed only once")
    target["neighbors"] = [split_target(s, 2) for s in neighbors]
    masters = [tuple(k) for k in [target["core"]]+target["neighbors"]]
    if len(set(masters)) != len(masters):
        raise ValueError("Each master is needed only once")
    directory = folder.resolve()
    if cad_dir is not None:
        raw = str(cad_dir)
        directory = PurePosixPath(raw)
        if (not raw.startswith("/") or raw.startswith("//") or "\\" in raw
                or ".." in directory.parts or directory == PurePosixPath("/")):
            raise ValueError("Choose a new absolute POSIX capture directory on the CAD host")
    elif directory.drive:
        print("Local Windows paths selected. Use --cad-dir /absolute/directory for a Linux CAD host.")
    source = capture(target, directory)
    folder.mkdir(parents=True, exist_ok=False)
    (folder/"target.json").write_text(json.dumps(target, indent=2)+"\n", encoding="utf-8")
    (folder/"capture.il").write_text(source, encoding="utf-8")
    print("Load capture.il in a separate graphical Virtuoso session using the project's cds.lib.")
    print("No views have been read yet.")


def png_url(path):
    """Reject incomplete screenshots before embedding them in the offline file."""
    data = path.read_bytes()
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("Expected a native PNG at "+path.name)
    pos, seen = 8, []
    while pos+12 <= len(data):
        size, kind = struct.unpack_from(">I4s", data, pos)
        end = pos+8+size
        if end+4 > len(data) or zlib.crc32(data[pos+4:end]) != struct.unpack_from(">I", data, end)[0]:
            raise ValueError("Damaged PNG chunk in "+path.name)
        seen.append(kind)
        pos = end+4
        if kind == b"IEND":
            break
    if not seen or seen[0] != b"IHDR" or b"IDAT" not in seen or seen[-1] != b"IEND" or pos != len(data):
        raise ValueError("Incomplete PNG at "+path.name)
    return "data:image/png;base64,"+base64.b64encode(data).decode("ascii")


FIELDS = ("w", "l", "fw", "fingers", "nf", "m", "r", "c", "vdc", "idc", "vo", "va", "freq")


def inventory(view, fields=FIELDS, effective=None):
    """Compare only the named cell, terminal nets and visible parameter strings."""
    result = {}
    instances = {k: v for k, v in by_name(view["instances"]).items() if v.get("lib") != "basic"}
    if effective is not None and set(instances) != set(effective):
        raise ValueError("Captured instance list and CDF differ")
    for name, inst in sorted(instances.items()):
        nets = {t: p["net"] for t, p in sorted(by_name(inst["terms"]).items())}
        props = ({k: val for k, _, val in inst.get("props", [])} if effective is None else effective[name])
        if not isinstance(props, dict) or (effective is not None and not set(props) <= set(fields)):
            raise ValueError("Inconsistent CDF fields at "+name)
        result[name] = dict(master=inst.get("lib", "")+"/"+inst["cell"], nets=nets,
                            params={k: props[k] for k in fields if k in props})
    return result


def changed(old, new):
    """Return the actual changed fields, excluding presentation-only edits."""
    changes = []
    for scope in ("core", "parent"):
        left = old["parts"][scope]
        right = new["parts"][scope]
        for name in sorted(set(left)|set(right)):
            a, b = left.get(name), right.get(name)
            if a is None or b is None:
                changes.append([scope, name, "器件", (a or {}).get("master"), (b or {}).get("master")])
                continue
            if a["master"] != b["master"]:
                changes.append([scope, name, "器件", a["master"], b["master"]])
            for key, label in (("params", "参数 "), ("nets", "端子 ")):
                for attr in sorted(set(a[key])|set(b[key])):
                    if attr not in a[key] or attr not in b[key] or a[key][attr] != b[key][attr]:
                        before = a[key].get(attr, "无此项")
                        after = b[key].get(attr, "无此项")
                        changes.append([scope, name, label+attr, before, after])
    return changes


def loaded(folder):
    def read(role):
        return json.loads((folder/(role+".json")).read_text(encoding="utf-8"))

    target = read("target")
    if not target["token"] or (folder/"READY").read_text(encoding="utf-8").strip() != target["token"]:
        raise ValueError("Incomplete capture or mismatched run")
    core, symbol, parent = (read(name) for name in ("core", "symbol", "parent"))
    lib, name = target["core"]
    host, outer, instance = target["parent"]
    for view, a, b, v in ((core, lib, name, "schematic"), (symbol, lib, name, "symbol"),
                          (parent, host, outer, "schematic")):
        if [view["library"], view["cell"], view["view"]] != [a, b, v] or not view["shapes"]:
            raise ValueError("Check captured identity or geometry at "+b+"/"+v)
    placed = by_name(parent["instances"])[instance]
    if (placed["lib"], placed["cell"]) != (lib, name):
        raise ValueError("Parent instance master differs from selected symbol")
    child = by_name(core["ports"])
    pins = by_name(symbol["ports"])
    terms = by_name(placed["terms"])
    if {k: t["direction"] for k, t in child.items()} != {k: t["direction"] for k, t in pins.items()}:
        raise ValueError("Core and symbol pin names or directions differ")
    summary = []
    symbols = [symbol]
    for i, master in enumerate(target.get("neighbors", [])):
        neighbor = read("neighbor-{}".format(i))
        if [neighbor["library"], neighbor["cell"]] != master:
            raise ValueError("Unexpected neighbor snapshot")
        symbols.append(neighbor)
    for data, opts in ((core, {}), (parent, {"symbols": symbols})):
        result = audit(data, readability=True, **opts)
        summary.append(dict(wires=result["checked_segments"], issues=result["issues"],
                            inspect=result["readability"]["inspect"]))
    mapping = [dict(name=key, direction=p["direction"], net=terms[key]["net"],
                    position=terms[key]["xy"]) for key, p in pins.items()]
    cdf = target.get("cdf", [])
    parts = {}
    for role, view in (("core", core), ("parent", parent)):
        effective = read(role+"-cdf") if cdf else None
        if cdf and not isinstance(effective, dict):
            raise ValueError("Missing effective CDF for "+role)
        parts[role] = inventory(view, cdf or FIELDS, effective)
    focus = None
    if target["detail"]:
        inst = by_name(core["instances"])[target["detail"]]
        props = parts["core"][inst["name"]]["params"]
        focus = dict(cell=inst["cell"], name=inst["name"], orient=inst["orient"],
                     terms=[[row["name"], row["net"]] for row in inst["terms"]],
                     params=[[k, v] for k, v in props.items()])
    return dict(cdf=cdf, parts=parts, core=target["core"], parent=target["parent"], focus=focus, pins=mapping,
                orientation=placed["orient"], geometry=summary,
                symbols=[s["library"]+"/"+s["cell"] for s in symbols],
                images={key: png_url(folder/(key+".png")) for key in roles(target)})


def comparison(after, before=None, title=None):
    current = loaded(after)
    views = [current]
    if before:
        old = loaded(before)
        if (old["core"][1] != current["core"][1] or old["parent"][1:] != current["parent"][1:]
                or (old["focus"] or {}).get("name") != (current["focus"] or {}).get("name")):
            raise ValueError("Compare the same core, parent cell, parent instance and detail")
        if set(old["cdf"]) != set(current["cdf"]):
            raise ValueError("Compare captures with the same CDF keys")
        views.insert(0, old)
    return dict(title=title or current["core"][1], views=views,
                changes=changed(views[0], current) if before else [])


def write_page(data, out):
    raw = json.dumps(data, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
    template = Path(__file__).with_name("view_reader.html").read_text(encoding="utf-8")
    html = template.replace("VCS_VIEW_PAYLOAD", raw.replace("<", r"\u003c"))
    with out.open("x", encoding="utf-8") as output:
        output.write(html)
    print("Offline review written. Check labels and wiring in the actual parent.", out.name)


def page(after, before, title, out):
    write_page(comparison(after, before, title), out)


def book(index, out):
    """Bundle named captures without reading arbitrary HTML or following external URLs."""
    entries = json.loads(index.read_text(encoding="utf-8"))
    if not isinstance(entries, list) or not entries:
        raise ValueError("Expected a nonempty list of captures")
    cases = []
    names = set()
    for i, item in enumerate(entries, 1):
        if (not isinstance(item, dict) or not {"title", "after"} <= set(item)
                or set(item) - {"title", "after", "before", "guide", "start", "labels"}
                or any(not isinstance(v, str) or not v.strip() for k, v in item.items() if k != "labels")):
            raise ValueError("Expected title, after and optional before, guide, start or labels at entry "+str(i))
        name = item["title"].strip()
        if name in names:
            raise ValueError("Repeated title at entry "+str(i))
        names.add(name)
        before = index.parent/item["before"] if "before" in item else None
        case = comparison(index.parent/item["after"], before, name)
        start = item.get("start", "core")
        if start not in case["views"][-1]["images"]:
            raise ValueError("Missing starting view for "+name)
        labels = item.get("labels")
        if "labels" in item:
            if (not before or not isinstance(labels, list) or len(labels) != 2
                    or any(not isinstance(x, str) or not x.strip() for x in labels)
                    or labels[0].strip() == labels[1].strip()):
                raise ValueError("Use two distinct labels for a pair of captures")
            case["labels"] = labels
        case.update(guide=item.get("guide", ""), start=start)
        cases.append(case)
    write_page({"cases": cases}, out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action")
    pre = commands.add_parser("prepare", help="Write read-only graphical SKILL in a new folder")
    pre.add_argument("--core", required=True, metavar="LIB/CELL")
    pre.add_argument("--parent", required=True, metavar="LIB/CELL/INSTANCE")
    pre.add_argument("--neighbor", action="append", default=[], metavar="LIB/CELL",
                     help="Also check all placements of this master in the parent. Repeat as needed.")
    pre.add_argument("--cdf", nargs="+", default=[], metavar="PARAM",
                     help="Read these effective instance CDF keys in both schematic views")
    pre.add_argument("--detail", help="Additional close-up of this instance in the core")
    pre.add_argument("--large", action="store_true", help="Use a large review display for small CDF text (2960 px export)")
    pre.add_argument("--out", required=True, type=Path, help="New local folder for capture.il and target.json")
    pre.add_argument("--cad-dir", help="Absolute POSIX output directory on the CAD host (default shares --out)")
    view = commands.add_parser("page", help="Embed real captures and pin mappings in a new local HTML file")
    view.add_argument("--after", required=True, type=Path)
    view.add_argument("--before", type=Path)
    view.add_argument("--title")
    view.add_argument("--out", required=True, type=Path)
    bundle = commands.add_parser("book", help="Combine several saved captures in one offline review")
    bundle.add_argument("--index", required=True, type=Path, help="JSON list, with capture folders relative to it")
    bundle.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    try:
        if args.action == "prepare":
            prepare(args.out, args.core, args.parent, args.detail, args.neighbor, args.cdf, args.large, args.cad_dir)
        elif args.action == "page":
            page(args.after, args.before, args.title, args.out)
        elif args.action == "book":
            book(args.index, args.out)
        else:
            parser.error("Choose prepare, page or book")
    except (OSError, KeyError, TypeError, IndexError, ValueError) as error:
        parser.exit(2, "Review stopped: "+str(error)+"\n")


if __name__ == "__main__":
    main()
