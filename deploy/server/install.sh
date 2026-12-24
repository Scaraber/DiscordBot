#!/usr/bin/env bash
# Installs or updates the bot as a locked-down service on Ubuntu 24.04 or newer.
# Expects this repository at /opt/discordbot. Safe to run again; run as root.
set -euo pipefail

APP=/opt/discordbot
STATE=/var/lib/discordbot
UNITS=(discordbot discordbot-admin discordbot-backup)
UV_VERSION=0.11.32

log() { echo "[install] $*"; }

[[ $EUID -eq 0 ]] || { echo "run as root: sudo $0" >&2; exit 1; }
[[ -f $APP/uv.lock ]] || { echo "the repository must be at $APP" >&2; exit 1; }

install_uv() {
    [[ "$(/usr/local/bin/uv --version 2>/dev/null)" == "uv $UV_VERSION"* ]] && return
    local arch sha tmp
    arch=$(uname -m)
    case $arch in
        aarch64) sha=4d4fa08d95b06642e5800df6a22bd71455f23f988269e18da2847971d8c0bf31 ;;
        x86_64)  sha=aab924fd522efd06f1c5f3b93a243864fc453132c94b2dc49f1371b528a4b967 ;;
        *) echo "unsupported processor: $arch" >&2; exit 1 ;;
    esac
    tmp=$(mktemp -d)
    curl -fsSL --retry 5 --retry-all-errors -o "$tmp/uv.tar.gz" \
        "https://github.com/astral-sh/uv/releases/download/$UV_VERSION/uv-$arch-unknown-linux-gnu.tar.gz"
    echo "$sha  $tmp/uv.tar.gz" | sha256sum --check --quiet
    tar -xzf "$tmp/uv.tar.gz" -C "$tmp" --strip-components=1
    install -m 0755 "$tmp/uv" /usr/local/bin/uv
    rm -rf "$tmp"
}

log "system packages"
export DEBIAN_FRONTEND=noninteractive
apt-get -o DPkg::Lock::Timeout=300 -qq update
apt-get -o DPkg::Lock::Timeout=300 -qq install -y ca-certificates curl git python3 unattended-upgrades >/dev/null

log "bot user and folders"
# The bot reads the code but can never change it.
chown -R root:root "$APP"
chmod -R go-w,a+rX "$APP"
id discordbot &>/dev/null || useradd --system --home-dir "$STATE" --shell /usr/sbin/nologin discordbot
install -d -o discordbot -g discordbot -m 0700 "$STATE"
# Inside $STATE only the bot's user writes, never root: a hijacked bot could plant links there.
# Bundled personas: add new ones, never overwrite what the bot or its owner changed.
runuser -u discordbot -- bash -euo pipefail -c '
    umask 077
    cd "$1"
    mkdir -p .discord-bot data/personas backups
    for persona in "$2"/data/personas/*/; do
        target=data/personas/$(basename "$persona")
        [[ -e $target ]] || cp -R "$persona" "$target"
    done
' _ "$STATE" "$APP"

log "secret for the encrypted key database"
if [[ ! -s /etc/discord-bot/master.key ]]; then
    install -d -m 0700 /etc/discord-bot
    # made once and never replaced: saved keys cannot be read without it
    (umask 077; head -c 48 /dev/urandom | base64 -w 0 > /etc/discord-bot/master.key)
fi

log "libraries (exact versions from uv.lock, prebuilt only)"
install_uv
(cd "$APP" && UV_PYTHON_DOWNLOADS=never UV_COMPILE_BYTECODE=1 UV_CACHE_DIR=/var/cache/discordbot-uv \
    uv sync --quiet --locked --no-dev --no-build --python /usr/bin/python3)
chmod -R go-w,a+rX "$APP/.venv"

log "automatic security updates"
cat > /etc/apt/apt.conf.d/60discordbot <<'CONF'
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
Unattended-Upgrade::Automatic-Reboot "true";
Unattended-Upgrade::Automatic-Reboot-Time "04:30";
CONF

log "log retention"
install -d /etc/systemd/journald.conf.d
cat > /etc/systemd/journald.conf.d/discordbot.conf <<'CONF'
# The bot's log quotes the start of chat messages, so it is not kept for long.
[Journal]
SystemMaxUse=200M
MaxRetentionSec=14day
CONF
systemctl restart systemd-journald

if [[ -d /etc/ssh/sshd_config.d ]]; then
    log "SSH: keys only, no root, forwarding only to the admin page"
    cat > /etc/ssh/sshd_config.d/00-discordbot.conf <<'CONF'
PermitRootLogin no
PasswordAuthentication no
KbdInteractiveAuthentication no
AuthenticationMethods publickey
MaxAuthTries 3
LoginGraceTime 20
X11Forwarding no
AllowAgentForwarding no
PermitTunnel no
GatewayPorts no
AllowTcpForwarding local
PermitOpen 127.0.0.1:4100
CONF
    install -d -m 0755 /run/sshd      # sshd -t needs it; missing until the first SSH login
    if sshd -t; then
        systemctl try-reload-or-restart ssh
    else
        rm /etc/ssh/sshd_config.d/00-discordbot.conf
        echo "[install] sshd refused the stricter settings, so they were not applied" >&2
        exit 1
    fi
fi

log "services"
for unit in "${UNITS[@]}"; do
    install -m 0644 "$APP/deploy/server/$unit.service" /etc/systemd/system/
    install -d "/etc/systemd/system/$unit.service.d"
    install -m 0644 "$APP/deploy/server/sandbox.conf" "/etc/systemd/system/$unit.service.d/"
done
install -m 0644 "$APP/deploy/server/discordbot-backup.timer" /etc/systemd/system/
install -m 0755 "$APP/deploy/server/discordbotctl" /usr/local/sbin/discordbotctl
systemctl daemon-reload
systemctl enable --quiet discordbot.service
systemctl enable --quiet --now discordbot-backup.timer
systemctl restart discordbot.service      # skipped by systemd until the keys are there

log "done"
