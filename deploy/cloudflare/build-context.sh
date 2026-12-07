#!/usr/bin/env bash
# Fills deploy/cloudflare/context/ with exactly what the image needs: the package's code, the public
# reference scores and the trained classifier. The weights live outside Git in RAW_DATA_DIR.
#
#   ./build-context.sh                            public reference only
#   ./build-context.sh --with-private-reference   also the private human reference (scores only)
#
# The private reference is one writer's score list. Add it only when its owner has agreed.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
repo="$(cd "$here/../.." && pwd)"
with_private=false
case "${1:-}" in
  "") ;;
  --with-private-reference) with_private=true ;;
  *) echo "usage: $0 [--with-private-reference]" >&2; exit 2 ;;
esac

raw="${RAW_DATA_DIR:-}"
if [[ -z "$raw" && -f "$repo/.env" ]]; then
  raw="$(sed -n 's/^RAW_DATA_DIR=//p' "$repo/.env" | tail -1)"
fi
raw="${raw:-$repo/raw}"
model="$raw/models/mirrors"
weights=(config.json model.safetensors tokenizer.json tokenizer_config.json)
for file in "${weights[@]}"; do
  [[ -f "$model/$file" ]] || { echo "missing $model/$file; train or fetch the classifier first" >&2; exit 1; }
done

context="$here/context"
rm -rf "$context"
mkdir -p "$context/src/detecteval" "$context/results" "$context/data/models/mirrors"
cp "$repo"/src/detecteval/*.py "$context/src/detecteval/"
cp "$repo/results/calibration.json" "$context/results/"
for file in "${weights[@]}"; do cp "$model/$file" "$context/data/models/mirrors/"; done
if $with_private; then
  [[ -f "$raw/private/calibration.json" ]] || { echo "no private reference at $raw/private" >&2; exit 1; }
  mkdir -p "$context/data/private"
  cp "$raw/private/calibration.json" "$context/data/private/"
fi

# The server in the image does not run as root, and the weights are often kept readable by their owner only.
chmod -R a+rX "$context"

# Nothing else may ride along into the image.
allowed='^(src/detecteval/[a-z_]+\.py|results/calibration\.json|data/models/mirrors/(config|tokenizer|tokenizer_config)\.json|data/models/mirrors/model\.safetensors'
$with_private && allowed+='|data/private/calibration\.json'
allowed+=')$'
unexpected="$(cd "$context" && find . -type f | sed 's|^\./||' | grep -Ev "$allowed" || true)"
if [[ -n "$unexpected" ]]; then
  rm -rf "$context"
  echo "refusing to build: unexpected files for the image:" >&2
  echo "$unexpected" >&2
  exit 1
fi
echo "context ready at $context ($(du -sh "$context" | cut -f1)); private reference: $with_private"
