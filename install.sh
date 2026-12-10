#!/bin/bash
# Installa iPad Deck come servizio che parte da solo all'accesso al Mac.
set -euo pipefail

DIR="$(cd "$(dirname "$0")" && pwd)"
LABEL="com.22hbg.ipaddeck"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
LOG="$HOME/Library/Logs/ipad-deck.log"

PY="$(command -v python3 || true)"
if [ -z "$PY" ]; then
  echo "python3 non trovato. Esegui: xcode-select --install, poi rilancia questo script."
  exit 1
fi
if ! "$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 7) else 1)'; then
  echo "Serve Python 3.7 o successivo. Trovato: $("$PY" --version)"
  exit 1
fi

mkdir -p "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"

cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>$PY</string>
    <string>$DIR/server.py</string>
  </array>
  <key>WorkingDirectory</key><string>$DIR</string>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardOutPath</key><string>$LOG</string>
  <key>StandardErrorPath</key><string>$LOG</string>
</dict>
</plist>
EOF

launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"

sleep 2
echo "Servizio installato. Indirizzi per l'iPad:"
grep -E "^  http" "$LOG" | tail -n 2 || echo "(controlla $LOG)"
