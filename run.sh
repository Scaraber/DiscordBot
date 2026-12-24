#!/usr/bin/env bash
# One-command start: ./run.sh [--cli|--discord] [--kernel mock]
cd "$(dirname "$0")" || exit 1
if command -v uv >/dev/null; then
    exec uv run --locked python -m src.main "$@"
fi
exec python3 -m src.main "$@"
