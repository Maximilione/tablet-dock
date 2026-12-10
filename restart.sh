#!/bin/bash
# Riavvia il servizio e mostra gli indirizzi per l'iPad.
LABEL="com.22hbg.ipaddeck"
LOG="$HOME/Library/Logs/ipad-deck.log"
launchctl kickstart -k "gui/$(id -u)/$LABEL"
sleep 2
grep -E "^  http" "$LOG" | tail -n 2
