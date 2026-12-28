"""Resolve local Cadence paths without importing example circuits."""
import os
from pathlib import Path
import re
import shutil

from spectre_backend import read_json


def resolve_paths(config, path):
    """Resolve relative files against the site JSON and tool names against PATH."""
    for key in ("cds_lib", "model_file"):
        if not isinstance(config.get(key), str) or not config[key].strip():
            raise ValueError("Set " + key + " in the local configuration")
        value = (path.parent / Path(config[key]).expanduser()).resolve()
        if not value.is_file() or re.search(r'["\\\n\r]', str(value)):
            raise ValueError("Missing or unrepresentable {} path: {}".format(key, value))
        config[key] = value
    for key in ("virtuoso", "si", "spectre"):
        command = config[key]
        if not isinstance(command, str) or not command:
            raise ValueError("Invalid tool name for " + key)
        resolved = (shutil.which(command) if "/" not in command else
                    str((path.parent / Path(command).expanduser()).absolute()))
        if not resolved or not Path(resolved).is_file() or not os.access(resolved, os.X_OK):
            raise ValueError("Executable unavailable: " + key)
        config[key] = resolved


def config_for_site(path):
    raw = read_json(path)
    allowed = {"cds_lib", "model_file", "pdk_library", "pdk_revision", "virtuoso", "si", "spectre"}
    if (
        not isinstance(raw, dict)
        or set(raw) - allowed
        or not isinstance(raw.get("pdk_revision"), str)
        or raw["pdk_revision"].strip() in ("", "your-installed-revision")
    ):
        raise ValueError("Supply the local SMIC18 revision, tool paths, cds.lib and Spectre model file")
    site = dict(pdk_library="smic18mmrf", virtuoso="virtuoso", si="si", spectre="spectre")
    site.update(raw)
    library = site["pdk_library"]
    if not isinstance(library, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", library):
        raise ValueError("Invalid pdk_library")
    resolve_paths(site, path)
    return site
