@echo off
rem LiteLLM proxy — the model & key rotation plane. Keep this running beside the bot.
cd /d "%~dp0.."
litellm --config config\models.yaml --port 4000
