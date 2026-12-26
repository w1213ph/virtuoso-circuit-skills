"""Compare supplied Spectre/SPICE statements within their original scopes."""
import argparse
import difflib
import hashlib
import json
import re
from pathlib import Path

DEPENDENCY_DIRECTIVE = re.compile(r"^(?:include|ahdl_include|simulator|\.include|\.inc|\.lib)\s", re.I)
SUBCIRCUIT = re.compile(r"^(?P<command>inline subckt|subckt|ends|\.(?i:subckt|ends))\b")

def rename_masters(text, mapping):
    def replace(match):
        return match[1] + mapping.get(match[2], match[2])

    text = re.sub(r'^(\s*(?:(?:inline )?subckt|ends)\s+)(\w+)', replace, text, flags=re.M)
    return re.sub(r'^(?![ \t]*\.)([ \t]*[^\s/]+\s+\([^\n)]*\)\s+)(\w+)', replace, text, flags=re.M)


def logical_lines(text):
    lines = []
    continued = False
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith(("//", "*")):
            continue
        if line.startswith("+"):
            if not lines or continued or not line[1:].strip():
                raise ValueError("Unexpected SPICE continuation")
            lines[-1] += " " + line[1:].strip()
        elif continued:
            lines[-1] += " " + line
        else:
            lines.append(line)
        continued = line.endswith("\\")
        if continued:
            lines[-1] = lines[-1][:-1].rstrip()
    if continued:
        raise ValueError("Unfinished netlist continuation")
    return lines


def scoped_lines(lines, *, check_duplicates=True):
    scope = None
    defined = set()
    finished = False
    in_control = False
    for original in lines:
        line = re.sub(r"\s+", " ", original)
        command = line.split(" ", 1)[0].lower()
        if finished:
            raise ValueError("Statement after SPICE .end")
        if command == ".control":
            if scope is not None or in_control or line.lower() != ".control":
                raise ValueError("Unexpected SPICE .control")
            in_control = True
        if in_control:
            yield "<control>", line, original
            if command == ".endc":
                if line.lower() != ".endc":
                    raise ValueError("Unexpected arguments to SPICE .endc")
                in_control = False
            continue
        if command == ".endc":
            raise ValueError("SPICE .endc has no matching .control")
        # Sorting a flat statement list would silently move model parameters
        # between corners. Ordinary include "..." section=tt stays ordered.
        if command in ("library", "section", "endsection", "endlibrary", ".endl"):
            raise ValueError("Library/section definitions require a model-library parser. "
                             "Compare exported decks with ordered include statements instead.")
        if command == ".end":
            if scope is not None or line.lower() != ".end":
                raise ValueError("Unexpected SPICE .end")
            finished = True

        match = SUBCIRCUIT.match(line)
        ending = False
        if match:
            directive = match["command"].lower()
            spice = directive.startswith(".")
            if match.end() < len(line) and line[match.end()] != " ":
                raise ValueError("Malformed subcircuit statement: " + original)
            args = line[match.end():].split()
            key = args[0] if args else None
            if key is not None and spice:
                key = key.lower()
            ending = directive.endswith("ends")
            if ending:
                if scope is None or spice != scope[0] or len(args) > 1 or (not spice and not args):
                    raise ValueError("Unexpected subcircuit ending: " + original)
                if key is not None and key != scope[1]:
                    raise ValueError("Subcircuit end name does not match its definition: " + original)
            else:
                if not key or key[0] == "." or "=" in key or key.lower() == "params:":
                    raise ValueError("Missing or invalid subcircuit name: " + original)
                if scope is not None:
                    raise ValueError("Nested subcircuits need a parser adapted to their syntax")
                scope = (spice, key)
                if check_duplicates and scope in defined:
                    raise ValueError("Duplicate subcircuit definition: " + key)
                defined.add(scope)
        yield scope[1] if scope is not None else "<top>", line, original
        if ending:
            scope = None
    if scope is not None:
        raise ValueError("Unclosed subcircuit: " + scope[1])
    if in_control:
        raise ValueError("Unclosed SPICE .control block")


def canonical(text, mapping=None, prefixes=()):
    lines = logical_lines(text)
    if not lines or lines[0].lower() == '.end' and len(lines) == 1:
        raise ValueError("Supply a nonempty native netlist")
    mapping = mapping if mapping is not None else {}
    if not isinstance(mapping, dict):
        raise ValueError("The cell map must be an object")
    mapping = mapping.get("cells", mapping)
    if not isinstance(mapping, dict) or any(not isinstance(name, str) or not name or any(c.isspace() for c in name)
                                            for name in mapping.values()):
        raise ValueError("Cell mappings require names without spaces")
    if mapping or prefixes:
        # Validate the definitions before renaming. Distinct definitions may
        # share an alias only when their full PCell definitions agree.
        list(scoped_lines(lines))
        text = rename_masters("\n".join(lines), mapping)
        if mapping:
            list(scoped_lines(text.splitlines()))
        aliases = {}
        for match in re.finditer(r'^\s*subckt\s+(\w+)([^\n]*)\n(.*?)^\s*ends\s+\1\s*$', text, re.M | re.S):
            name, header, body = match.groups()
            if any(re.fullmatch(re.escape(prefix) + r'\d+', name) for prefix in prefixes):
                definition = ' '.join((header + ' ' + body).split())
                aliases[name] = 'PCELL_' + hashlib.sha256(definition.encode()).hexdigest()
        lines = rename_masters(text, aliases).splitlines()
    out, dependency_order, control_order = [], [], []
    for scope, line, original in scoped_lines(lines, check_duplicates=not prefixes):
        if scope == "<control>":
            control_order.append(original)
            continue
        out.append(f'{scope} | {line}')
        if DEPENDENCY_DIRECTIVE.match(line):
            dependency_order.append(f'{scope} | {original}')
    return (sorted(out)
            + [f'Dependency directive {i} | {line}' for i, line in enumerate(dependency_order, 1)]
            + [f'SPICE control statement {i} | {line}' for i, line in enumerate(control_order, 1)])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--before', required=True, type=Path)
    parser.add_argument('--after', required=True, type=Path)
    parser.add_argument('--cell-map', type=Path, help='Explicit cell renames for Spectre')
    parser.add_argument('--pcell-prefix', action='append', default=[], help='Spectre PCell allocation prefix')
    args = parser.parse_args()
    try:
        mapping = json.loads(args.cell_map.read_text(encoding='utf-8')) if args.cell_map else None
        before = canonical(args.before.read_text(encoding='utf-8'), mapping, args.pcell_prefix)
        after = canonical(args.after.read_text(encoding='utf-8'), prefixes=args.pcell_prefix)
    except (OSError, ValueError) as exc:
        parser.exit(2, f'Incomplete or invalid netlist: {exc}\n')
    if before != after:
        print('\n'.join(difflib.unified_diff(before, after, fromfile='before', tofile='after')))
        raise SystemExit(1)
    print('PROVIDED_NATIVE_NETLIST_TEXT_EQUIVALENT; GUI, source completeness and behavior remain separate.')


if __name__ == '__main__':
    main()
