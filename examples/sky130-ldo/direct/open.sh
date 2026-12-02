#!/bin/sh
set -eu
base=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
export LDO_SCHEMATIC_DIR="$base"
case "${1:-bench}" in
  bench) target=TB_LDO.sch ;;
  core) target=LDO.sch ;;
  symbol) target=LDO.sym ;;
  *) echo "Use bench, core, or symbol" >&2; exit 2 ;;
esac
exec "${XSCHEM:-xschem}" --tcl 'append XSCHEM_LIBRARY_PATH :[file join $XSCHEM_SHAREDIR xschem_library] :$::env(LDO_SCHEMATIC_DIR)' "$base/$target"
