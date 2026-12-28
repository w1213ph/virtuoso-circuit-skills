"""Run one Spectre analysis and record the files the simulator actually loaded."""

import hashlib
import json
import math
import os
import re
import signal
import subprocess
from pathlib import Path


def transient_noise(seed, low_hz, high_hz):
    """Render explicit Spectre transient noise options, with no amplitude scaling."""
    if (any(type(n) is not int for n in (seed, low_hz, high_hz)) or
            not (0 < seed < 2**31 and 0 < low_hz < high_hz)):
        raise ValueError("Expected a positive integer seed and increasing whole-Hz frequencies")
    def frequency(n):
        for scale, suffix in ((10**9, "G"), (10**6, "M"), (10**3, "k")):
            if n % scale == 0:
                return str(n//scale)+suffix
        return str(n)
    return "noisefmax={} noisefmin={} noiseseed={}".format(frequency(high_hz), frequency(low_hz), seed)


def noise_readback(log, seed, low_hz, high_hz):
    """A short transient can raise the lower frequency. Report what the solver used."""
    transient_noise(seed, low_hz, high_hz)
    def field(key):
        values = re.findall(r"(?m)^[ \t]*"+key+r"[ \t]*=[ \t]*([\d.eE+-]+)[ \t]*([kMG]?)(?:Hz)?[ \t]*$", log)
        if len(values) != 1:
            raise ValueError("Missing or ambiguous Spectre "+key)
        number, unit = values[0]
        return float(number)*{"": 1, "k": 1e3, "M": 1e6, "G": 1e9}[unit]
    low, high, reported_seed = (field(k) for k in ("noisefmin", "noisefmax", "noiseseed"))
    if not (0 < low <= high and math.isfinite(high) and math.isclose(seed, reported_seed, rel_tol=5e-5)):
        raise ValueError("Unexpected transient noise readback")
    return dict(seed=seed, requested_Hz=[low_hz, high_hz], reported_Hz=[low, high])


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path, value):
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def execute(argv, directory, console, timeout):
    with (directory / console).open("wb") as output:
        with subprocess.Popen([str(arg) for arg in argv], cwd=str(directory), stdout=output,
                              stderr=subprocess.STDOUT, start_new_session=True) as job:
            try:
                code = job.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                # Native launchers can spawn children. Only stop this invocation's process group.
                try:
                    os.killpg(job.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                job.wait()
                raise RuntimeError("{} timed out. See {}".format(Path(argv[0]).name, directory / console))
            if code:
                raise RuntimeError("{} exited {}. See {}".format(Path(argv[0]).name, code, directory / console))


def run_analysis(tool, folder, model, *, aps=False, timeout=180):
    execute([tool, "-64", *(["+aps"] if aps else []), "+mt=1", "input.scs", "-format", "psfascii",
             "-raw", "psf", "+log", "spectre.out"], folder, "console.out", timeout)
    log = (folder / "spectre.out").read_text(encoding="utf-8", errors="replace")
    summary = re.search(r"spectre completes with (\d+) errors?, (\d+) warnings?", log, re.I)
    if not summary or int(summary[1]):
        raise ValueError("Spectre did not complete cleanly. See " + str(folder / "spectre.out"))
    primary = (folder / "input.scs").resolve()
    dependencies = {}
    for name in re.findall(r"(?m)^Reading file:\s*([^\n]+)$", log):
        path = (folder / name.strip()).resolve()
        if path != primary:
            dependencies[str(path)] = sha256(path)
    if str(model) not in dependencies:
        raise ValueError("Configured model is missing from the Spectre readback")
    return dependencies, int(summary[2])


def run_spectre(tool, folder, model, traces, *, aps=False, timeout=180):
    dependencies, warnings = run_analysis(tool, folder, model, aps=aps, timeout=timeout)
    outputs = [folder / "psf" / name for name in traces if (folder / "psf" / name).is_file()]
    if len(outputs) != 1 or not outputs[0].stat().st_size:
        raise ValueError("Expected one nonempty PSF ASCII analysis in " + str(folder))
    return outputs[0], dependencies, warnings


def mismatch_analysis(original, count, seed, first=None):
    """Preserve the native stimulus and solver options inside a mismatch family."""
    if type(count) is not int or count < 1 or type(seed) is not int or not 0 < seed < 2**31:
        raise ValueError("Expected a positive sample count and seed")
    if first is not None and (type(first) is not int or first < 1 or count != 1):
        raise ValueError("A matched retest runs exactly one identified sample")
    header, marker, tran = original.rpartition("\ntran tran ")
    if not marker or not tran.strip() or "\n" in tran.strip() or "\ntran tran " in header:
        raise ValueError("Expected a single trailing transient analysis")
    return (header + "\nmc montecarlo variations=mismatch donominal=no savefamilyplots=yes "
            + "savemismatchparams=yes numruns={} ".format(count)
            + ("" if first is None else "firstrun={} ".format(first))
            + "seed={} {{\n".format(seed)
            + "tran tran " + tran.strip() + "\n}\n")


def _draws(path, count, first=1):
    blocks = re.split(r"(?m)^#(\d+)\s*$", path.read_text(encoding="utf-8"))
    if blocks[0].strip() or len(blocks) != 1 + 2 * count:
        raise ValueError("Incomplete Spectre mismatch parameter data")
    draws = {}
    for index, values in zip(blocks[1::2], blocks[2::2]):
        vector = tuple(float(value) for value in values.split())
        if int(index) in draws or not vector or not all(math.isfinite(v) for v in vector):
            raise ValueError("Duplicate or invalid Spectre mismatch parameter vector")
        draws[int(index)] = vector
    if set(draws) != set(range(first, first + count)) or len({len(x) for x in draws.values()}) != 1:
        raise ValueError("Inconsistent mismatch vector dimensions or IDs")
    return draws


def sampled_vectors(path, count):
    return len(set(_draws(path, count).values()))


def reference_draw(folder, index):
    """Recover one draw from the recorded, unmodified full family on this system."""
    receipt = read_json(folder/"receipt.json")
    if (type(index) is not int or not 1 <= index <= receipt.get("runs", 0)
            or "first_run" in receipt or str(index) not in receipt.get("raw", {})):
        raise ValueError("Select an existing sample from the original mismatch run")
    for name, expected in (("psf/mc.mismatch.mcparam", "parameters_sha256"),
                           ("psf/mc.mismatch.mcdata", "draws_sha256"),
                           ("input.scs", "deck"), ("sha.json", "dependencies")):
        if sha256(folder/name) != receipt[expected]:
            raise ValueError("Mismatch reference changed: "+name)
    values = _draws(folder/"psf/mc.mismatch.mcdata", receipt["runs"])
    return dict(index=index, seed=receipt["seed"], vector=values[index],
                parameters=receipt["parameters_sha256"], dependencies=read_json(folder/"sha.json"),
                receipt=sha256(folder/"receipt.json"))


def mismatch_traces(folder, count, reference=None):
    """Keep every requested sample and its identity, including repeated draws."""
    traces = {}
    for item in (folder / "psf").glob("*"):
        match = re.fullmatch(r"mc-(\d+)_tran\.tran(?:\.tran)?", item.name)
        if match:
            index = int(match[1])
            if index in traces or not item.is_file() or not item.stat().st_size:
                raise ValueError("Duplicate or empty Monte Carlo sample " + str(index))
            traces[index] = item
    first = reference["index"] if reference else 1
    if set(traces) != set(range(first, first + count)):
        raise ValueError("Missing requested mismatch traces: " + str(sorted(traces)))
    draws = folder / "psf/mc.mismatch.mcdata"
    parameters = folder / "psf/mc.mismatch.mcparam"
    if not parameters.read_text(encoding="utf-8").strip():
        raise ValueError("Empty mismatch parameter names")
    vectors = _draws(draws, count, first)
    evidence = {"draws_sha256": sha256(draws), "parameters_sha256": sha256(parameters),
                "distinct_draws": len(set(vectors.values()))}
    if reference:
        if count != 1 or reference["dependencies"] != read_json(folder/"sha.json"):
            raise ValueError("Repeat one mismatch draw with the original model dependencies")
        if reference["parameters"] != evidence["parameters_sha256"]:
            raise ValueError("Mismatch parameter names or ordering changed. Check SI instance order "
                             "before comparing devices, even when the random values match")
        if reference["vector"] != vectors[first]:
            raise ValueError("The actual mismatch values differ from the reference draw")
        evidence.update(first_run=first, reference_sha256=reference["receipt"])
    return traces, evidence


def analysis(folder, deck, filename, site, tool=None):
    names = (filename, "tran.tran.tran") if filename == "tran.tran" else (filename,)
    if tool:
        folder.mkdir()
        (folder / "input.scs").write_text(deck, encoding="utf-8")
        trace, deps, warnings = run_spectre(tool, folder, Path(site["model_file"]), names)
        save_json(
            folder / "job.json",
            dict(
                trace=trace.name,
                raw_sha256=sha256(trace),
                deck_sha256=sha256(folder / "input.scs"),
                log_sha256=sha256(folder / "spectre.out"),
                dependencies=deps,
                warnings=warnings,
            ),
        )
    job = read_json(folder / "job.json")
    found = [folder / "psf" / name for name in names if (folder / "psf" / name).is_file()]
    if len(found) != 1 or found[0].name != job["trace"]:
        raise ValueError("Missing or ambiguous native analysis: " + str(folder))
    trace = found[0]
    log = (folder / "spectre.out").read_text(encoding="utf-8", errors="replace")
    summary = re.search(r"spectre completes with (\d+) errors?, (\d+) warnings?", log, re.I)
    loaded = set(re.findall(r"(?m)^Reading file:\s*([^\n]+)$", log))
    if (
        job["raw_sha256"] != sha256(trace)
        or job["deck_sha256"] != sha256(folder / "input.scs")
        or job["log_sha256"] != sha256(folder / "spectre.out")
        or (folder / "input.scs").read_text(encoding="utf-8") != deck
        or site["model_file"] not in job["dependencies"]
        or job["dependencies"][site["model_file"]] != site["model_sha256"]
        or not set(job["dependencies"]) <= loaded
        or not summary
        or int(summary[1])
        or int(summary[2]) != job["warnings"]
    ):
        raise ValueError(
            "Missing or inconsistent Spectre input, dependency, log or raw result: " + str(folder)
        )
    return trace
