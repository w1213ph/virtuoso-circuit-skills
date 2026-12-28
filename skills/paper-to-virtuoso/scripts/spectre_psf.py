"""Read one Spectre PSF ASCII VALUE section, selecting signals by name.

Only single sweeps or an unswept operating point are supported. Do not
interpret a family index, binary PSF or a partially written run as data.
"""
import io
import math
import re


_RECORD = re.compile(r'"([^"]+)"\s+(?:"[^"]+"\s+)?([^"]+?)')
_PROPERTY = re.compile(r'"[^"]+"\s+(?:"[^"]*"|[^\s()"]+)')


def _number(value, name):
    if value.startswith("(") and value.endswith(")"):
        pair = value[1:-1].split()
        if len(pair) != 2:
            raise ValueError("Expected a real and imaginary part for " + name)
        z = complex(float(pair[0]), float(pair[1]))
    else:
        z = float(value)
    if not (math.isfinite(z.real) and math.isfinite(z.imag)):
        raise ValueError("Non-finite PSF value: " + name)
    return z


def _records(stream):
    lines = enumerate(stream, 1)
    for _, line in lines:
        if line.strip() == "VALUE":
            break
    else:
        raise ValueError("Missing PSF ASCII VALUE section")
    for number, line in lines:
        line = line.strip()
        if not line:
            continue
        if line == "END":
            if any(rest.strip() for _, rest in lines):
                raise ValueError("Unexpected data after PSF END")
            return
        match = _RECORD.fullmatch(line)
        if not match:
            raise ValueError("Unsupported PSF record at line " + str(number))
        name, token = match.groups()
        if token.endswith(" PROP("):
            token = token[:-6].rstrip()
            # Spectre emits the units of scalar operating points separately.
            seen = False
            for _, prop in lines:
                if prop.strip() == ")" and seen:
                    break
                if not _PROPERTY.fullmatch(prop.strip()):
                    raise ValueError("Malformed PSF property for " + name)
                seen = True
            else:
                raise ValueError("Unterminated PSF property for " + name)
        yield name, _number(token, name)
    raise ValueError("Incomplete PSF ASCII section, missing END")


def read_columns(stream, axis, signals, *, allow_complex=False):
    """Consume lines through END before returning. Set axis=None for DC OP."""
    if isinstance(signals, str):
        raise ValueError("Pass a sequence of signal names")
    keys = tuple(signals) + ((axis,) if axis is not None else ())
    if (not keys or any(not isinstance(s, str) or not s for s in keys)
            or len(set(keys)) != len(keys)):
        raise ValueError("Use distinct, nonempty axis and signal names")
    columns = {key: [] for key in keys}
    point = set()

    def complete():
        missing = columns.keys() - point
        if missing:
            raise ValueError("Missing scalar traces or PSF signals: " + str(sorted(missing)))

    for name, value in _records(stream):
        if name == axis:
            if isinstance(value, complex):
                raise ValueError("Expected a real sweep axis")
            if point:
                complete()
                if value <= columns[axis][-1]:
                    raise ValueError("PSF axis must strictly increase")
                point.clear()
        elif axis is not None and axis not in point:
            raise ValueError("PSF signal precedes sweep axis: " + name)
        if name in point:
            raise ValueError("Repeated PSF sample: " + name)
        point.add(name)
        if name in columns:
            if isinstance(value, complex) and not allow_complex:
                raise ValueError("Expected a real PSF sample: " + name)
            columns[name].append(value)
    complete()
    if axis is not None and len(columns[axis]) < 2:
        raise ValueError("Expected at least two points in a sweep")
    return columns


def scalar_sweep(text, sweep, names):
    """Comparator and mixer compatibility API, with the axis first."""
    values = read_columns(io.StringIO(text), sweep, names)
    return {sweep: values.pop(sweep), **values}


def read_psf(path, axis, signals, *, allow_complex=False):
    """Stream from a Path without holding the entire file and row dictionaries."""
    with path.open(encoding="utf-8-sig") as stream:
        return read_columns(stream, axis, signals, allow_complex=allow_complex)
