#!/usr/bin/env bash
# Installation sous Linux ou macOS + démarrage automatique à l'ouverture de session.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip >/dev/null
.venv/bin/python -m pip install -r requirements.txt
[ -f config.toml ] || .venv/bin/python -m homesurv init

if [ "$(uname)" = "Darwin" ]; then
  PLIST="$HOME/Library/LaunchAgents/com.homesurveillance.plist"
  mkdir -p "$(dirname "$PLIST")"
  cat > "$PLIST" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.homesurveillance</string>
  <key>ProgramArguments</key><array>
    <string>$ROOT/.venv/bin/python</string><string>-m</string><string>homesurv</string>
  </array>
  <key>WorkingDirectory</key><string>$ROOT</string>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
</dict></plist>
PL
  launchctl unload "$PLIST" 2>/dev/null || true
  launchctl load "$PLIST"
  echo "Service launchd installé. Autorisez l'accès à la caméra si macOS le demande."
else
  UNIT="$HOME/.config/systemd/user/home-surveillance.service"
  mkdir -p "$(dirname "$UNIT")"
  cat > "$UNIT" <<UN
[Unit]
Description=Vidéosurveillance webcam
After=network-online.target

[Service]
WorkingDirectory=$ROOT
ExecStart=$ROOT/.venv/bin/python -m homesurv
Restart=always
RestartSec=10

[Install]
WantedBy=default.target
UN
  systemctl --user daemon-reload
  systemctl --user enable --now home-surveillance.service
  loginctl enable-linger "$USER" 2>/dev/null || true
  echo "Service systemd installé : systemctl --user status home-surveillance"
fi
echo "Ouvrez http://localhost:8000 pour vérifier."
