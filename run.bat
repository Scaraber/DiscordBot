@echo off
rem One-command start. Examples:
rem   run              (terminal chat; proxy auto-starts)
rem   run --discord    (Discord bot)
rem   run --cli --kernel mock   (offline smoke test, no keys needed)
setlocal
cd /d "%~dp0"
rem lets the bot print any character, also when its output goes to a file
set PYTHONUTF8=1
where uv >nul 2>nul
if not errorlevel 1 (
    rem installs or updates the libraries when needed, then starts
    uv run --locked python -m discordbot %*
    exit /b
)
if exist .venv\Scripts\python.exe (
    .venv\Scripts\python.exe -m discordbot %*
    exit /b
)
python -c "import discord, claude_agent_sdk" >nul 2>nul
if not errorlevel 1 (
    python -m discordbot %*
    exit /b
)
echo The bot's libraries are not installed. Run this once, open a new window, and try again:
echo     winget install --id=astral-sh.uv -e
exit /b 1
