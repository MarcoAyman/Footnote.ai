#!/usr/bin/env bash
# Honesty gate: banned claims in README.md and web/src/content/ (word-boundary grep). Missing files pass.
set -u
cd "$(git rev-parse --show-toplevel)"
targets=()
[ -f README.md ] && targets+=(README.md)
[ -d web/src/content ] && targets+=(web/src/content)
if [ "${#targets[@]}" -eq 0 ]; then echo "honesty: nothing to scan"; exit 0; fi

fail=0
for re in '\bproduction\b' '\bdeployed\b' '\bcustomers\b'; do
  grep -rnIiE -e "$re" "${targets[@]}" && fail=1
done
for lit in 'enterprise-grade' 'MRR@10 0.84' '66/66' '13/13'; do
  grep -rnIiF -e "$lit" "${targets[@]}" && fail=1
done
[ "$fail" -eq 0 ] && echo "honesty: clean"
exit "$fail"
