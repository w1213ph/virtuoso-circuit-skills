"""Emit Cadence SKILL to snapshot one saved schematic or symbol without modifying the view."""
import argparse
from pathlib import Path


# The saved-view reader follows the public comparator's dbOpenCellViewByType and
# dbTransformPoint approach. It keeps every master terminal, including unconnected ones.
SKILL = r'''
procedure(vcsAuditJson(v)
 let((value ch out i comma)
  cond(
   (null(v) "null")
   (stringp(v)
    out="\""
    for(i 1 strlen(v)
     ch=substring(v i 1)
     out=strcat(out cond(
       (ch=="\\" "\\\\") (ch=="\"" "\\\"") (ch=="\n" "\\n")
       (ch=="\r" "\\r") (ch=="\t" "\\t")
       (charToInt(getchar(ch 1))<32 sprintf(nil "\\u%04x" charToInt(getchar(ch 1)))) (t ch))))
    strcat(out "\""))
   (fixp(v) sprintf(nil "%d" v))
   (numberp(v) sprintf(nil "%.17g" float(v)))
   (listp(v)
    out="[" comma=""
    foreach(value v
     out=strcat(out comma vcsAuditJson(value))
     comma=",")
    strcat(out "]"))
   (t vcsAuditJson(sprintf(nil "%L" v))))))
procedure(vcsAuditAnchors(term inst)
 let((anchors xy)
  foreach(pin term~>pins
   foreach(fig pin~>figs
    xy=if(fig~>objType=="inst" fig~>xy centerBox(fig~>bBox))
    when(inst xy=dbTransformPoint(xy inst~>transform))
    unless(member(xy anchors) anchors=cons(xy anchors))))
  reverse(anchors)))
procedure(vcsAuditTerms(out inst geometry)
 let((comma anchors actual)
  comma=""
  foreach(term inst~>master~>terminals
   actual=car(setof(it inst~>instTerms it~>name==term~>name))
   fprintf(out "%s{\"name\":%s,\"net\":%s" comma
           vcsAuditJson(term~>name) vcsAuditJson(when(actual actual~>net~>name)))
   when(geometry
    anchors=vcsAuditAnchors(term inst)
    fprintf(out ",\"xy\":%s,\"anchors\":%s" vcsAuditJson(car(anchors))
            if(anchors vcsAuditJson(anchors) "[]")))
   fprintf(out "}")
   comma=",")))
procedure(vcsAuditProps(out inst)
 let((comma)
  comma=""
  foreach(prop inst~>prop
   fprintf(out "%s[%s,%s,%s]" comma vcsAuditJson(prop~>name)
           vcsAuditJson(prop~>valueType) vcsAuditJson(prop~>value))
   comma=",")))
procedure(vcsAuditPorts(out cv geometry)
 let((comma anchors)
  comma=""
  foreach(term cv~>terminals
   fprintf(out "%s{\"name\":%s,\"net\":%s,\"direction\":%s" comma
           vcsAuditJson(term~>name) vcsAuditJson(term~>net~>name) vcsAuditJson(term~>direction))
   when(geometry
    anchors=vcsAuditAnchors(term nil)
    fprintf(out ",\"xy\":%s,\"anchors\":%s" vcsAuditJson(car(anchors))
            if(anchors vcsAuditJson(anchors) "[]")))
   fprintf(out "}")
   comma=",")))
procedure(vcsAuditShapes(out cv)
 let((comma)
  comma=""
  foreach(fig cv~>shapes
   fprintf(out "%s{\"type\":%s,\"lpp\":%s,\"net\":%s,\"points\":%s,\"bbox\":%s,\"text\":%s}" comma
           vcsAuditJson(fig~>objType) vcsAuditJson(fig~>lpp) vcsAuditJson(fig~>net~>name)
           vcsAuditJson(fig~>points) vcsAuditJson(fig~>bBox) vcsAuditJson(fig~>theLabel))
   comma=",")))
procedure(vcsAuditSnapshot(lib cell view path geometry)
 let((cv out comma)
  when(isFile(path) || isDir(path) error("Snapshot path already exists: %s\n" path))
  cv=dbOpenCellViewByType(lib cell view "" "r")
  unless(cv error("Cannot open %s/%s/%s in read mode\n" lib cell view))
  unwindProtect(
   progn(
    out=outfile(path)
    unless(out error("Cannot create snapshot: %s\n" path))
    fprintf(out "{\"library\":%s,\"cell\":%s,\"view\":%s" vcsAuditJson(lib) vcsAuditJson(cell) vcsAuditJson(view))
    when(geometry fprintf(out ",\"dbu\":%s,\"bbox\":%s" vcsAuditJson(cv~>DBUPerUU) vcsAuditJson(cv~>bBox)))
    fprintf(out ",\"instances\":[")
    comma=""
    foreach(inst cv~>instances
     unless(inst~>master error("Cannot read instance master: %s\n" inst~>name))
     fprintf(out "%s{\"name\":%s,\"lib\":%s,\"cell\":%s" comma
             vcsAuditJson(inst~>name) vcsAuditJson(inst~>libName) vcsAuditJson(inst~>cellName))
     when(geometry fprintf(out ",\"xy\":%s,\"orient\":%s,\"bbox\":%s" vcsAuditJson(inst~>xy)
                           vcsAuditJson(inst~>orient) vcsAuditJson(inst~>bBox)))
     fprintf(out ",\"terms\":[")
     vcsAuditTerms(out inst geometry)
     fprintf(out "],\"props\":[")
     vcsAuditProps(out inst)
     fprintf(out "]}")
     comma=",")
    fprintf(out "],\"ports\":[")
    vcsAuditPorts(out cv geometry)
    fprintf(out "]")
    when(geometry
     fprintf(out ",\"shapes\":[")
     vcsAuditShapes(out cv)
     fprintf(out "]"))
    fprintf(out "}\n"))
   unwindProtect(when(out close(out)) dbClose(cv)))
  printf("VCS_AUDIT_SNAPSHOT_WRITTEN\n")
  t))
'''


def skill_string(value):
    if not value or any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        raise ValueError("SKILL arguments require nonempty strings without control characters")
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def emit(library, cell, view, snapshot, include_geometry=False):
    if view not in ("schematic", "symbol"):
        raise ValueError("Choose a saved schematic or symbol view")
    args = [skill_string(value) for value in (library, cell, view, str(snapshot))]
    return SKILL + "vcsAuditSnapshot(" + " ".join(args + ["t" if include_geometry else "nil"]) + ")\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lib", required=True)
    parser.add_argument("--cell", required=True)
    parser.add_argument("--view", choices=("schematic", "symbol"), default="schematic")
    parser.add_argument("--script", type=Path, required=True, help="New local SKILL output path")
    parser.add_argument("--snapshot", required=True, help="New JSON output path in the Cadence environment")
    parser.add_argument("--include-geometry", action="store_true")
    args = parser.parse_args()
    try:
        program = emit(args.lib, args.cell, args.view, args.snapshot, args.include_geometry)
        with args.script.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(program)
    except (OSError, ValueError) as error:
        parser.exit(2, str(error) + "\n")


if __name__ == "__main__":
    main()
