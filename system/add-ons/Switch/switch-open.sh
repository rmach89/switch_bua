#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Opens a Switch emulator from the F1 menu, without a game, to change its settings or add updates and DLC.
#   switch-open.sh eden      asks Stable, PGO or Nightly (only the installed ones; one installed opens directly)
#   switch-open.sh yuzu      asks mainline or Early Access
#   switch-open.sh ryujinx   asks Ryujinx or Ryujinx (Emuendo) when Online play is set up
#   switch-open.sh citron | nxemu | sudachi | suyu
# Ported from Switch 2 for Batocera (github.com/rmach89/Switch-2-for-Batocera).
set -u
DEST="${SWITCH_ADDON_DIR:-${USERDATA:-/userdata}/system/add-ons/Switch}"
export SWITCH_ADDON_DIR="$DEST"
WHICH="${1:-eden}"
MODE="${2:-}"
HELPER="$DEST/switch.py"

case "$WHICH" in
    eden)    TITLE="Eden";    BUILDS=(eden eden_pgo eden_nightly)
             LABELS=("Stable" "PGO (faster on most CPUs)" "Nightly (newest)") ;;
    yuzu)    TITLE="Yuzu";    BUILDS=(yuzu yuzu_ea); LABELS=("Mainline" "Early Access") ;;
    ryujinx) TITLE="Ryujinx";    BUILDS=(ryujinx ryujinx_emuendo)
             LABELS=("Ryujinx" "Ryujinx (Emuendo) - online play") ;;
    citron)  TITLE="Citron Neo"; BUILDS=(citron_neo); LABELS=("Citron Neo") ;;
    nxemu)   TITLE="NxEmu";      BUILDS=(nxemu);      LABELS=("NxEmu") ;;
    sudachi) TITLE="Sudachi";    BUILDS=(sudachi);    LABELS=("Sudachi") ;;
    suyu)    TITLE="Suyu";       BUILDS=(suyu);       LABELS=("Suyu") ;;
    # Eden started on its home screen (-qlaunch) instead of its game list
    home)    TITLE="Switch Home Menu"; BUILDS=(eden eden_pgo eden_nightly)
             LABELS=("Eden Stable" "Eden PGO" "Eden Nightly") ;;
    *) echo "Usage: $0 eden|yuzu|ryujinx|citron|nxemu|sudachi|suyu|home"; exit 2 ;;
esac

GUI=""
command -v yad >/dev/null 2>&1 && GUI=yad
# The window shows the emulator's icon in its title bar, like Switch Manager's: it opens as an X11 window (Xwayland
# on Batocera's Wayland), where it can hand its icon (--window-icon) to the window manager, and it says it is this
# F1 shortcut (switch-<id>.desktop) by name and class. A native Wayland window can't give its own icon, so the
# window manager showed its fallback. The Home Menu has no shortcut of its own and uses Eden's.
APP_ID="switch-$WHICH"
[[ "$WHICH" == home ]] && APP_ID="switch-eden"
X11_DISPLAY="${DISPLAY:-}"
if [[ -z "$X11_DISPLAY" ]]; then
    for socket in /tmp/.X11-unix/X*; do [[ -S "$socket" ]] && { X11_DISPLAY=":${socket##*/X}"; break; }; done
fi
gui() {   # gui yad|zenity <arguments>
    local program="$1"; shift
    (
        if [[ -n "$X11_DISPLAY" ]]; then
            export DISPLAY="$X11_DISPLAY" GDK_BACKEND=x11
            unset WAYLAND_DISPLAY
        fi
        if [[ "$program" == yad ]]; then exec -a "$APP_ID" yad --class="$APP_ID" --name="$APP_ID" "$@"
        else exec -a "$APP_ID" zenity "$@"; fi
    )
}
[[ -z "$GUI" ]] && command -v zenity >/dev/null 2>&1 && GUI=zenity

AVAIL=()
for i in "${!BUILDS[@]}"; do
    [[ -n "$(python3 "$HELPER" executable "${BUILDS[$i]}" 2>/dev/null)" ]] && AVAIL+=("$i")
done

# No pop-up program and not yet in a terminal: reopen in one so the question (or message) can be shown.
if [[ -z "$GUI" && "$MODE" != --in-terminal ]] && (( ${#AVAIL[@]} != 1 )); then
    exec "$DEST/switch-terminal.sh" "$0" "$WHICH" --in-terminal
fi

message() {
    if [[ -n "$GUI" ]]; then gui "$GUI" --info --title="$TITLE" --text="$1" --width=420 \
        $([[ "$GUI" == yad ]] && printf -- '--window-icon=%s' "$DEST/assets/icon-$WHICH.png") 2>/dev/null
    else printf '\n%s\n\n' "$1"; read -r -p "Press Enter to close..." _; fi
}

choose() {   # prints the chosen index
    local opts=() i c
    if [[ -n "$GUI" ]]; then
        for i in "${AVAIL[@]}"; do opts+=("$i" "${LABELS[$i]}"); done
        if [[ "$GUI" == yad ]]; then
            # each build with its emulator's icon in front, like the other add-ons' build lists
            local icon="$DEST/assets/list/$WHICH.png" rows=()
            [[ -f "$icon" ]] || icon="$DEST/assets/list/eden.png"
            for i in "${AVAIL[@]}"; do rows+=("$i" "$icon" "${LABELS[$i]}"); done
            gui yad --list --title="$TITLE" --text="Which $TITLE build do you want to open?" --window-icon="$DEST/assets/icon-$WHICH.png" \
                --column="#" --column="":IMG --column="Build" --hide-column=1 --print-column=1 --separator="" \
                --width=460 --height=300 "${rows[@]}" 2>/dev/null
        else
            gui zenity --list --title="$TITLE" --text="Which $TITLE build do you want to open?" \
                --column="#" --column="Build" --hide-column=1 --print-column=1 \
                --width=420 --height=300 "${opts[@]}" 2>/dev/null
        fi
    else
        printf '\n%s - which build?\n' "$TITLE" >&2
        local n=1
        for i in "${AVAIL[@]}"; do printf '  %d) %s\n' "$n" "${LABELS[$i]}" >&2; n=$((n+1)); done
        read -r -p "Choose [1-${#AVAIL[@]}]: " c || return 1
        [[ "$c" =~ ^[0-9]+$ ]] && (( c >= 1 && c <= ${#AVAIL[@]} )) || return 1
        printf '%s' "${AVAIL[$((c-1))]}"
    fi
}

if (( ${#AVAIL[@]} == 0 )); then
    if [[ "$(cat "$DEST/installed-by" 2>/dev/null)" == bua ]]; then
        message "$TITLE is not installed yet. Reinstall Switch in BUA or SBUA to get it."
    else
        message "$TITLE is not installed yet. Open Switch Manager (F1 > Applications) and choose Update everything."
    fi
    exit 1
fi
if [[ "$WHICH" == home ]]; then
    # the home menu takes the default emulator (Switch Manager > Settings) when it is an Eden build, else the
    # first Eden build installed; it never asks
    DEFAULT="$(python3 "$HELPER" default 2>/dev/null)"
    PICK="${AVAIL[0]}"
    for i in "${AVAIL[@]}"; do [[ "${BUILDS[$i]}" == "$DEFAULT" ]] && PICK="$i"; done
elif (( ${#AVAIL[@]} == 1 )); then
    PICK="${AVAIL[0]}"
else
    PICK="$(choose)" || exit 0
    PICK="$(printf '%s' "$PICK" | tr -d '[:space:]|')"
    [[ -n "$PICK" ]] || exit 0
fi
BUILD="${BUILDS[$PICK]}"
EXE="$(python3 "$HELPER" executable "$BUILD")"
[[ -x "$EXE" ]] || chmod +x "$EXE" 2>/dev/null

LOG_DIR="${SWITCH_LOG_DIR:-${USERDATA:-/userdata}/system/logs}"
mkdir -p "$LOG_DIR" 2>/dev/null
LOG="$LOG_DIR/switch-desktop.log"
: > "$LOG"
python3 "$HELPER" prepare "$BUILD" >>"$LOG" 2>&1 || true

COMMAND=("$EXE")
case "$(python3 "$HELPER" family "$BUILD")" in
    ryujinx) ROOT="$(python3 "$HELPER" ryujinx-root "$BUILD")"; mkdir -p "$ROOT"; COMMAND+=(--root-data-dir "$ROOT")
             # Ryujinx refuses to start as root (Batocera's only user): see tools/as-user.py
             if [[ -f "$DEST/tools/as-user.py" ]]; then
                 [[ "$EXE" == *.AppImage ]] && export APPIMAGE_EXTRACT_AND_RUN=1
                 COMMAND=(python3 "$DEST/tools/as-user.py" "${COMMAND[@]}")
             fi ;;
esac
[[ "$WHICH" == home ]] && COMMAND+=(-f -qlaunch)
if [[ "$EXE" == *.AppImage ]] && { [[ ! -e /dev/fuse ]] || { ! command -v fusermount >/dev/null 2>&1 && ! command -v fusermount3 >/dev/null 2>&1; }; }; then
    export APPIMAGE_EXTRACT_AND_RUN=1
fi
[[ -n "${DISPLAY:-}" ]] && export QT_QPA_PLATFORM="${QT_QPA_PLATFORM:-xcb}"
# From EmulationStation's Switch Apps entries: wait for the window to close, so ES comes back afterwards
if [[ "${SWITCH_FOREGROUND:-0}" == 1 ]]; then
    "${COMMAND[@]}" </dev/null >>"$LOG" 2>&1
    exit 0
fi
# Detached, so closing the menu does not close the emulator.
setsid "${COMMAND[@]}" </dev/null >>"$LOG" 2>&1 &
exit 0
