#!/usr/bin/env bash
# Starts the Quiz App and opens it in your browser.
cd "$(dirname "$0")" || exit 1
PY=""
for c in python3 python py; do
  if command -v "$c" >/dev/null 2>&1; then
    if "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3,8) else 1)' 2>/dev/null; then
      PY="$c"; break
    fi
  fi
done
if [ -z "$PY" ]; then
  echo "Python 3.8 or newer is required. Install it from https://www.python.org/downloads/"
  exit 1
fi
exec "$PY" server.py "$@"
