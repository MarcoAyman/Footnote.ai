#!/usr/bin/env bash
# make models: pull the base models, create the local tags, verify the parameters, print the chat tag digest.
# Idempotent: pulls and creates only what is missing.
set -euo pipefail
cd "$(dirname "$0")/.."

OLLAMA_URL="${OLLAMA_HOST_URL:-http://127.0.0.1:11434}"
CHAT_TAG="qwen3.5:9b-16k"
GEMMA_BASE="gemma4:12b-it-qat"
GEMMA_TAG="gemma4:12b-it-qat-32k"

have() { ollama list | awk 'NR>1 {print $1}' | grep -Fxq "$1"; }
pull() { have "$1" && echo "have $1" || { echo "pulling $1"; ollama pull "$1"; }; }

command -v ollama >/dev/null || { echo "ollama is not installed" >&2; exit 1; }
curl -fsS "$OLLAMA_URL/api/tags" >/dev/null || { echo "ollama is not reachable at $OLLAMA_URL" >&2; exit 1; }

pull qwen3.5:9b
pull qwen3-embedding:0.6b
pull "$GEMMA_BASE"

if have "$CHAT_TAG"; then echo "have $CHAT_TAG"; else
  echo "creating $CHAT_TAG"
  ollama create "$CHAT_TAG" -f config/ollama/qwen3.5-9b-16k.Modelfile
fi

if have "$GEMMA_TAG"; then echo "have $GEMMA_TAG"; else
  echo "creating $GEMMA_TAG"
  tmp="$(mktemp)"; trap 'rm -f "$tmp"' EXIT
  printf 'FROM %s\nPARAMETER num_ctx 32768\n' "$GEMMA_BASE" >"$tmp"
  ollama create "$GEMMA_TAG" -f "$tmp"
fi

# Verify: `ollama show` must report exactly the Modelfile parameters (settings providers.ollama.modelfile_params).
params="$(ollama show "$CHAT_TAG" --parameters)"
for want in "num_ctx 16384" "presence_penalty 0" "temperature 0" "top_k 1" "repeat_penalty 1"; do
  echo "$params" | awk -v w="$want" '{k=$1; $1=""; sub(/^ +/,""); if (k" "$0 == w) f=1} END {exit !f}' \
    || { echo "FAIL: $CHAT_TAG lacks parameter '$want' (ollama rm $CHAT_TAG and rerun)" >&2; exit 1; }
done
echo "parameters OK for $CHAT_TAG"

digest="$(curl -fsS "$OLLAMA_URL/api/tags" | python3 -c '
import json,sys
tag=sys.argv[1]
print(next(m["digest"] for m in json.load(sys.stdin)["models"] if m["name"]==tag))' "$CHAT_TAG")"
echo "$CHAT_TAG digest: $digest"
