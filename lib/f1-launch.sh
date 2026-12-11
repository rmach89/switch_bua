#!/bin/bash
# Open a Switch emulator from the F1 menu (no game), with the same folders and
# environment the pack's own launcher (switch_launch/eden.py, ryujinx.py) uses,
# so settings, keys, firmware and saves are the ones your games use.
# Unlike a game launch it does NOT rewrite controller mappings.

set -u
. "$(dirname "$(readlink -f "$0")")/common.sh"
EMU="${1:-eden-emu}"

export XDG_CONFIG_HOME="$CONFIGS" XDG_DATA_HOME="$CONFIGS" XDG_CACHE_HOME="$USERDATA/system/.cache"
export XDG_MENU_PREFIX=batocera- XDG_CONFIG_DIRS=/etc/xdg XDG_CURRENT_DESKTOP=XFCE DESKTOP_SESSION=XFCE
export QT_QPA_PLATFORM=xcb QT_FONT_DPI=96 QT_SCALE_FACTOR=1 GDK_SCALE=1 NO_AT_BRIDGE=1
export QT_XKB_CONFIG_ROOT=/usr/share/X11/xkb DRI_PRIME=1 AMD_VULKAN_ICD=RADV DISABLE_LAYER_AMD_SWITCHABLE_GRAPHICS_1=1
export SDL_JOYSTICK_HIDAPI=1 SDL_JOYSTICK_HIDAPI_STEAMDECK=0 SDL_JOYSTICK_HIDAPI_PS4=0 \
       SDL_JOYSTICK_HIDAPI_PS5=0 SDL_JOYSTICK_HIDAPI_SWITCH=0 SDL_JOYSTICK_HIDAPI_XBOX=0
export USER=root LANG="${LANG:-en_US.UTF-8}" DISPLAY="${DISPLAY:-:0.0}"
export PATH="$SWITCH/extra/xdgfix:$PATH"

link_if_missing() { # <target> <link>  (never deletes real folders)
  mkdir -p "$(dirname "$2")"
  [ -e "$2" ] || [ -L "$2" ] || ln -s "$1" "$2"
}

case "$EMU" in
  ryujinx-emu)
    BIN="$APPIMAGES/ryujinx-extracted/usr/bin/Ryujinx"
    [ -x "$BIN" ] || exit 1
    "$SWITCH/configgen/generators/ryujinxloadfirmware.sh" >/dev/null 2>&1
    export LD_LIBRARY_PATH="$APPIMAGES/ryujinx-extracted/usr/lib"
    if [ -x "$SWITCH/extra/ryu_wrapper" ]; then exec "$SWITCH/extra/ryu_wrapper" "$BIN"; else exec "$BIN"; fi
    ;;
  eden-emu|eden-pgo|eden-nightly|citron-emu)
    [ -f "$APPIMAGES/$EMU.AppImage" ] || exit 1
    chmod +x "$APPIMAGES/$EMU.AppImage"
    dir=eden; [ "$EMU" = citron-emu ] && dir=citron
    # Same layout eden.py builds: everything shares configs/yuzu.
    mkdir -p "$BIOS_SWITCH/keys" "$BIOS_SWITCH/firmware" "$CONFIGS/yuzu/nand/system/Contents" "$USERDATA/system/.cache/$dir"
    link_if_missing "$BIOS_SWITCH/keys"     "$CONFIGS/yuzu/keys"
    link_if_missing "$BIOS_SWITCH/firmware" "$CONFIGS/yuzu/nand/system/Contents/registered"
    link_if_missing "$CONFIGS/yuzu" "$USERDATA/system/.local/share/$dir"
    link_if_missing "$CONFIGS/yuzu" "$USERDATA/system/.config/$dir"
    link_if_missing "$CONFIGS/yuzu" "$CONFIGS/$dir"
    cd "$APPIMAGES" && exec "./$EMU.AppImage"
    ;;
  *) echo "unknown emulator $EMU" >&2; exit 2 ;;
esac
