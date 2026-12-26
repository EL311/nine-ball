#!/usr/bin/env bash
set -eu
root="$(cd "$(dirname "$0")" && pwd)"
kit="${ISAAC_ROOT:-$HOME/isaacsim}"
export ISAAC_ROOT="$kit"
font="/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
args=(--/app/viewport/usdcontext-/scene/cameras/visible=false --/app/viewport/defaults/guide/grid/visible=false --/isaac/startup/create_new_stage=false --ext-folder "$root/exts" --enable nineball.cue "--/exts/nineball.cue/scene=$root/NineBall.usd")
if [[ -f "$font" && "${NINEBALL_LANG:-zh}" = zh ]]; then
    args+=("--/app/font/customFontPath=$font" "--/app/font/customRegionFiles=[$root/exts/nineball.cue/config/characters.txt]" --/exts/nineball.cue/zh=true)
fi
exec "$kit/isaac-sim.sh" "${args[@]}" "$@"
