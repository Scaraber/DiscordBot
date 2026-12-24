@echo off
rem LiteLLM proxy — the model & key rotation plane. Keep this running beside the bot.
cd /d "%~dp0.."
litellm --config config\models.yaml --host 127.0.0.1 --port 4000
