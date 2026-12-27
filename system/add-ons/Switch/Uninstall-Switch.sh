#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Removes the Switch add-on from Batocera. No questions: Switch Manager asks before it runs this.
#
# Always removed: the add-on, the Switch system and its options in EmulationStation, the F1 shortcuts, the boot
#                 service and the downloaded emulators.
# Never touched:  your games (/userdata/roms/switch), /userdata/bios/switch, saves (/userdata/saves/switch;
#                 the emulators keep links to it) and the emulators' own settings.
#
# Options: --keep-emulators    keep the downloaded emulators
#          --remove-settings   also remove the Switch options from batocera.conf (backup kept)
# Ported from Switch 2 for Batocera (github.com/rmach89/Switch-2-for-Batocera).
set -u

main() {
    local USERDATA="${USERDATA:-/userdata}"
    local DEST="$USERDATA/system/add-ons/Switch"
    local ES="$USERDATA/system/configs/emulationstation"
    local CONF="$USERDATA/system/batocera.conf"
    local APPS_USER="$USERDATA/system/.local/share/applications"
    local APPS_SYS="${APPS_SYS:-/usr/share/applications}"
    local SERVICES="$USERDATA/system/services"
    local KEEP_EMU=0 RM_SETTINGS=0
    while (( $# )); do
        case "$1" in
            --keep-emulators) KEEP_EMU=1 ;;
            --remove-settings) RM_SETTINGS=1 ;;
            --yes|-y) ;;
            *) echo "Unknown option: $1"; return 1 ;;
        esac
        shift
    done

    if [[ ! -d "$DEST" && ! -f "$ES/es_systems_switch.cfg" ]]; then
        echo "[Uninstall] The Switch add-on is not installed."
        return 0
    fi

    if [[ -f "$DEST/switch-emuendo.py" ]] && [[ "$(USERDATA="$USERDATA" python3 "$DEST/switch-emuendo.py" --status 2>/dev/null)" == installed ]]; then
        echo "[Uninstall] Removing online play (Emuendo)..."
        USERDATA="$USERDATA" python3 "$DEST/switch-emuendo.py" --remove 2>&1 | sed 's/^/[Uninstall]   /'
    fi

    echo "[Uninstall] Removing the Switch system from EmulationStation..."
    if grep -qs 'add-ons/Switch/' "$ES/es_systems_switch.cfg"; then
        rm -f "$ES/es_systems_switch.cfg" "$ES/es_features_switch.cfg"
    fi

    echo "[Uninstall] Removing the F1 shortcuts and the boot service..."
    [[ -f "$SERVICES/switch" ]] && USERDATA="$USERDATA" APPS_SYS="$APPS_SYS" bash "$SERVICES/switch" stop
    if [[ -f "$SERVICES/switch" ]]; then
        command -v batocera-services >/dev/null 2>&1 && batocera-services disable switch >/dev/null 2>&1
        rm -f "$SERVICES/switch"
    fi
    rm -f "$APPS_USER"/switch-*.desktop
    for l in "$APPS_SYS"/switch-*.desktop; do [[ -L "$l" ]] && rm -f "$l"; done
    rm -f "$USERDATA/roms/switch/_info.txt"
    [[ -f "$DEST/switch.py" ]] && USERDATA="$USERDATA" python3 "$DEST/switch.py" theme-art --remove >/dev/null 2>&1   # theme artwork it added
    [[ -f "$DEST/switch_joycons.py" ]] && python3 "$DEST/switch_joycons.py" stop >/dev/null 2>&1   # Joy-Con joining
    [[ -f "$USERDATA/Switch-for-Batocera/Install-Switch.sh" ]] && rm -rf "$USERDATA/Switch-for-Batocera"   # old package copy
    rm -f "$USERDATA/roms/switch/Switch Apps/"*.switchapp; rmdir "$USERDATA/roms/switch/Switch Apps" 2>/dev/null
    [[ -f "$DEST/switch.py" ]] && USERDATA="$USERDATA" python3 "$DEST/switch.py" es-apps >/dev/null 2>&1   # their gamelist lines

    if (( RM_SETTINGS )) && [[ -f "$CONF" ]]; then
        echo "[Uninstall] Removing the switch options from batocera.conf (backup: batocera.conf.switch-bak)..."
        cp -a "$CONF" "$CONF.switch-bak"
        grep -v -e '^switch\.' -e '^switch\[' "$CONF.switch-bak" > "$CONF.tmp" && mv "$CONF.tmp" "$CONF"
    fi

    if [[ -d "$DEST" ]]; then
        if (( KEEP_EMU )); then
            echo "[Uninstall] Removing the add-on; keeping the emulators in $DEST/emulators"
            find "$DEST" -mindepth 1 -maxdepth 1 ! -name emulators ! -name update-info.json -exec rm -rf {} +
        else
            echo "[Uninstall] Removing $DEST and the emulators..."
            rm -rf "$DEST"
        fi
    fi
    curl -fs http://127.0.0.1:1234/reloadgames >/dev/null 2>&1 || true
    echo "[Uninstall] Done. Kept: your games, saves and the emulators' own settings."
    echo "[Uninstall] Restart EmulationStation to take the Switch system out of the menu."
    return 0
}

# Everything runs inside main(), which bash reads in full first, so the script can delete its own folder.
main "$@"
exit $?
