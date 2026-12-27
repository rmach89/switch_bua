#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Switch for Batocera - one-line uninstaller.
#
#   curl -fsSL https://raw.githubusercontent.com/rmach89/switch_bua/main/uninstall.sh | bash
#
# Options go after "bash -s --":
#   --keep-emulators    keep the downloaded emulators
#   --remove-settings   also remove the Switch options from batocera.conf (a backup is kept)
#
# Removes the add-on, the Switch system and its options in EmulationStation, the F1 shortcuts and the boot service.
# Your games, saves, mods, save backups, updates and DLC, /userdata/bios/switch and the emulators' own settings stay.
#
# Run from BUA (Batocera Unofficial Add-ons), it asks in BUA's window whether to remove the batocera.conf options
# too (BUA's --ignore-warning answers Yes), and restarts EmulationStation at the end the way BUA expects.
set -u

USERDATA="${USERDATA:-/userdata}"
DEST="$USERDATA/system/add-ons/Switch"
say() { printf '[Switch uninstall] %s\n' "$*"; }
# BUA runs uninstallers with its own dialog (a function writing to its window)
from_bua() { declare -F dialog >/dev/null 2>&1; }

ARGS=()
IGNORE_WARNING=0
while (( $# )); do
    case "$1" in
        --keep-emulators|--remove-settings) ARGS+=("$1") ;;
        --ignore-warning) IGNORE_WARNING=1 ;;
        *) say "Unknown option: $1"; exit 1 ;;
    esac
    shift
done

if [[ ! -f "$DEST/Uninstall-Switch.sh" ]]; then
    if [[ -f /userdata/system/rgs.version ]]; then
        say "Team Pixn comes with Switch: there is no Switch for Batocera add-on to uninstall."
    else
        say "Switch for Batocera is not installed."
    fi
    exit 0
fi

if from_bua && [[ " ${ARGS[*]} " != *" --remove-settings "* ]]; then
    if (( IGNORE_WARNING )) || { dialog --title "Switch for Batocera" --yesno \
            "Also remove your Switch options from batocera.conf (emulator choices and settings)?\n\nA backup is kept. Your games, saves, mods and updates and DLC are never removed." \
            10 64 </dev/tty >/dev/tty; } 2>/dev/null; then
        ARGS+=(--remove-settings)
    fi
    clear >/dev/tty 2>/dev/null || true
fi

# the uninstaller removes its own folder, so it runs from a copy
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
cp "$DEST/Uninstall-Switch.sh" "$TMP/"
USERDATA="$USERDATA" bash "$TMP/Uninstall-Switch.sh" "${ARGS[@]}" && rc=0 || rc=$?
(( rc == 0 )) || { say "Uninstall stopped (status $rc)."; exit "$rc"; }

if from_bua; then
    # BUA catches killall -9 and restarts EmulationStation when BUA closes, so the Switch system goes away
    killall -9 emulationstation 2>/dev/null || true
else
    curl -fs http://127.0.0.1:1234/reloadgames >/dev/null 2>&1 || true
    say "Done. Restart EmulationStation (Main menu > Quit > Restart EmulationStation) to finish."
fi
