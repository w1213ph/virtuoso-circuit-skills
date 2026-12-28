"""Compare supplied Spectre/SPICE statements within their original scopes."""
import argparse
import difflib
import hashlib
import json
import re
from pathlib import Path

SUBCIRCUIT = re.compile(r"^(?P<command>inline subckt|subckt|ends|\.(?i:subckt|ends))\b")

def rename_masters(text, mapping):
    def replace(match):
        return match[1] + mapping.get(match[2], match[2])

    text = re.sub(r'^(\s*(?:(?:inline )?subckt|ends)\s+)(\w+)', replace, text, flags=re.M)
    return re.sub(r'^(?![ \t]*\.)([ \t]*[^\s/]+\s+\([^\n)]*\)\s+)(\w+)', replace, text, flags=re.M)


# Only simple Spectre terminal lists provide sufficient pin-position evidence.
CARD = re.compile(r"^([A-Za-z_]\w*)\s+\(\s*([\w$!.:+<>-]+(?:\s+[\w$!.:+<>-]+)*)\s*\)\s+(\w+)(?:\s+.*)?$")
ANON = re.compile(r"(?<!\w)net[0-9]+(?!\w)",re.I)
LANGUAGE = re.compile(r"simulator\s+lang\s*=\s*(spectre|spice)",re.I)


def uncomment(raw, spice):
    """Keep quoted paths and expression literals byte-for-byte inside a line."""
    quote = None
    escaped = False
    for i,c in enumerate(raw):
        if escaped:
            escaped = False
        elif c == "\\":
            escaped = True
        elif quote:
            if c==quote:
                quote = None
        elif c in "'\"":
            quote = c
        elif raw.startswith("/*",i):
            raise ValueError("Block comments require a dialect-specific parser")
        elif raw.startswith("//",i) or (spice and c in "$;" and i and raw[i-1].isspace()):
            return raw[:i].rstrip()
    if quote:
        raise ValueError("Unclosed or continued string literal")
    return raw


def normalized(line):
    # Preserve whitespace inside strings, including model and include paths.
    return re.sub(r'''("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')|\s+''',
                  lambda m:m[1] if m[1] else " ",line)


def ordered_statements(lines, *, aliases=False, anonymous=True):
    """Only permute supported instance cards within the same statement interval.

    Subcircuit bodies carry their own scope. A language switch, a parameter,
    a control block or an unknown statement ends the current interval.
    """
    from collections import defaultdict
    entries, protected, connections = [], set(), defaultdict(list)
    positions, seen = defaultdict(int), set()
    language = "auto"
    generation = 0
    spice_body = False
    for scope,line,original in scoped_lines(lines,check_duplicates=not aliases):
        command = line.split()[0].lower()
        if scope!="<control>" and (command in (".if",".elseif",".else",".endif",".alter",".macro",
                                                "if","else","elseif","endif","altergroup","statistics",
                                                "functions","function","real","parameterset")
                                   or line.endswith("{") or line.startswith("}")):
            raise ValueError("Unsupported conditional or block syntax: "+original)
        if command=="simulator" and scope!="<control>":
            lang = LANGUAGE.fullmatch(line)
            if not lang or scope!="<top>":
                raise ValueError("Unsupported simulator language or nested language switch")
            language = lang[1].lower()
        if command in (".subckt",".ends") and scope!="<control>":
            spice_body = command==".subckt"
        card = None if spice_body or language=="spice" or scope=="<control>" else CARD.fullmatch(line)
        if card and card[3].lower() in ("ac","dc","tran","stb","noise","pz","sp","xf","sweep","montecarlo"):
            card = None
        if card:
            key = (scope,card[1])
            if key in seen:
                raise ValueError("Duplicate instance in scope: "+card[1])
            seen.add(key)
            protected.update(n.lower() for n in ANON.findall(line[:card.start(2)]+line[card.end(2):]))
            for index,net in enumerate(card[2].split()):
                if re.fullmatch(r"net[0-9]+",net):
                    connections[scope,net].append((card[1],index))
                else:
                    protected.update(n.lower() for n in ANON.findall(net))
        else:
            protected.update(n.lower() for n in ANON.findall(line))
        # The top-level sequence number also binds a complete definition to its
        # original language and parameter environment.
        if not card:
            positions[scope] += 1
            if scope in ("<top>","<control>"):
                generation += 1
        entries.append((generation,language,scope,positions[scope],card,line))
    names = {}
    if anonymous:
        for (scope,net),pins in connections.items():
            if net.lower() not in protected and len({instance for instance,_ in pins})>=2:
                names[scope,net] = sorted(pins)
    out = []
    for generation,language,scope,index,card,line in entries:
        if card:
            # A typed list of connections cannot collide with a literal net name.
            pins = [names.get((scope,n),n) for n in card[2].split()]
            value = ["instance",line[:card.start(2)],pins,line[card.end(2):]]
        else:
            value = ["ordered",line]
        out.append(json.dumps([generation,language,scope,index,value],ensure_ascii=False))
    return sorted(out)



def logical_lines(text):
    lines = []
    continued = spice = in_control = False
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith(("//", "*")):
            continue
        if in_control:
            # $variable, ; and // can be command text, not deck comments.
            lines.append(line)
            if line.split()[0].lower()==".endc":
                in_control = False
            continue
        if line.lower().startswith(".subckt "):
            spice = True
        line = uncomment(line,spice)
        if not line:
            continue
        in_control = line.lower()==".control"
        lang = LANGUAGE.fullmatch(line)
        if lang:
            spice = lang[1].lower()=="spice"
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
        line = normalized(original)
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


def canonical(text, mapping=None, prefixes=(), *, anonymous=True):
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
                definition = normalized(header + ' ' + body)
                aliases[name] = 'PCELL_' + hashlib.sha256(definition.encode()).hexdigest()
        lines = rename_masters(text, aliases).splitlines()
    return ordered_statements(lines,aliases=bool(prefixes),anonymous=anonymous)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--before', required=True, type=Path)
    parser.add_argument('--after', required=True, type=Path)
    parser.add_argument('--cell-map', type=Path, help='Explicit cell renames for Spectre')
    parser.add_argument('--pcell-prefix', action='append', default=[], help='Spectre PCell allocation prefix')
    parser.add_argument('--strict-names', action='store_true', help='Do not match local Spectre netNN by terminal positions')
    args = parser.parse_args()
    try:
        mapping = json.loads(args.cell_map.read_text(encoding='utf-8')) if args.cell_map else None
        a,b = args.before.read_bytes(),args.after.read_bytes()
        before = canonical(a.decode('utf-8'), mapping, args.pcell_prefix, anonymous=not args.strict_names)
        after = canonical(b.decode('utf-8'), prefixes=args.pcell_prefix, anonymous=not args.strict_names)
    except (OSError, ValueError) as exc:
        parser.exit(2, f'Incomplete or invalid netlist: {exc}\n')
    if before != after:
        print('\n'.join(difflib.unified_diff(before, after, fromfile='before', tofile='after')))
        raise SystemExit(1)
    print('BYTE_IDENTICAL' if a==b else 'SUPPORTED_STATEMENTS_EQUIVALENT')
    print('Compared supplied statements only. No model expansion, GUI review or simulation performed.')


if __name__ == '__main__':
    main()
