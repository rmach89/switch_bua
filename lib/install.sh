#!/bin/bash
# switch_bua installer. A clone of what BUA's "Switch" entry does
# (BUA -> Foclabroc's newswitch.sh), with these differences:
#   - never deletes /userdata/bios/switch (your keys + firmware)
#   - never downloads Nintendo keys/firmware
#   - only touches the batocera.conf lines it owns
#   - every emulator + the updater + an uninstaller in the F1 menu
#   - a real uninstaller (BUA's switch_uninstall.sh is an empty stub)
#
#   install.sh --from <unpacked repo> [--yes] [--no-emulators]

set -u
SRC_LIB="$(dirname "$(readlink -f "$0")")"
. "$SRC_LIB/common.sh"

FROM=""; YES=0; NO_EMUS=0
while [ $# -gt 0 ]; do
  case "$1" in
    --from) FROM="$2"; shift 2 ;;
    --yes|-y) YES=1; shift ;;
    --no-emulators) NO_EMUS=1; shift ;;
    *) echo "unknown option $1" >&2; exit 2 ;;
  esac
done
[ -n "$FROM" ] || FROM="$(dirname "$SRC_LIB")"
have_dialog || YES=1
TITLE="Switch for Batocera"

say() { if [ $YES = 1 ]; then echo -e "\n$1\n"; else dialog --title "$TITLE" --msgbox "$1" 0 0; fi; }
step() { log "== $*"; [ $YES = 1 ] || dialog --title "$TITLE" --infobox "\n$*..." 5 60; }

# ---------------------------------------------------------------------------
preflight() {
  [ "$(uname -m)" = x86_64 ] || die "Switch emulation needs x86_64 (this is $(uname -m))."
  [ -d "$USERDATA" ] || die "$USERDATA not found - is this Batocera?"
  local v; v="$(batocera_major)"
  if [ -n "$v" ] && [ "$v" -lt 42 ]; then
    die "Batocera $v detected. Foclabroc's Switch pack (which this installs) needs Batocera 42 or newer."
  fi
  local t="$USERDATA/.swa-symlink-test"; rm -f "$t"
  ln -s / "$t" 2>/dev/null && rm -f "$t" || die "Your userdata drive can't hold symlinks (exFAT/NTFS). The Switch pack needs ext4 or btrfs."
  local free; free="$(df -Pm "$USERDATA" | awk 'NR==2{print $4}')"
  [ "${free:-0}" -ge 3072 ] || die "Need at least 3 GB free on userdata (have ${free:-?} MB)."
  if [ $YES = 0 ]; then
    dialog --title "$TITLE" --yesno "This installs Switch emulation:\n\n- Foclabroc's Switch pack (launcher + controller config)\n- Eden, Eden PGO, Eden Nightly, Citron, Ryujinx\n- F1 menu entries for each emulator, the updater and the uninstaller\n\nYour keys, firmware, games and saves are kept.\n\nContinue?" 0 0 || { clear; exit 0; }
  fi
}

# ---------------------------------------------------------------------------
# Older installs kept saves as real folders inside the emulator configs. The
# pack's launcher replaces those with symlinks into /userdata/saves/switch and
# deletes what was there, so move them first (same mapping as Foclabroc's
# restore step) and keep a tar backup.
migrate_saves() {
  local pairs=(
    "$CONFIGS/yuzu/load|$SAVES_SWITCH/eden_citron/mods"
    "$CONFIGS/yuzu/nand/user/save|$SAVES_SWITCH/eden_citron/save/save_user"
    "$CONFIGS/yuzu/nand/system/save|$SAVES_SWITCH/eden_citron/save/save_system"
    "$CONFIGS/Ryujinx/bis/user|$SAVES_SWITCH/ryujinx/save/save_user"
    "$CONFIGS/Ryujinx/bis/system/save|$SAVES_SWITCH/ryujinx/save/save_system"
    "$CONFIGS/Ryujinx/mods|$SAVES_SWITCH/ryujinx/mods"
  ) p src dst todo=()
  for p in "${pairs[@]}"; do
    src="${p%%|*}"
    [ -d "$src" ] && [ ! -L "$src" ] && [ -n "$(ls -A "$src" 2>/dev/null)" ] && todo+=("$p")
  done
  [ ${#todo[@]} -gt 0 ] || return 0

  step "Backing up and moving existing Switch saves"
  local bk="$USERDATA/Backup_Switch_saves_$(date +%Y-%m-%d_%H-%M-%S).tar"
  ( cd "$USERDATA" && tar -cf "$bk" $(for p in "${todo[@]}"; do s="${p%%|*}"; echo "${s#$USERDATA/}"; done) ) \
    && log "save backup: $bk"
  for p in "${todo[@]}"; do
    src="${p%%|*}"; dst="${p#*|}"
    mkdir -p "$dst"
    cp -a "$src/." "$dst/" && rm -rf "$src"
    log "moved $src -> $dst"
  done
  # Ryujinx: bis/user held a "save" subfolder; flatten like Foclabroc does.
  local u="$SAVES_SWITCH/ryujinx/save/save_user"
  [ -L "$u/save" ] && rm -f "$u/save"
  if [ -d "$u/user" ] && [ ! -L "$u/user" ]; then cp -a "$u/user/." "$u/" && rm -rf "$u/user"; fi
}

# Program files from any previous Switch install (Foclabroc/BUA or older
# batocera-switch). Configs, saves, bios and games are NOT touched.
remove_old_program_files() {
  step "Removing previous Switch program files"
  # Keep already-downloaded emulators so a reinstall doesn't re-download ~1 GB.
  local keep="$USERDATA/.switch-addon-appimages"
  rm -rf "$keep"; [ -d "$APPIMAGES" ] && mv "$APPIMAGES" "$keep"
  rm -rf "$SWITCH" "$USERDATA/system/services/foclaswitch"
  if [ -d "$keep" ]; then mkdir -p "$SWITCH"; mv "$keep" "$APPIMAGES"; fi
  rm -f "$ES_CFG/es_systems_switch.cfg" "$ES_CFG/es_features_switch.cfg" "$CONFIGS/evmapy/switch.keys"
  local f
  for f in "Sudachi Qlauncher.sh" "Suyu Qlauncher.sh" "Switch Updater40.sh" "Switch Updater.sh" \
           "Switch AppImages Updater.sh" ryujinx_config.sh yuzu_config.sh citron_config.sh; do
    rm -f "$ROMS_PORTS/$f" "$ROMS_PORTS/$f.keys"
  done
  rm -f "$ROMS_PORTS"/update*yuzu*.sh "$ROMS_SWITCH/_Switch-Home-menu.xci"
  rm -f "$APPS_DIR"/*yuzu* "$APPS_DIR"/*ryujinx* "$APPS_DIR"/*eden* "$APPS_DIR"/*citron* \
        "$APPS_DIR"/*suyu* "$APPS_DIR"/*sudachi* 2>/dev/null
  [ -f "$CUSTOM_SH" ] && sed -i '\|/userdata/system/switch/extra/batocera-switch-startup|d' "$CUSTOM_SH"
  if [ -f "$ROMS_PORTS/gamelist.xml" ]; then
    python3 "$SRC_LIB/gamelist.py" remove "$ROMS_PORTS/gamelist.xml" ./updateryujinx.sh ./updateryujinxavalonia.sh \
      ./batocera-switch-installer.sh "./Suyu Qlauncher.sh" ./batocera-switch-updater.sh "./Switch Updater.sh" \
      ./updateyuzuEA.sh ./updateyuzu.sh ./ryujinx_config.sh ./yuzu_config.sh ./citron_config.sh "./Switch AppImages Updater.sh"
  fi
  return 0
}

# ---------------------------------------------------------------------------
install_pack() {
  load_conf
  step "Downloading Foclabroc's Switch pack ($PACK_REF)"
  local tmp="$USERDATA/tmp-switch-addon" tgz
  rm -rf "$tmp"; mkdir -p "$tmp/pack"
  if [ -n "${PACK_TARBALL:-}" ]; then tgz="$PACK_TARBALL"     # offline / testing
  else
    tgz="$tmp/pack.tar.gz"
    curl -fsSL --retry 3 -o "$tgz" "https://github.com/$PACK_REPO/archive/$PACK_REF.tar.gz" \
      || die "Could not download https://github.com/$PACK_REPO (ref $PACK_REF)."
  fi
  tar -xzf "$tgz" -C "$tmp/pack" --strip-components=1 || die "Switch pack archive is damaged."
  [ -f "$tmp/pack/system/switch/launch/run.py" ] || die "Switch pack layout changed (no system/switch/launch/run.py). Set PACK_REF to a known commit in $ADDON_CONF."

  # The pack's own updater port points at Foclabroc's updater; ours replaces it.
  rm -f "$tmp/pack/roms/ports/Switch AppImages Updater.sh" "$tmp/pack/roms/ports/Switch AppImages Updater.sh.keys" \
        "$tmp/pack/roms/ports/_delete_me.txt" "$tmp/pack/README.md"

  cp -r "$tmp/pack/system/." "$USERDATA/system/"                   # program files: overwrite
  local d
  for d in roms bios saves; do                                       # user areas: never overwrite
    [ -d "$tmp/pack/$d" ] && cp -rn "$tmp/pack/$d/." "$USERDATA/$d/"
  done
  chmod +x "$SWITCH/extra/ryu_wrapper" "$SWITCH/extra/xmlstarlet" "$SWITCH/extra/xdgfix/xdg-open" \
           "$SWITCH/configgen/generators/"*.sh 2>/dev/null
  rm -rf "$SWITCH/configgen/compat" "$tmp"
  version_set PACK_REF "$PACK_REF"
}

install_addon_files() {
  step "Installing add-on scripts"
  mkdir -p "$ADDON_BIN" "$ADDON_ICONS"
  cp -f "$FROM"/lib/*.sh "$FROM"/lib/*.py "$ADDON_BIN/"
  chmod +x "$ADDON_BIN"/*
  cp -f "$FROM"/extra/*.png "$ADDON_ICONS/"
  [ -f "$ADDON_CONF" ] || cp -f "$FROM/addon.conf.example" "$ADDON_CONF"
  [ -f "$FROM/VERSION" ] && cp -f "$FROM/VERSION" "$ADDON/VERSION"
}

# Only the lines the pack needs; the rest of your switch.* settings stay.
configure_batocera_conf() {
  touch "$BATOCERA_CONF"
  local line key
  for line in 'switch.bezel=none' \
      'switch["citron_config.xci_config"].core=citron-emu'  'switch["citron_config.xci_config"].emulator=citron-emu' \
      'switch["eden_qlaunch.xci_config"].core=eden-emu'     'switch["eden_qlaunch.xci_config"].emulator=eden-emu' \
      'switch["eden_config.xci_config"].core=eden-emu'      'switch["eden_config.xci_config"].emulator=eden-emu' \
      'switch["ryujinx_config.xci_config"].core=ryujinx-emu' 'switch["ryujinx_config.xci_config"].emulator=ryujinx-emu'; do
    key="${line%%=*}"
    grep -qF "$key=" "$BATOCERA_CONF" || echo "$line" >> "$BATOCERA_CONF"
  done
}

write_gamelists_and_ports() {
  step "Adding EmulationStation entries"
  local GL="$SRC_LIB/gamelist.py" S="$ROMS_SWITCH/gamelist.xml" P="$ROMS_PORTS/gamelist.xml"
  mkdir -p "$ROMS_SWITCH" "$ROMS_PORTS/images"
  python3 "$GL" add "$S" path=./ryujinx_config.xci_config name="1-Ryujinx Config App" \
    desc="Open Ryujinx without a game to change its settings." developer="Foclabroc DreamerCG Spirit" genre=Switch \
    image=./images/ryujinx_config_screen.png wheel=./images/ryujinx_config_logo.png thumbnail=./images/ryujinx_config.png
  python3 "$GL" add "$S" path=./eden_config.xci_config name="1-Eden Config App" \
    desc="Open Eden without a game to change its settings." developer="Foclabroc DreamerCG Spirit" genre=Switch \
    image=./images/yuzu_config_screen.png wheel=./images/yuzu_config_logo.png thumbnail=./images/yuzu_config.png
  python3 "$GL" add "$S" path=./citron_config.xci_config name="1-Citron Config App" \
    desc="Open Citron without a game to change its settings." developer="Foclabroc DreamerCG Spirit" genre=Switch \
    image=./images/citron_config_screen.png wheel=./images/citron_config_logo.png thumbnail=./images/citron_config.png
  python3 "$GL" add "$S" path=./eden_qlaunch.xci_config name="1-Switch Home Menu (Only with Eden-emu)" \
    desc="Boot to the real Switch home menu (qlaunch). Needs Eden and firmware." developer=Foclabroc genre=Switch \
    image=./images/_Switch-Home-menu-screen.png wheel=./images/_Switch-Home-menu-logo.png thumbnail=./images/_Switch-Home-menu-box.png

  local wrap='[ "${1:-}" = --in-term ] || { export DISPLAY="${DISPLAY:-:0.0}"; exec xterm -fullscreen -bg black -fa DejaVuSansMono -fs 12 -en UTF-8 -e "$0" --in-term; }'
  printf '#!/bin/bash\n# switch_bua\n%s\n"%s/update-ui.sh"\n' "$wrap" "$ADDON_BIN" > "$ROMS_PORTS/$PORT_UPDATER"
  printf '#!/bin/bash\n# switch_bua\n%s\n"%s/uninstall.sh"\nsleep 2\n' "$wrap" "$ADDON_BIN" > "$ROMS_PORTS/$PORT_UNINSTALL"
  chmod +x "$ROMS_PORTS/$PORT_UPDATER" "$ROMS_PORTS/$PORT_UNINSTALL"
  cp -f "$ADDON_ICONS/switch-updater.png" "$ADDON_ICONS/switch-uninstall.png" "$ROMS_PORTS/images/"
  python3 "$GL" add "$P" path="./$PORT_UPDATER" name="Switch Emulator Updater" \
    desc="Update Eden, Eden PGO, Eden Nightly, Citron and Ryujinx." genre=Switch image=./images/switch-updater.png
  python3 "$GL" add "$P" path="./$PORT_UNINSTALL" name="Switch Uninstall" \
    desc="Remove Switch emulation. Games, keys, firmware and saves are kept." genre=Switch image=./images/switch-uninstall.png
}

# Foclabroc adds labwc window-decoration rules on x86-64-v3 boards (Wayland
# builds). Same idea, our own marked block, skipped if his is already there.
labwc_rules() {
  command -v batocera-info >/dev/null 2>&1 || return 0
  [ "$(batocera-info 2>/dev/null | awk '/^Board:/{print $2}')" = x86-64-v3 ] || return 0
  local svc="$USERDATA/system/services/custom_service" s="# >>> SWITCH-ADDON LABWC >>>" e="# <<< SWITCH-ADDON LABWC <<<"
  mkdir -p "$(dirname "$svc")"; [ -f "$svc" ] || printf '#!/bin/bash\n' > "$svc"
  grep -qF "FOCLABROC LABWC WINDOW RULES" "$svc" && return 0
  grep -qF "$s" "$svc" && sed -i "\|$s|,\|$e|d" "$svc"
  cat >> "$svc" <<EOF
$s
ln -sf $SWITCH/extra/xmlstarlet /usr/bin/xmlstarlet
RC=$USERDATA/system/.config/labwc/rc.xml
if [ -f "\$RC" ]; then
  for id in eden Ryujinx '*citron*'; do
    grep -qF "identifier=\"\$id\"" "\$RC" || xmlstarlet ed -L -s /labwc_config/windowRules -t elem -n windowRule -v "" \\
      -s '/labwc_config/windowRules/windowRule[last()]' -t attr -n identifier -v "\$id" \\
      -s '/labwc_config/windowRules/windowRule[last()]' -t attr -n serverDecoration -v yes "\$RC"
  done
  pgrep -x labwc >/dev/null && labwc --reconfigure
fi
$e
EOF
  chmod +x "$svc"
  batocera-services enable custom_service >/dev/null 2>&1
  "$svc" >/dev/null 2>&1
  return 0
}

install_emulators() {
  [ $NO_EMUS = 1 ] && return 0
  step "Downloading emulators (this can take a few minutes)"
  if [ $YES = 1 ]; then "$ADDON_BIN/update.sh"
  else
    ( "$ADDON_BIN/update.sh"; echo $? > "$ADDON/.rc" ) 2>&1 | dialog --title "Downloading emulators" --progressbox 20 90
    return "$(cat "$ADDON/.rc" 2>/dev/null || echo 1)"
  fi
}

summary() {
  local rc="$1" installed="" e keys=missing
  for e in $EMUS; do emu_installed "$e" && installed="$installed $(emu_label "$e"),"; done
  [ -f "$BIOS_SWITCH/keys/prod.keys" ] && keys=found
  local msg="Installed:${installed%,}\n\nprod.keys: $keys"
  [ $keys = missing ] && msg+="\nPut YOUR prod.keys in /userdata/bios/switch/keys and firmware in /userdata/bios/switch/firmware."
  msg+="\n\nF1 menu: each emulator, Switch Emulator Updater, Switch Uninstall.\nGames go in /userdata/roms/switch."
  [ "$rc" != 0 ] && msg="Some emulators failed to download - run Switch Emulator Updater later.\nLog: $ADDON_LOG/addon.log\n\n$msg"
  say "$msg"
}

# ---------------------------------------------------------------------------
preflight
migrate_saves
remove_old_program_files
install_pack
install_addon_files
configure_batocera_conf
write_gamelists_and_ports
labwc_rules
install_emulators; rc=$?
"$ADDON_BIN/desktop.sh" write
curl -fs http://127.0.0.1:1234/reloadgames >/dev/null 2>&1
summary $rc
[ $YES = 1 ] || clear
exit $rc
