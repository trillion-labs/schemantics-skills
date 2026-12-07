#!/bin/sh
# Builds the reference plant in the case workspace (run with --scaffold).
set -e
plugin="${CLAUDE_PLUGIN_ROOT:-}"
if [ -z "$plugin" ]; then
  d=$(cd "$(dirname "$0")" && pwd)
  while [ "$d" != "/" ] && [ ! -f "$d/.claude-plugin/plugin.json" ]; do d=$(dirname "$d"); done
  plugin=$d
fi
[ -x "$plugin/bin/schemantics" ] || { echo "scaffold: plugin not found (script at $0, cwd $(pwd), env: $(env | grep -i -E 'plugin|eval' | tr '\n' ' '))" >&2; exit 1; }
"$plugin/bin/schemantics" init "Demo plant" --root . >/dev/null
"$plugin/bin/schemantics" import-dexpi "$plugin/examples/dexpi-reference-pid.xml" --unit area-47 --root . >/dev/null
"$plugin/bin/schemantics" change set-attribute P4711 tag P4711A --root . >/dev/null
"$plugin/bin/schemantics" revise "Pump retag" --root . >/dev/null
