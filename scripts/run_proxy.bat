@echo off
rem LiteLLM proxy with the keys from .env. The bot starts it by itself; use this to see its output.
rem Needs LITELLM_MASTER_KEY in .env, so that the bot and the proxy use the same one.
cd /d "%~dp0.."
python -m src.proxy
