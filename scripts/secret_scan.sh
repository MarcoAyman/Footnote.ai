#!/usr/bin/env bash
# Secret gate: gitleaks over full history (Docker, if available) + token-prefix grep over tracked files.
# Prints file:line only, never the matched text.
set -u
cd "$(git rev-parse --show-toplevel)"
fail=0

if command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1; then
  if ! docker run --rm -v "$PWD:/repo" zricethezav/gitleaks:latest git /repo --redact --no-banner >/dev/null 2>&1; then
    echo "secret-scan: gitleaks reported findings (run it manually for details)" >&2
    fail=1
  fi
else
  echo "secret-scan: docker not available, gitleaks skipped (CI runs it)" >&2
fi

# Prefix regexes are assembled from parts so this file never matches itself.
p1='nvapi-''[A-Za-z0-9_-]{20,}'
p2='gsk_''[A-Za-z0-9]{20,}'
hits=$(git ls-files -z | xargs -0 -r grep -HnIEo -e "$p1" -e "$p2" 2>/dev/null | cut -d: -f1,2 | sort -u)
if [ -n "$hits" ]; then
  echo "secret-scan: token-like strings at:" >&2
  echo "$hits" >&2
  fail=1
fi

[ "$fail" -eq 0 ] && echo "secret-scan: clean"
exit "$fail"
