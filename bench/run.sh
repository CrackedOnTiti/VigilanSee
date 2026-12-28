#!/bin/sh
set -eu
if ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then
    echo "The benchmark runner requires Python 3.11 or newer." >&2
    exit 1
fi
exec python3 -B "$(dirname "$0")/run.py" "$@"
