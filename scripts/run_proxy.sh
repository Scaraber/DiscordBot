#!/usr/bin/env bash
# LiteLLM proxy with the keys from .env. The bot starts it by itself; use this to see its output.
# Needs LITELLM_MASTER_KEY in .env, so that the bot and the proxy use the same one.
cd "$(dirname "$0")/.."
python3 -m src.proxy
