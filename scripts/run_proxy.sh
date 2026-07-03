#!/usr/bin/env bash
# LiteLLM proxy — the model & key rotation plane. Keep this running beside the bot.
cd "$(dirname "$0")/.."
litellm --config config/models.yaml --port 4000
