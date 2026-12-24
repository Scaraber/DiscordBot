@echo off
rem One-command start. Examples:
rem   run              (terminal chat; proxy auto-starts)
rem   run --discord    (Discord bot)
rem   run --cli --kernel mock   (offline smoke test, no keys needed)
cd /d "%~dp0"
python -m discordbot %*
