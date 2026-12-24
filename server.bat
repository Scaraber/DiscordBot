@echo off
rem Controls the bot's server (see deploy\oracle\README.md). Run without arguments for the list.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0deploy\server.ps1" %*
