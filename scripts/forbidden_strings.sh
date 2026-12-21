#!/usr/bin/env bash
# Forbidden-strings gate. Patterns come from .forbidden-patterns (git-ignored) or env FORBIDDEN_PATTERNS.
# Output is file:line (and "commit <sha>") only; neither the match nor the pattern is ever printed.
set -u
cd "$(git rev-parse --show-toplevel)"
PATTERNS_FILE="${PATTERNS_FILE:-}"
tmp=""
cleanup() { [ -n "$tmp" ] && rm -f "$tmp"; }
trap cleanup EXIT

if [ -z "$PATTERNS_FILE" ]; then
  if [ -f .forbidden-patterns ]; then
    PATTERNS_FILE=.forbidden-patterns
  elif [ -n "${FORBIDDEN_PATTERNS:-}" ]; then
    tmp=$(mktemp)
    printf '%s\n' "$FORBIDDEN_PATTERNS" > "$tmp"
    PATTERNS_FILE="$tmp"
  fi
fi

if [ -z "$PATTERNS_FILE" ] || [ ! -s "$PATTERNS_FILE" ]; then
  if [ -n "${FORBIDDEN_SKIP_REASON:-}" ]; then
    echo "forbidden-strings: SKIPPED ($FORBIDDEN_SKIP_REASON)"
    exit 0
  fi
  echo "forbidden-strings: no pattern source (.forbidden-patterns or FORBIDDEN_PATTERNS); failing closed" >&2
  exit 1
fi

# Drop blank lines (an empty pattern would match everything).
clean=$(mktemp); trap 'rm -f "$clean"; cleanup' EXIT
grep -v '^[[:space:]]*$' "$PATTERNS_FILE" > "$clean"
[ -s "$clean" ] || { echo "forbidden-strings: pattern list is empty; failing closed" >&2; exit 1; }

fail=0
# Generated from public official indexes: matched on whole words only, because
# a short private name can sit inside a long German compound in a law title.
WHOLE_WORD_FILES="config/lexicon.yaml"
files=$(git ls-files -z | grep -zvxF -e "$WHOLE_WORD_FILES" | xargs -0 -r grep -HnIiF -f "$clean" 2>/dev/null | cut -d: -f1,2)
for f in $WHOLE_WORD_FILES; do
  [ -f "$f" ] || continue
  hit=$(grep -HnIiwF -f "$clean" "$f" 2>/dev/null | cut -d: -f1,2)
  files=$(printf '%s\n%s' "$files" "$hit" | sed '/^$/d')
done
if [ -n "$files" ]; then
  echo "forbidden-strings: hits in files:" >&2
  echo "$files" >&2
  fail=1
fi
if git rev-parse HEAD >/dev/null 2>&1; then
  for sha in $(git log --format=%H --all); do
    if git log -1 --format=%B "$sha" | grep -qIiF -f "$clean"; then
      echo "commit $sha" >&2
      fail=1
    fi
  done
fi
[ "$fail" -eq 0 ] && echo "forbidden-strings: clean"
exit "$fail"
