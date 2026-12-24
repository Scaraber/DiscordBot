# Controls the bot's server from Windows. Run it through server.bat in the main folder.
# Works with the PowerShell and SSH that ship with Windows 10 and 11.
param(
    [string]$Command = 'help',
    [string]$Value = ''
)

$ErrorActionPreference = 'Stop'
$Private = Join-Path $HOME '.discord-bot'                     # same folder the bot keeps keys in
$KeyFile = Join-Path (Join-Path $HOME '.ssh') 'discordbot_ed25519'
$AddressFile = Join-Path $Private 'server.txt'
$Repo = Split-Path $PSScriptRoot -Parent

function Show-Help {
    Write-Host @'
First time:
  server new-key             make the SSH key that opens the server, print its public half
  server connect ADDRESS     remember the server and check the connection
  server keys                send your .env (Discord token, AI keys) to the server

Later:
  server status              is the bot running
  server logs                follow the bot's log (Ctrl+C to stop)
  server admin               open the private admin page (Ctrl+C to close it)
  server update              install the newest version of the bot
  server restart             restart the bot (also: stop, start)
  server backup              save a copy of the server's data in the backups folder
  server restore FILE        put a backup back on the server
  server shell               open a command line on the server
'@
}

function Stop-WithMessage([string]$Message) {
    Write-Host $Message -ForegroundColor Red
    exit 1
}

function Get-Address {
    if (-not (Test-Path $AddressFile)) { Stop-WithMessage 'No server yet. Run: server connect ADDRESS' }
    return (Get-Content $AddressFile -TotalCount 1).Trim()
}

function Get-SshOptions {
    return @('-i', $KeyFile, '-o', 'IdentitiesOnly=yes', '-o', 'UserKnownHostsFile=~/.discord-bot/known_hosts',
        '-o', 'ConnectTimeout=15', '-o', 'ServerAliveInterval=30')
}

function Invoke-Server([string]$Remote, [string[]]$Extra = @()) {
    $options = Get-SshOptions
    $target = @("ubuntu@$(Get-Address)")
    if ($Remote) { $target += $Remote }           # no double quotes in it: PowerShell 5 drops them
    & ssh @options @Extra @target
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

function Copy-Files([string]$From, [string]$To) {
    $options = Get-SshOptions
    & scp @options $From $To
    if ($LASTEXITCODE -ne 0) { Stop-WithMessage 'Copying failed.' }
}

function New-Key {
    if (-not (Test-Path $KeyFile)) {
        New-Item -ItemType Directory -Force (Split-Path $KeyFile) | Out-Null
        Write-Host 'Choose a passphrase. It protects the key if someone gets into this PC.'
        & ssh-keygen -t ed25519 -a 100 -C discordbot -f $KeyFile
        if ($LASTEXITCODE -ne 0) { Stop-WithMessage 'No key was made.' }
    }
    Write-Host "`nPaste this line into Oracle's 'SSH public key' box:`n"
    Get-Content "$KeyFile.pub"
}

function Connect-Server([string]$Address) {
    if ($Address -notmatch '^[A-Za-z0-9][A-Za-z0-9.-]*$') { Stop-WithMessage 'Use: server connect ADDRESS' }
    if (-not (Test-Path $KeyFile)) { Stop-WithMessage 'Run this first: server new-key' }
    New-Item -ItemType Directory -Force $Private | Out-Null
    Set-Content -Path $AddressFile -Value $Address -Encoding ASCII
    Invoke-Server 'cloud-init status --wait >/dev/null; sudo discordbotctl status'
}

function Send-Keys {
    $env1 = Join-Path $Private '.env'
    $env2 = Join-Path $Repo '.env'
    $file = if (Test-Path $env1) { $env1 } elseif (Test-Path $env2) { $env2 } else { '' }
    if (-not $file) { Stop-WithMessage "No keys file found. Put your keys in $env1 (see .env.example), or enter them on the server's own page: server admin" }
    Write-Host "Sending $file"
    Write-Host 'Stop the bot on this PC while the server runs it, or it will answer twice.'
    $address = Get-Address
    Copy-Files $file "ubuntu@${address}:.discordbot-keys"
    Invoke-Server 'sudo discordbotctl import-keys ~/.discordbot-keys'
}

function Save-Backup {
    $folder = Join-Path $Repo 'backups'
    New-Item -ItemType Directory -Force $folder | Out-Null
    $address = Get-Address
    Invoke-Server 'umask 077; f=$(sudo discordbotctl backup) && sudo cat $f > .discordbot-backup'
    $target = Join-Path $folder ('server-{0:yyyyMMdd-HHmmss}.tar.gz' -f (Get-Date))
    Copy-Files "ubuntu@${address}:.discordbot-backup" $target
    Invoke-Server 'rm -f .discordbot-backup'
    Write-Host "Saved $target"
}

function Restore-Backup([string]$File) {
    if (-not $File -or -not (Test-Path $File)) { Stop-WithMessage 'Use: server restore FILE' }
    $address = Get-Address
    Copy-Files $File "ubuntu@${address}:.discordbot-restore"
    Invoke-Server 'sudo discordbotctl restore ~/.discordbot-restore; r=$?; rm -f .discordbot-restore; exit $r'
}

switch ($Command) {
    'new-key' { New-Key }
    'connect' { Connect-Server $Value }
    'keys' { Send-Keys }
    'status' { Invoke-Server 'sudo discordbotctl status' }
    'logs' { Invoke-Server 'sudo discordbotctl logs' @('-t') }
    'admin' {
        # the page listens on the server's own 127.0.0.1; this carries it to the same port here
        Invoke-Server 'sudo discordbotctl admin' @('-t', '-o', 'ExitOnForwardFailure=yes', '-L', '127.0.0.1:4100:127.0.0.1:4100')
    }
    'update' {
        if ($Value -and $Value -notmatch '^[A-Za-z0-9._][A-Za-z0-9._/-]*$') { Stop-WithMessage 'Not a version name.' }
        Invoke-Server "sudo discordbotctl update $Value"
    }
    { $_ -in 'restart', 'stop', 'start' } { Invoke-Server "sudo discordbotctl $Command" }
    'backup' { Save-Backup }
    'restore' { Restore-Backup $Value }
    'shell' { Invoke-Server '' @('-t') }
    default { Show-Help }
}
