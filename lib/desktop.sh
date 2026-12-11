#!/bin/bash
# F1 (Applications) menu entries, done the BUA way:
#   - .desktop files go in /usr/share/applications, which the F1 menu reads
#   - that folder is reset on every reboot, so persistent copies live in
#     /userdata/system/switch-addon/desktop and a custom.sh line restores them
#
#   desktop.sh write    one entry per installed emulator + Updater + Uninstall
#   desktop.sh restore  (boot) copy persistent entries back
#   desktop.sh remove   delete all of ours and the custom.sh line

set -u
. "$(dirname "$(readlink -f "$0")")/common.sh"

RESTORE_LINE="bash \"$ADDON_BIN/desktop.sh\" restore &"
XTERM="xterm -fullscreen -bg black -fa DejaVuSansMono -fs 12 -en UTF-8 -e"

entry() { # <id> <name> <icon file> <exec>
  mkdir -p "$ADDON_DESKTOP"
  cat > "$ADDON_DESKTOP/$1.desktop" <<EOF
[Desktop Entry]
Version=1.0
Type=Application
Name=$2
Exec=$4
Icon=$ADDON_ICONS/$3
Terminal=false
Categories=Game;batocera.linux;
EOF
  chmod +x "$ADDON_DESKTOP/$1.desktop"
}

restore() {
  mkdir -p "$APPS_DIR"
  for f in "$ADDON_DESKTOP"/switch-addon-*.desktop; do
    [ -e "$f" ] && cp -f "$f" "$APPS_DIR/" && chmod +x "$APPS_DIR/$(basename "$f")"
  done
  return 0
}

write() {
  rm -f "$ADDON_DESKTOP"/switch-addon-*.desktop "$APPS_DIR"/switch-addon-*.desktop
  local e
  for e in $EMUS; do
    emu_installed "$e" || continue
    entry "switch-addon-$e" "$(emu_label "$e")" "$e.png" "$ADDON_BIN/f1-launch.sh $e"
  done
  entry switch-addon-updater   "Switch Emulator Updater" switch-updater.png   "$XTERM $ADDON_BIN/update-ui.sh"
  entry switch-addon-uninstall "Switch Uninstall"        switch-uninstall.png "$XTERM $ADDON_BIN/uninstall.sh"
  restore
  touch "$CUSTOM_SH"
  grep -qF "$ADDON_BIN/desktop.sh" "$CUSTOM_SH" || echo "$RESTORE_LINE" >> "$CUSTOM_SH"
  chmod +x "$CUSTOM_SH"
}

remove() {
  rm -f "$APPS_DIR"/switch-addon-*.desktop
  rm -rf "$ADDON_DESKTOP"
  [ -f "$CUSTOM_SH" ] && sed -i "\|$ADDON_BIN/desktop.sh|d" "$CUSTOM_SH"
  return 0
}

case "${1:-}" in
  write) write ;; restore) restore ;; remove) remove ;;
  *) echo "usage: desktop.sh write|restore|remove" >&2; exit 2 ;;
esac
