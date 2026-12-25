#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Makes the F1 menu shortcuts: one per installed emulator (Eden asks which of its builds) and Switch Manager.
# Run by the installer and after emulator updates; safe to run any time.
set -u
USERDATA="${USERDATA:-/userdata}"
DEST="${SWITCH_ADDON_DIR:-$USERDATA/system/add-ons/Switch}"
APPS_USER="$USERDATA/system/.local/share/applications"
APPS_SYS="${APPS_SYS:-/usr/share/applications}"
ICONS="$DEST/assets"

desktop() {   # desktop <id> <name> <comment> <exec> <icon>
    cat > "$APPS_USER/switch-$1.desktop" <<DESKTOP
[Desktop Entry]
Version=1.0
Type=Application
Name=$2
Comment=$3
Exec=$4
Icon=$5
Terminal=false
Categories=Game;batocera.linux;
DESKTOP
    chmod +x "$APPS_USER/switch-$1.desktop"
}
have() { [[ -n "$(USERDATA="$USERDATA" SWITCH_ADDON_DIR="$DEST" python3 "$DEST/switch.py" executable "$1" 2>/dev/null)" ]]; }

mkdir -p "$APPS_USER"
rm -f "$APPS_USER"/switch-*.desktop
if have eden || have eden_pgo || have eden_nightly; then
    desktop eden "Eden" "Open Eden (Stable, PGO or Nightly)" "$DEST/switch-open.sh eden" "$ICONS/icon-eden.png"
fi
have ryujinx    && desktop ryujinx "Ryujinx" "Open Ryujinx" "$DEST/switch-open.sh ryujinx" "$ICONS/icon-ryujinx.png"
have citron_neo && desktop citron "Citron Neo" "Open Citron Neo" "$DEST/switch-open.sh citron" "$ICONS/icon-citron.png"
have kenji_nx   && desktop kenji "Kenji-NX" "Open Kenji-NX" "$DEST/switch-open.sh kenji" "$ICONS/icon-kenji.png"
have nxemu      && desktop nxemu "NxEmu" "Open NxEmu" "$DEST/switch-open.sh nxemu" "$ICONS/icon-nxemu.png"
have sudachi    && desktop sudachi "Sudachi" "Open Sudachi" "$DEST/switch-open.sh sudachi" "$ICONS/icon-sudachi.png"
have suyu       && desktop suyu "Suyu" "Open Suyu" "$DEST/switch-open.sh suyu" "$ICONS/icon-suyu.png"
if have yuzu || have yuzu_ea; then
    desktop yuzu "Yuzu" "Open Yuzu (mainline or Early Access)" "$DEST/switch-open.sh yuzu" "$ICONS/icon-yuzu.png"
fi
desktop manager "Switch Manager" "Updates, settings and uninstall for Switch" "python3 $DEST/switch-manager" \
    "$ICONS/icon-manager.png"

# /usr/share/applications is rebuilt every boot; the "switch" service links these shortcuts into it at startup.
# Refresh the links now too.
SERVICE="$USERDATA/system/services/switch"
[[ -f "$SERVICE" ]] && USERDATA="$USERDATA" APPS_SYS="$APPS_SYS" bash "$SERVICE" start
exit 0
