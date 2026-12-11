#!/bin/bash
# Shared settings for switch_bua.
# Everything hangs off $USERDATA / $SYSROOT so the scripts can be tested in a
# sandbox: SWA_USERDATA=/tmp/u SWA_SYSROOT=/tmp/r ./lib/install.sh ...

USERDATA="${SWA_USERDATA:-/userdata}"
SYSROOT="${SWA_SYSROOT:-}"                     # "" on a real Batocera

# Foclabroc's Switch pack (launcher, Eden/Ryujinx generators, ES config).
# Pinned to a tested commit; set PACK_REF=main in addon.conf to track latest.
PACK_REPO="foclabroc/New-batocera-switch"
PACK_REF_DEFAULT="ca1a2db2c8c0a1c1660f1f055795bd37041c7742"

ADDON="$USERDATA/system/switch-addon"          # our own files
ADDON_BIN="$ADDON/bin"
ADDON_ICONS="$ADDON/icons"
ADDON_DESKTOP="$ADDON/desktop"                 # persistent copies of F1 entries
ADDON_CONF="$ADDON/addon.conf"
ADDON_VERSIONS="$ADDON/versions.env"
ADDON_LOG="$ADDON/logs"

SWITCH="$USERDATA/system/switch"               # Foclabroc pack root (fixed by the pack)
APPIMAGES="$SWITCH/appimages"
CONFIGS="$USERDATA/system/configs"
ES_CFG="$CONFIGS/emulationstation"
ROMS_SWITCH="$USERDATA/roms/switch"
ROMS_PORTS="$USERDATA/roms/ports"
SAVES_SWITCH="$USERDATA/saves/switch"
BIOS_SWITCH="$USERDATA/bios/switch"
BATOCERA_CONF="$USERDATA/system/batocera.conf"
CUSTOM_SH="$USERDATA/system/custom.sh"
APPS_DIR="$SYSROOT/usr/share/applications"     # what the F1 menu reads (reset on reboot)

EMUS="eden-emu eden-pgo eden-nightly citron-emu ryujinx-emu"

PORT_UPDATER="Switch Emulator Updater.sh"
PORT_UNINSTALL="Switch Uninstall.sh"

emu_label() {
  case "$1" in
    eden-emu)     echo "Eden" ;;
    eden-pgo)     echo "Eden PGO" ;;
    eden-nightly) echo "Eden Nightly" ;;
    citron-emu)   echo "Citron" ;;
    ryujinx-emu)  echo "Ryujinx" ;;
  esac
}

log() {
  mkdir -p "$ADDON_LOG"
  printf '%s %s\n' "$(date '+%F %T')" "$*" | tee -a "$ADDON_LOG/addon.log" >&2
}
die() { log "ERROR: $*"; exit 1; }

have_dialog() { [ -t 0 ] && [ -t 1 ] && command -v dialog >/dev/null 2>&1; }

batocera_major() {
  command -v batocera-es-swissknife >/dev/null 2>&1 || return 0
  batocera-es-swissknife --version 2>/dev/null | grep -oE '^[0-9]+' | head -n1
}

load_conf() {
  PACK_REF="$PACK_REF_DEFAULT"
  # Per-emulator URL overrides (direct .AppImage, or .tar.gz for Ryujinx).
  EDEN_URL=""; EDEN_PGO_URL=""; EDEN_NIGHTLY_URL=""; CITRON_URL=""; RYUJINX_URL=""
  # Mirrors Foclabroc publishes when upstream is unreachable / for Steam Deck.
  RYUJINX_FALLBACK_URL="https://foclabroc.freeboxos.fr:55973/share/zmkgBds8BiTLW3fG/ryujinx-canary-1.3.351.tar.gz"
  RYUJINX_STEAMDECK_URL="https://foclabroc.freeboxos.fr:55973/share/C_RhYyewjbV-1wMa/ryujinx-1.3.351-steamdeck.tar.gz"
  # shellcheck disable=SC1090
  [ -f "$ADDON_CONF" ] && . "$ADDON_CONF"
}

version_get() { [ -f "$ADDON_VERSIONS" ] && grep -E "^$1=" "$ADDON_VERSIONS" | tail -n1 | cut -d= -f2-; }
version_set() {
  mkdir -p "$ADDON"; touch "$ADDON_VERSIONS"
  { grep -vE "^$1=" "$ADDON_VERSIONS"; echo "$1=$2"; } > "$ADDON_VERSIONS.tmp"
  mv "$ADDON_VERSIONS.tmp" "$ADDON_VERSIONS"
}

emu_installed() {
  if [ "$1" = ryujinx-emu ]; then [ -x "$APPIMAGES/ryujinx-extracted/usr/bin/Ryujinx" ]
  else [ -f "$APPIMAGES/$1.AppImage" ]; fi
}
