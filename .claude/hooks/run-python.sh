#!/usr/bin/env bash
# Fluent Python launcher.
#
# Runs Python with the arguments it was given, using the first interpreter
# that really is Python 3.8+: python3, then python, then "py -3". Each one is
# probed by running it, which skips the Windows Store "python3" stub (it is
# on PATH but only prints "Python was not found").
#
# Usage: bash run-python.sh <script.py | -c code> [args...]
# stdin, stdout, stderr and the exit code pass through unchanged.

for candidate in "python3" "python" "py -3"; do
  read -r cmd flag <<<"$candidate"
  command -v "$cmd" >/dev/null 2>&1 || continue
  if $cmd $flag -c 'import sys; sys.exit(sys.version_info < (3, 8))' </dev/null >/dev/null 2>&1; then
    export PYTHONUTF8=1
    exec $cmd $flag "$@"
  fi
done

echo "[Fluent] Python 3.8+ not found. Install it from https://www.python.org/downloads/ (tried: python3, python, py -3)." >&2
exit 127
