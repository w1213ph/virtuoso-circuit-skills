"""Verify the SKY130 model inputs and assemble the LDO's nominal passive library."""
import argparse
import json
import os
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "sky130-current-mirror"))
import fetch_models


LOCK = json.loads((HERE / "models-passives.lock.json").read_bytes())
LIBRARY = "ldo-passives.model.spice"


def passive_cards():
    return {Path(name).name: digest for name, digest in LOCK["files"].items() if name.startswith("cells/")}


def library_bytes():
    sections = []
    for corner in fetch_models.CORNERS:
        sections.extend([f".lib {corner}", *LOCK["params"],
                         *(f'.include "{name}"' for name in passive_cards()), f".endl {corner}"])
    return ("\n".join(sections) + "\n").encode("ascii")


def verify(out):
    for name, digest in passive_cards().items():
        if fetch_models.checksum((out / name).read_bytes()) != digest:
            raise ValueError("Altered passive model card: " + name)
    library = out / LIBRARY
    if library.read_bytes() != library_bytes():
        raise ValueError("Local passive library differs from its pinned recipe")
    return library


def prepare(out, passive_source=None):
    if LOCK["revision"] != fetch_models.LOCK["revision"]:
        raise ValueError("MOS and passive locks refer to different upstream revisions")
    if out.exists():
        return verify(out)
    lock = {**LOCK, "repository": fetch_models.LOCK["repository"]}
    inputs = {}
    for name, digest in lock["files"].items():
        raw = (passive_source / name).read_bytes() if passive_source else fetch_models.fetch(name, lock)
        if fetch_models.checksum(raw) != digest:
            raise ValueError("Unverified passive model input: " + name)
        if name.startswith("cells/"):
            inputs[Path(name).name] = raw

    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=str(out.parent)) as temp:
        pending = Path(temp) / "passives"
        pending.mkdir()
        for name, raw in inputs.items():
            (pending / name).write_bytes(raw)
        (pending / LIBRARY).write_bytes(library_bytes())
        verify(pending)
        try:
            os.rename(pending, out)
        except OSError:
            if not out.is_dir():
                raise
    return verify(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mos", required=True, type=Path, help="Dedicated pinned MOS bundle")
    parser.add_argument("--passives", required=True, type=Path, help="New directory for the passive bundle")
    parser.add_argument("--mos-source", type=Path, help="Offline upstream tree containing the MOS inputs")
    parser.add_argument("--passive-source", type=Path, help="Offline upstream tree containing the passive inputs")
    args = parser.parse_args()
    try:
        print(fetch_models.prepare(args.mos, args.mos_source))
        print(prepare(args.passives, args.passive_source))
    except (OSError, ValueError) as error:
        parser.exit(1, str(error) + "\n")


if __name__ == "__main__":
    main()
