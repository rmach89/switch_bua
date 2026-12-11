#!/bin/bash
# Updater as launched from Ports / F1 (inside a fullscreen xterm).
. "$(dirname "$(readlink -f "$0")")/common.sh"
clear
echo "=== Switch Emulator Updater ==="
echo
"$ADDON_BIN/update.sh"; rc=$?
echo
if [ $rc = 0 ]; then echo "All emulators are up to date."; else echo "Some updates failed - see $ADDON_LOG/addon.log"; fi
echo; echo "Closing in 8 seconds..."; sleep 8
