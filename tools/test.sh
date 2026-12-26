#!/bin/bash
set -eu
export NINE_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
isaac="${ISAAC_ROOT:-$HOME/isaacsim}"
scratch="$(mktemp -d)"
export HOME="$scratch"
"$isaac/kit/kit" --no-window --portable-root "$scratch" --ext-folder "$isaac/extscache" \
  --enable omni.physx --/app/extensions/registryEnabled=false \
  --exec "$NINE_ROOT/tools/check.py" > "$scratch/test.log" 2>&1
if ! grep -q '^PASSED NineBall' "$scratch/test.log"; then
    tail -50 "$scratch/test.log"
    exit 1
fi
echo "PASSED NineBall. Kit log in $scratch/test.log"
cat "$NINE_ROOT/verification.json"
