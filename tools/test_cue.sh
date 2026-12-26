#!/usr/bin/env bash
set -eu
root="$(cd "$(dirname "$0")/.." && pwd)"
python3 "$root/tools/test_rules.py"
log="$(mktemp)"
echo "Kit log: $log"
"$root/run_cue.sh" --/app/extensions/registryEnabled=false --exec "$root/tools/check_cue.py" > "$log" 2>&1
if grep -Eq 'PhysX error:|ASSERTION FAILED|\[Error\] \[nineball_cue\]' "$log"; then
    grep -Em3 'PhysX error:|ASSERTION FAILED|\[Error\] \[nineball_cue\]' "$log"
    exit 1
fi
grep '^PASSED Nineball Cue' "$log" || { tail -20 "$log"; exit 1; }
