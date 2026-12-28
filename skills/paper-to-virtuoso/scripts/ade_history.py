"""Check a completed, single-point Maestro matrix against its native decks."""
import math
import sqlite3
from contextlib import closing
import re

from native_si import spice_number


def device_lines(deck):
    # The circuit and its parent are emitted by the same Cadence netlister.
    # Keep scope delimiters, device order, every terminal and all instance parameters.
    joined = re.sub(r"\\\r?\n\s*", " ", deck)
    return [line.split() for line in joined.splitlines()
            if re.match(r"^\s*(?:subckt\s|ends\s|\w+\s+\()", line)]


def history_tests(folder, expected, library, cell):
    expected = tuple(expected)
    history = (folder / "maestro-evidence/maestro-history.txt").read_text(encoding="utf-8").splitlines()
    token = re.fullmatch(r'"([A-Za-z0-9_-]+\.\d+)"', history[0] if history else "")
    if not token:
        raise ValueError("Cannot identify the completed Maestro history")
    root = folder / "maestro-results" / library / cell / "maestro/results/maestro" / token[1]
    points = [p for p in root.iterdir() if p.is_dir() and p.name.isdigit()]
    if len(points) != 1 or points[0].name != "1":
        raise ValueError("Expected one native Maestro design point for the fixed test matrix")
    observed = {p.name: p for p in points[0].iterdir() if p.is_dir() and not p.name.startswith(".")}
    if len(set(expected)) != len(expected) or set(observed) != set(expected):
        raise ValueError("Missing or unexpected native Maestro tests")
    return token[1], observed


def options(joined, prefix):
    lines = re.findall(r"(?m)^" + re.escape(prefix) + r"[ \t]+([^\n]+)", joined)
    if len(lines) != 1:
        raise ValueError("Expected one ADE declaration of " + prefix)
    pairs = re.findall(r'(?:^|\s)(\w+)\s*=\s*("[^"]*"|[^\s]+)', lines[0])
    if len(dict(pairs)) != len(pairs):
        raise ValueError("Repeated ADE option in " + prefix)
    return dict(pairs)


def matches_options(actual, required):
    for key, wanted in required.items():
        value = actual.get(key)
        if value == wanted:
            continue
        try:
            if math.isclose(spice_number(value), spice_number(wanted), rel_tol=1e-8):
                continue
        except (ValueError, KeyError):
            pass
        raise ValueError("ADE option {} differs: {} vs {}".format(key, value, wanted))


def check_design_variables(deck, required):
    """Verify saved ADE variables in top-level Spectre parameter declarations."""
    if not required:
        raise ValueError("Expected at least one design variable")
    actual = {}
    depth = 0
    for raw in re.sub(r"\\\r?\n\s*", " ", deck).splitlines():
        line = raw.split("//", 1)[0].strip()
        command = line.split(None, 1)[0] if line else ""
        if command == "subckt":
            depth += 1
        elif command == "ends":
            depth -= 1
            if depth < 0:
                raise ValueError("Unbalanced Spectre scope")
        elif command == "parameters" and not depth:
            values = options(line, "parameters")
            if not values or not re.fullmatch(r'parameters(?:\s+\w+\s*=\s*(?:"[^"]*"|[^\s"=]+))+', line):
                raise ValueError("Expected scalar top-level ADE variables")
            for name, value in values.items():
                if name in actual:
                    raise ValueError("Repeated design variable " + name)
                actual[name] = value
    if depth or set(actual) != set(required):
        raise ValueError("Unexpected or missing top-level design variables")
    matches_options(actual, required)


def check_saved_outputs(test, expected, *, signals=()):
    observed = {}
    for item in test.findall('.//field[@Type="defstruct"]'):
        fields = {}
        for field in item.findall("field"):
            key = field.get("Name")
            if key in ("name", "signal", "expression") and key in fields:
                raise ValueError("Ambiguous saved Maestro field " + key)
            fields[key] = field.text
        label = (fields.get("name") or "").strip('"')
        if label in expected:
            if label in observed:
                raise ValueError("Repeated saved Maestro output "+label)
            observed[label] = fields.get("signal" if label in signals else "expression")
    if observed!=expected:
        raise ValueError("Incorrect saved Maestro expression in "+test.get("Name",""))


def evaluated_outputs(rdb):
    """Read one completed RDB. Never choose the last of conflicting waveforms."""
    query = """SELECT t.name,r.name,v.value,v.errorID,r.expression FROM result r JOIN test t USING(testID)
               JOIN resultValue v USING(resultID)"""
    with closing(sqlite3.connect(rdb.resolve().as_uri()+"?mode=ro", uri=True)) as db:
        plotted = {}
        for test, name, value, error, expr in db.execute(query):
            if (test,name) in plotted:
                raise ValueError("Ambiguous Maestro output " + str((test,name)))
            plotted[test,name] = value,error,expr
    return plotted
