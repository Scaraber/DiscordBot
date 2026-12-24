#!/usr/bin/env bash
# One-command start: ./run.sh [--cli|--discord] [--kernel mock]
cd "$(dirname "$0")"
python3 -m discordbot "$@"
