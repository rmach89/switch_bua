#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Switch launcher for Batocera. switch-launch.py runs it with the game and SWITCH_BUILD, SWITCH_PLAYERS and
# SWITCH_RUN set; it also works on its own:  bash Launch.sh <game>
# Ported from Switch 2 for Batocera (github.com/rmach89/Switch-2-for-Batocera).
#
# Output goes to /userdata/system/logs/switch-launch.log (last run only).
set -u

ADDON_DIR="${SWITCH_ADDON_DIR:-${USERDATA:-/userdata}/system/add-ons/Switch}"
export SWITCH_ADDON_DIR="$ADDON_DIR"
BATOCERA_CONF="${BATOCERA_CONF:-${USERDATA:-/userdata}/system/batocera.conf}"
HELPER="$ADDON_DIR/switch.py"
UPDATER="$ADDON_DIR/Switch-Updater.py"
UPDATER_CONF="$ADDON_DIR/updater.conf"
CHECK_STAMP="$ADDON_DIR/last-auto-update-check"
LOG_DIR="${SWITCH_LOG_DIR:-${USERDATA:-/userdata}/system/logs}"
LOG_FILE="$LOG_DIR/switch-launch.log"

mkdir -p "$LOG_DIR" 2>/dev/null && exec > >(tee "$LOG_FILE") 2>&1

ROM="${1:-}"
ROM="${ROM%/}"

log()  { printf '[Switch] %s\n' "$*"; }
warn() { printf '[Switch] WARNING: %s\n' "$*"; }
fail() { printf '[Switch] ERROR: %s\n' "$*"; exit 1; }

log "$(date '+%F %T') launch: $ROM"
log "Batocera version: $(head -n 1 /usr/share/batocera/batocera.version 2>/dev/null || echo unknown); arch: $(uname -m)"
[[ -n "$ROM" ]] || fail "No game path received from EmulationStation."
[[ -e "$ROM" ]] || fail "Game path does not exist: $ROM"
command -v python3 >/dev/null 2>&1 || fail "Python 3 is missing."

# ES writes per-game keys as switch["<rom file name>"].key=value and system keys as switch.key=value.
conf_get() {   # conf_get <key>  -> per-game value, else system value, else empty
    local key="$1" game val=""
    [[ -r "$BATOCERA_CONF" ]] || return 0
    game="$(basename "$ROM")"
    val="$(awk -v p="switch[\"$game\"].$key=" 'index($0, p) == 1 { v = substr($0, length(p) + 1) } END { print v }' "$BATOCERA_CONF")"
    if [[ -z "$val" || "$val" == auto || "$val" == default ]]; then
        val="$(awk -v p="switch.$key=" 'index($0, p) == 1 { v = substr($0, length(p) + 1) } END { print v }' "$BATOCERA_CONF")"
    fi
    [[ "$val" == auto || "$val" == default ]] && val=""
    printf '%s' "$val" | tr -d '\r'
}

# ------------------------------------------------------------------ the build --
BUILD="${SWITCH_BUILD:-}"
[[ -z "$BUILD" ]] && BUILD="$(conf_get core)"
[[ -z "$BUILD" ]] && BUILD="$(python3 "$HELPER" default)"
BUILD="$(printf '%s' "$BUILD" | tr -d '[:space:]' | tr '[:upper:]' '[:lower:]' | tr '-' '_')"
FAMILY="$(python3 "$HELPER" family "$BUILD")"
[[ -n "$FAMILY" ]] || { warn "Unknown build '$BUILD'; using Eden."; BUILD=eden; FAMILY=yuzu; }
log "Build: $BUILD ($FAMILY family)"
GLIBC="$(getconf GNU_LIBC_VERSION 2>/dev/null)"
log "glibc: ${GLIBC:-unknown}"

# ------------------------------------------------- optional daily auto-update --
AUTO_UPDATE=0
[[ -r "$UPDATER_CONF" ]] && AUTO_UPDATE="$(awk -F= '$1=="auto_update"{print $2}' "$UPDATER_CONF" | tr -d '[:space:]')"
if [[ "${AUTO_UPDATE:-0}" == 1 && -f "$UPDATER" ]]; then
    TODAY="$(date +%F)"
    if [[ "$(cat "$CHECK_STAMP" 2>/dev/null)" != "$TODAY" ]]; then
        printf '%s\n' "$TODAY" > "$CHECK_STAMP"
        log "Daily update check for $BUILD..."
        timeout 600 python3 "$UPDATER" --auto --only "$BUILD" \
            || warn "Update check failed or offline; continuing with the installed build."
    fi
fi

EXE="$(python3 "$HELPER" executable "$BUILD")"
[[ -n "$EXE" && -f "$EXE" ]] || fail "$BUILD is not installed. Open Switch Manager (F1 > Applications) > Update everything (or reinstall Switch in BUA or SBUA), or: python3 $UPDATER --install-missing --only $BUILD"
[[ -x "$EXE" ]] || chmod +x "$EXE" 2>/dev/null || fail "Cannot make executable: $EXE"
log "Program: $EXE"

# ------------------------------------- the emulator's folders, saves and settings --
python3 "$HELPER" prepare "$BUILD" | sed 's/^/[Switch] /'

PADS="$(conf_get switch_controllers)"
COMMAND=()
case "$FAMILY" in
    yuzu)
        QT_CONFIG="$(python3 "$HELPER" qt-config "$BUILD")"
        FOLDER="$(basename "$(dirname "$QT_CONFIG")")"
        export SWITCH_QT_CONFIG="$QT_CONFIG" SWITCH_SETTINGS_STATE="settings-state-$FOLDER.json"
        log "Settings: $QT_CONFIG"
        if [[ ! -f "$QT_CONFIG" ]]; then
            log "$FOLDER has no settings file yet; EmulationStation's settings and controllers apply from the next start."
        else
            python3 "$ADDON_DIR/yuzu-settings.py" "$ROM" || warn "Settings helper failed; continuing with the emulator's own."
            if [[ "$PADS" == emulator ]]; then
                log "Controllers: the emulator's own setup (CONTROLLERS is set to keep it)."
            else
                python3 "$ADDON_DIR/switch-pads.py" yuzu "$ROM"
                case $? in
                    # the mapping uses EmulationStation's button numbers, which SDL gives without HIDAPI
                    0) export SDL_JOYSTICK_HIDAPI=0 ;;
                    3) ;;
                    *) warn "Controller setup failed; continuing with the emulator's own." ;;
                esac
            fi
        fi
        COMMAND=("$EXE" -f -g "$ROM") ;;
    ryujinx)
        ROOT="$(python3 "$HELPER" ryujinx-root "$BUILD")"
        mkdir -p "$ROOT"
        export SWITCH_RYUJINX_CONFIG="$ROOT/Config.json" SWITCH_SETTINGS_STATE="settings-state-$(basename "$ROOT").json" SWITCH_BUILD="$BUILD"
        log "Settings: $ROOT/Config.json"
        python3 "$ADDON_DIR/ryujinx-settings.py" "$ROM" || warn "Settings helper failed; continuing with the emulator's own."
        if [[ "$PADS" == emulator ]]; then
            log "Controllers: the emulator's own setup (CONTROLLERS is set to keep it)."
        else
            python3 "$ADDON_DIR/switch-pads.py" ryujinx "$ROM" || true
        fi
        COMMAND=("$EXE" --root-data-dir "$ROOT" --fullscreen "$ROM")
        # the Emuendo build refuses to start as root, and Batocera runs everything as root: tools/as-user.py starts
        # it as user 1000 in its own user namespace, where root's files are still its own
        if [[ "$BUILD" == ryujinx_emuendo && -f "$ADDON_DIR/tools/as-user.py" ]]; then
            COMMAND=(python3 "$ADDON_DIR/tools/as-user.py" "${COMMAND[@]}")
        fi ;;
    nxemu)
        log "NxEmu keeps its own settings and controllers (set them in F1 > Applications > NxEmu)."
        COMMAND=("$EXE" "$ROM") ;;
esac

# ------------------------------------------------------------------ runtime env --
if [[ "$EXE" == *.AppImage ]] && { [[ ! -e /dev/fuse ]] || { ! command -v fusermount >/dev/null 2>&1 && ! command -v fusermount3 >/dev/null 2>&1; }; }; then
    warn "FUSE not available; using APPIMAGE_EXTRACT_AND_RUN (slower first start)."
    export APPIMAGE_EXTRACT_AND_RUN=1
fi
[[ -n "${DISPLAY:-}" ]] && export QT_QPA_PLATFORM="${QT_QPA_PLATFORM:-xcb}"
export HOME="${HOME:-/userdata/system}"

log "Starting: ${COMMAND[*]}"
STARTED="$(date +%s)"
# In a process group of its own, so the exit hotkey (switch-launch.py stop) ends the emulator and everything
# it started.
setsid "${COMMAND[@]}" &
GAME_PID=$!
[[ -n "${SWITCH_RUN:-}" ]] && printf '{"pid": %d, "stopped": false}\n' "$GAME_PID" > "$SWITCH_RUN" 2>/dev/null
trap 'kill -TERM -- "-$GAME_PID" 2>/dev/null' TERM INT
wait "$GAME_PID"
STATUS=$?
while kill -0 "$GAME_PID" 2>/dev/null; do wait "$GAME_PID"; STATUS=$?; done
log "Emulator exited with status $STATUS"
# the saves this game changed, backed up (Switch Manager > Games > Save backup > Automatic backups)
timeout 120 python3 "$ADDON_DIR/switch_saves.py" auto --since "$STARTED" 2>&1 | sed 's/^/[Switch] /'
exit "$STATUS"
