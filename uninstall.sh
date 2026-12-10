#!/bin/bash
# Ferma e rimuove il servizio iPad Deck. I file della cartella restano.
LABEL="com.22hbg.ipaddeck"
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
rm -f "$HOME/Library/LaunchAgents/$LABEL.plist"
echo "Servizio iPad Deck rimosso."
