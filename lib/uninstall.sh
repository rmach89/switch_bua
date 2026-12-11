#!/bin/bash
# Remove Switch emulation installed by switch_bua (or BUA/Foclabroc).
# Always kept: games (roms/switch), keys + firmware (bios/switch), saves (saves/switch).
#
#   uninstall.sh          ask whether to also delete emulator settings
#   uninstall.sh --yes    remove program files, keep emulator settings
#   uninstall.sh --purge  also delete emulator settings and shader caches

set -u
. "$(dirname "$(readlink -f "$0")")/common.sh"

MODE=ask
case "${1:-}" in --yes|-y) MODE=keep ;; --purge) MODE=purge ;; esac
[ $MODE = ask ] && ! have_dialog && MODE=keep

if [ $MODE = ask ]; then
  dialog --title "Switch Uninstall" --yesno "Remove Switch emulation?\n\nYour games, keys, firmware and saves will be kept." 0 0 || { clear; exit 0; }
  if dialog --title "Switch Uninstall" --defaultno --yesno "Also delete emulator settings and shader caches?\n\n(Choose No if you might reinstall.)" 0 0
  then MODE=purge; else MODE=keep; fi
  clear
fi

echo "Removing Switch emulation ($MODE)..."
GL="$ADDON_BIN/gamelist.py"; [ -f "$GL" ] || GL=""

# F1 menu entries + boot restore line
[ -x "$ADDON_BIN/desktop.sh" ] && "$ADDON_BIN/desktop.sh" remove

# EmulationStation system, ports, config-app entries
rm -f "$ES_CFG/es_systems_switch.cfg" "$ES_CFG/es_features_switch.cfg" "$CONFIGS/evmapy/switch.keys"
rm -f "$ROMS_PORTS/$PORT_UPDATER" "$ROMS_PORTS/$PORT_UNINSTALL" \
      "$ROMS_PORTS/images/switch-updater.png" "$ROMS_PORTS/images/switch-uninstall.png" \
      "$ROMS_PORTS/Switch AppImages Updater.sh" "$ROMS_PORTS/Switch AppImages Updater.sh.keys"
for f in ryujinx_config eden_config citron_config eden_qlaunch; do
  rm -f "$ROMS_SWITCH/$f.xci_config" "$ROMS_SWITCH/$f.xci_config.keys"
done
# artwork the Switch pack put next to those entries
for f in ryujinx_config yuzu_config citron_config; do
  rm -f "$ROMS_SWITCH/images/$f.png" "$ROMS_SWITCH/images/${f}_logo.png" "$ROMS_SWITCH/images/${f}_screen.png"
done
rm -f "$ROMS_SWITCH"/images/_Switch-Home-menu-{box,logo,screen}.png \
      "$ROMS_PORTS"/images/updater_app{,_logo,_screen}.png
if [ -n "$GL" ]; then
  [ -f "$ROMS_PORTS/gamelist.xml" ] && python3 "$GL" remove "$ROMS_PORTS/gamelist.xml" \
    "./$PORT_UPDATER" "./$PORT_UNINSTALL" "./Switch AppImages Updater.sh"
  [ -f "$ROMS_SWITCH/gamelist.xml" ] && python3 "$GL" remove "$ROMS_SWITCH/gamelist.xml" \
    ./ryujinx_config.xci_config ./eden_config.xci_config ./citron_config.xci_config ./eden_qlaunch.xci_config
fi

# batocera.conf lines the installer added (only those)
if [ -f "$BATOCERA_CONF" ]; then
  sed -i -e '/^switch\.bezel=none$/d' \
         -e '/^switch\["\(citron_config\|eden_qlaunch\|eden_config\|ryujinx_config\)\.xci_config"\]\./d' "$BATOCERA_CONF"
fi

# labwc rules block we added
SVC="$USERDATA/system/services/custom_service"
[ -f "$SVC" ] && sed -i '\|# >>> SWITCH-ADDON LABWC >>>|,\|# <<< SWITCH-ADDON LABWC <<<|d' "$SVC"

if [ $MODE = purge ]; then
  # Saves are symlinks into saves/switch after the first game launch; rm -rf
  # removes the link, not your saves. If any are still real folders, copy them out first.
  for d in "$CONFIGS/yuzu/nand/user/save" "$CONFIGS/yuzu/nand/system/save" "$CONFIGS/yuzu/load" \
           "$CONFIGS/Ryujinx/bis/user" "$CONFIGS/Ryujinx/bis/system/save" "$CONFIGS/Ryujinx/mods"; do
    if [ -d "$d" ] && [ ! -L "$d" ] && [ -n "$(ls -A "$d" 2>/dev/null)" ]; then
      dst="$SAVES_SWITCH/rescued-$(date +%Y%m%d-%H%M%S)${d#$CONFIGS}"
      mkdir -p "$dst" && cp -a "$d/." "$dst/" && echo "saves copied to $dst"
    fi
  done
  rm -rf "$CONFIGS/yuzu" "$CONFIGS/eden" "$CONFIGS/citron" "$CONFIGS/Ryujinx" \
         "$USERDATA/system/.local/share/eden" "$USERDATA/system/.local/share/citron" \
         "$USERDATA/system/.config/eden" "$USERDATA/system/.config/citron" \
         "$USERDATA/system/.cache/eden" "$USERDATA/system/.cache/citron" "$USERDATA/system/.cache/Ryujinx"
fi

# Program files last (this script lives inside $ADDON; bash already has it open)
rm -rf "$SWITCH" "$ADDON"
curl -fs http://127.0.0.1:1234/reloadgames >/dev/null 2>&1
echo "Done. Games, keys, firmware and saves were kept."
