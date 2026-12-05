#!/usr/bin/env bash
# Installs or updates the bot on an Ubuntu server and runs it as a service.
# Run from the uploaded folder:  bash deploy/setup.sh
# Safe to run again: that's how you update the bot after changing the code.
set -euo pipefail
cd "$(dirname "$0")/.."

APP_DIR=/opt/ticker-bot
SERVICE=ticker-bot

if [ ! -f .env ] && [ ! -f "$APP_DIR/.env" ]; then
  echo "ERROR: no .env found. Upload your .env (DISCORD_TOKEN, FINNHUB_API_KEY) with the code." >&2
  exit 1
fi

# Small VMs (e.g. Oracle's 1 GB E2.1.Micro): add 1 GB swap so pip installs can't run out of memory
if [ "$(awk '/MemTotal/ {print $2}' /proc/meminfo)" -lt 2000000 ] && ! sudo swapon --show | grep -q .; then
  echo "==> Adding 1 GB swap (small VM)"
  sudo fallocate -l 1G /swapfile
  sudo chmod 600 /swapfile
  sudo mkswap /swapfile >/dev/null
  sudo swapon /swapfile
  grep -q '^/swapfile ' /etc/fstab || echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
fi

echo "==> Installing Python"
sudo apt-get update -qq
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq python3 python3-venv python3-pip >/dev/null

echo "==> Creating service user and app folder"
id tickerbot >/dev/null 2>&1 || sudo useradd --system --home-dir "$APP_DIR" --shell /usr/sbin/nologin tickerbot
sudo mkdir -p "$APP_DIR"
sudo cp bot.py quotes.py requirements.txt "$APP_DIR"/
[ -f .env ] && sudo cp .env "$APP_DIR/.env"

echo "==> Installing Python packages (first run takes a few minutes)"
[ -x "$APP_DIR/.venv/bin/python" ] || sudo python3 -m venv "$APP_DIR/.venv"
sudo "$APP_DIR/.venv/bin/pip" install -q --upgrade pip
sudo "$APP_DIR/.venv/bin/pip" install -q -r "$APP_DIR/requirements.txt"

sudo chown -R tickerbot:tickerbot "$APP_DIR"
sudo chmod 600 "$APP_DIR/.env"

echo "==> Starting the service"
sudo cp deploy/ticker-bot.service /etc/systemd/system/$SERVICE.service
sudo systemctl daemon-reload
sudo systemctl enable "$SERVICE" >/dev/null
STARTED="$(date '+%Y-%m-%d %H:%M:%S')"
sudo systemctl restart "$SERVICE"

echo "==> Waiting for the bot to log in"
for _ in $(seq 1 30); do
  if sudo journalctl -u "$SERVICE" --since "$STARTED" --no-pager | grep -q "Logged in as"; then
    sudo journalctl -u "$SERVICE" --since "$STARTED" --no-pager | grep "Logged in as" | tail -n 1
    echo "==> Done. The bot is running and will restart on reboot or crash."
    exit 0
  fi
  sleep 2
done
echo "The bot didn't report a login within 60 seconds. Recent log:" >&2
sudo journalctl -u "$SERVICE" -n 30 --no-pager >&2
exit 1
