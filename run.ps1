# PowerShell wrapper: .\run.ps1 --cli   |   .\run.ps1 --discord   |   .\run.ps1 --cli --kernel mock
Set-Location $PSScriptRoot
python -m src.main @args
