#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Makes the F1 menu shortcuts: one per installed emulator (Eden asks which of its builds) and Switch Manager, and
# the same entries in EmulationStation's Switch list, in its "Switch Apps" folder (.switchapp files).
# Run by the installer and after emulator updates; safe to run any time.
set -u
USERDATA="${USERDATA:-/userdata}"
DEST="${SWITCH_ADDON_DIR:-$USERDATA/system/add-ons/Switch}"
APPS_USER="$USERDATA/system/.local/share/applications"
APPS_SYS="${APPS_SYS:-/usr/share/applications}"
ICONS="$DEST/assets"
APPS_ES="$USERDATA/roms/switch/Switch Apps"
# entries turned off in Switch Manager > Settings > Switch Apps in EmulationStation (es_apps_hidden=id,id in switch.conf)
HIDDEN=",$(sed -n 's/^[[:space:]]*es_apps_hidden[[:space:]]*=[[:space:]]*//p' "$DEST/switch.conf" 2>/dev/null | tail -n 1 | tr -d ' '),"

desktop() {   # desktop <id> <name> <comment> <exec> <icon>
    cat > "$APPS_USER/switch-$1.desktop" <<DESKTOP
[Desktop Entry]
Version=1.0
Type=Application
Name=$2
Comment=$3
Exec=$4
Icon=$5
StartupWMClass=switch-$1
Terminal=false
Categories=Game;batocera.linux;
DESKTOP
    chmod +x "$APPS_USER/switch-$1.desktop"
    # the same entry in EmulationStation (unless turned off): switch-launch.py opens what the file names
    [[ "$HIDDEN" == *",$1,"* ]] || printf '%s\n' "${6:-$1}" > "$APPS_ES/$2.switchapp"
}
# The emulator's own icon (taken from its download by switch.py), else the add-on's picture.
icon() {   # icon <fallback name> <build...>
    local fallback="$1" b found; shift
    for b in "$@"; do
        found="$(USERDATA="$USERDATA" SWITCH_ADDON_DIR="$DEST" python3 "$DEST/switch.py" icon "$b" 2>/dev/null)"
        [[ -n "$found" ]] && { printf '%s' "$found"; return; }
    done
    printf '%s' "$ICONS/icon-$fallback.png"
}
have() { [[ -n "$(USERDATA="$USERDATA" SWITCH_ADDON_DIR="$DEST" python3 "$DEST/switch.py" executable "$1" 2>/dev/null)" ]]; }

mkdir -p "$APPS_USER" "$APPS_ES"
rm -f "$APPS_USER"/switch-*.desktop "$APPS_ES"/*.switchapp
if have eden || have eden_pgo || have eden_nightly; then
    desktop eden "Eden" "Open Eden (Stable, PGO or Nightly)" "$DEST/switch-open.sh eden" "$ICONS/icon-eden.png"   # the add-on's own Eden picture
    # the home menu is an EmulationStation entry only (not in F1)
    [[ "$HIDDEN" == *",home,"* ]] || printf 'home\n' > "$APPS_ES/Switch Home Menu.switchapp"
fi
{ have ryujinx || have ryujinx_emuendo; } && desktop ryujinx "Ryujinx" "Open Ryujinx" "$DEST/switch-open.sh ryujinx" "$ICONS/icon-ryujinx.png"   # the add-on's own Ryujinx picture
have citron_neo && desktop citron "Citron Neo" "Open Citron Neo" "$DEST/switch-open.sh citron" "$ICONS/icon-citron.png"   # the add-on's own Citron Neo picture
have nxemu      && desktop nxemu "NxEmu" "Open NxEmu" "$DEST/switch-open.sh nxemu" "$ICONS/icon-nxemu.png"
have sudachi    && desktop sudachi "Sudachi" "Open Sudachi" "$DEST/switch-open.sh sudachi" "$ICONS/icon-sudachi.png"
have suyu       && desktop suyu "Suyu" "Open Suyu" "$DEST/switch-open.sh suyu" "$ICONS/icon-suyu.png"
if have yuzu || have yuzu_ea; then
    desktop yuzu "Yuzu" "Open Yuzu (mainline or Early Access)" "$DEST/switch-open.sh yuzu" "$ICONS/icon-yuzu.png"
fi
desktop manager "Switch Manager" "Updates, settings and uninstall for Switch" "python3 $DEST/switch-manager" \
    "$ICONS/icon-manager.png"

# with every entry turned off, the folder goes too
rmdir "$APPS_ES" 2>/dev/null
# the Switch Apps entries' artwork and descriptions in EmulationStation's Switch list
USERDATA="$USERDATA" SWITCH_ADDON_DIR="$DEST" python3 "$DEST/switch.py" es-apps >/dev/null 2>&1 || true

# /usr/share/applications is rebuilt every boot; the "switch" service links these shortcuts into it at startup.
# Refresh the links now too.
SERVICE="$USERDATA/system/services/switch"
[[ -f "$SERVICE" ]] && USERDATA="$USERDATA" APPS_SYS="$APPS_SYS" bash "$SERVICE" start
exit 0
