#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Switch for Batocera installer. Plain text, no questions.
# Ported from Switch 2 for Batocera (github.com/rmach89/Switch-2-for-Batocera).
#
# Run from the package folder (install.sh does this for you):
#   bash Install-Switch.sh [--no-download] [--only eden,eden_pgo,ryujinx,...]
#
# Builds: eden eden_pgo eden_nightly ryujinx nxemu
# Optional (Switch Manager > Optional emulators, or --only): citron_neo sudachi suyu yuzu yuzu_ea
#
# Exit codes: 0 ok, 1 install error, 2 installed but the check found problems.
set -u

SOURCE_ROOT="$(cd "$(dirname "$0")" && pwd)"
USERDATA="${USERDATA:-/userdata}"
DEST="$USERDATA/system/add-ons/Switch"
ES_DEST="$USERDATA/system/configs/emulationstation"
ROM_DIR="$USERDATA/roms/switch"
APPS_USER="$USERDATA/system/.local/share/applications"
APPS_SYS="${APPS_SYS:-/usr/share/applications}"
SERVICE_DIR="$USERDATA/system/services"
CUSTOM_SH="$USERDATA/system/custom.sh"
BACKUP_DIR="$DEST/install-backups/$(date +%Y%m%d-%H%M%S)"

DO_DOWNLOAD=1; ONLY=""; UPDATE_EMULATORS=0
while (( $# )); do
    case "$1" in
        --no-download) DO_DOWNLOAD=0 ;;
        --update-emulators) UPDATE_EMULATORS=1 ;;   # also bring the installed ones up to date
        --only) ONLY="${2:-}"; shift ;;
        --only=*) ONLY="${1#*=}" ;;
        --yes|-y|--all) ;;
        *) printf 'Unknown option: %s\n' "$1" >&2; exit 1 ;;
    esac
    shift
done

log()  { printf '[Switch install] %s\n' "$*"; }
warn() { printf '[Switch install] WARNING: %s\n' "$*" >&2; }
fail() { printf '[Switch install] ERROR: %s\n' "$*" >&2; exit 1; }

[[ -d "$USERDATA/system" ]] || fail "Cannot find $USERDATA/system. Run this on Batocera."
[[ "$(uname -m)" == x86_64 ]] || fail "The Switch emulators publish Linux builds for x86_64 only (this is $(uname -m))."
command -v python3 >/dev/null 2>&1 || fail "Python 3 is missing."

ADDON_SRC="$SOURCE_ROOT/system/add-ons/Switch"
ES_SRC="$SOURCE_ROOT/system/configs/emulationstation"
for f in "$ADDON_SRC/Launch.sh" "$ADDON_SRC/switch-launch.py" "$ADDON_SRC/Switch-Updater.py" \
         "$SOURCE_ROOT/system/services/switch" "$ES_SRC/es_systems_switch.cfg" "$ES_SRC/es_features_switch.cfg"; do
    [[ -f "$f" ]] || fail "Package file missing: $f"
done
if [[ "$(cd "$ADDON_SRC" && pwd -P)" == "$(mkdir -p "$DEST" && cd "$DEST" && pwd -P)" ]]; then
    fail "The package is inside $DEST. Unpack it into its own folder and run the installer from there."
fi
FREE_MB="$(df -Pm "$USERDATA" | awk 'NR==2{print $4}')"
(( ${FREE_MB:-0} >= 3072 )) || warn "Only ${FREE_MB:-?} MB free on userdata; the emulators need about 2 GB."

# ------------------------------------------------- other Switch add-ons --
# Their program files go; their emulator settings, saves and games stay, and the emulators here find them.
OLD=0
remove_old() { [[ -e "$1" || -L "$1" ]] && { rm -rf "$1"; OLD=1; }; }
# Foclabroc's pack (also what BUA's Switch entry installs)
remove_old "$USERDATA/system/switch"
remove_old "$SERVICE_DIR/foclaswitch"
for f in "Switch AppImages Updater.sh" "Switch Updater.sh" "Switch Updater40.sh" "Sudachi Qlauncher.sh" \
         "Suyu Qlauncher.sh" ryujinx_config.sh yuzu_config.sh citron_config.sh; do
    remove_old "$USERDATA/roms/ports/$f"; remove_old "$USERDATA/roms/ports/$f.keys"
done
for f in ryujinx_config eden_config citron_config eden_qlaunch; do
    remove_old "$ROM_DIR/$f.xci_config"; remove_old "$ROM_DIR/$f.xci_config.keys"
done
# Kenji-NX, which this add-on no longer installs, and the old hand-download folder
rm -f "$DEST/tools/not-root.so"   # replaced by tools/as-user.py
rm -rf "$DEST/emulators/kenji_nx.AppImage" "$DEST/emulators/kenji_nx" "$DEST/icons/kenji_nx".{png,svg,stamp} "$DEST/manual" \
       "$APPS_USER/switch-kenji.desktop" "$APPS_SYS/switch-kenji.desktop"
# BUA's and SBUA's own Switch add-on: add-ons/switch (this one is add-ons/Switch), its start-up line, F1 entries and
# Batocera 44 plug-in. Its settings and saves are in configs/ and saves/switch, for Switch Manager to bring over.
BUA_DIR="$USERDATA/system/add-ons/switch"
if [[ -f "$BUA_DIR/switch_config.py" && ! "$BUA_DIR" -ef "$DEST" ]]; then
    # the emulators' own values back for what was chosen in ES, as its uninstaller does
    timeout 60 python3 "$BUA_DIR/switch_config.py" --restore >/dev/null 2>&1
    for f in "$APPS_SYS"/switch-*.desktop "$APPS_USER"/switch-*.desktop; do   # links to these first
        grep -qs '/add-ons/switch/' "$f" && remove_old "$f"
    done
    for f in "$USERDATA"/system/.local/lib/python3*/site-packages/batocera_launch_switch \
             "$USERDATA"/system/.local/lib/python3*/site-packages/batocera_launch_switch-*.dist-info; do
        remove_old "$f"
    done
    [[ -f "$CUSTOM_SH" ]] && sed -i '\|/add-ons/switch/restore-desktop.sh|d' "$CUSTOM_SH"
    [[ -f "$USERDATA/system/batocera.conf" ]] && sed -i '/^switch\.bezel=none$/d' "$USERDATA/system/batocera.conf"
    remove_old "$BUA_DIR"
fi
# the first switch_bua (switch-addon) and batocera-nx
remove_old "$USERDATA/system/switch-addon"
remove_old "$USERDATA/system/nx"
for f in "$APPS_USER"/switch-addon-*.desktop "$APPS_SYS"/switch-addon-*.desktop "$APPS_SYS"/nx-*.desktop; do
    remove_old "$f"
done
for f in "Switch Emulator Updater.sh" "Switch Uninstall.sh" "Uninstall Switch Emulators.sh"; do
    grep -qs 'switch-addon\|batocera-nx\|/system/nx/' "$USERDATA/roms/ports/$f" && remove_old "$USERDATA/roms/ports/$f"
done
if [[ -f "$CUSTOM_SH" ]]; then
    sed -i -e '\|/userdata/system/switch/extra/batocera-switch-startup|d' \
           -e '\|/system/switch-addon/bin/desktop.sh|d' "$CUSTOM_SH"
fi
remove_old "$USERDATA/system/configs/evmapy/switch.keys"
(( OLD )) && log "Removed the program files of an earlier Switch add-on (its settings, saves and games are kept)."

# ---------------------------------------------------------------- backup --
mkdir -p "$BACKUP_DIR" || fail "Cannot create $BACKUP_DIR"
find "$DEST" -maxdepth 1 -type f ! -name '.github-token' -exec cp -a {} "$BACKUP_DIR/" \; 2>/dev/null
for name in es_systems_switch.cfg es_features_switch.cfg; do
    [[ -f "$ES_DEST/$name" ]] && cp -a "$ES_DEST/$name" "$BACKUP_DIR/"
done
ls -1dt "$DEST"/install-backups/*/ 2>/dev/null | tail -n +6 | xargs -r rm -rf

# --------------------------------------------------------------- install --
cp -a "$ADDON_SRC/." "$DEST/" || fail "Failed copying the add-on files."
[[ -f "$DEST/updater.conf" ]] || cp "$DEST/updater.conf.default" "$DEST/updater.conf"
chmod +x "$DEST"/*.sh "$DEST"/*.py "$DEST/switch-manager" 2>/dev/null
CONTENT_DIR="$USERDATA/updates_dlc/switch-content"
mkdir -p "$DEST/emulators" "$ES_DEST" "$ROM_DIR" "$CONTENT_DIR/updates" "$CONTENT_DIR/dlc" "$USERDATA/saves/switch" \
    "$USERDATA/bios/switch"
cp -f "$ES_SRC/es_systems_switch.cfg" "$ES_SRC/es_features_switch.cfg" "$ES_DEST/" \
    || fail "Failed copying the EmulationStation files."
if [[ ! -f "$ROM_DIR/_info.txt" ]] || grep -q "Updates and DLC can sit in this folder too\|/userdata/switch-content/" "$ROM_DIR/_info.txt"; then
    printf '%s\n' "Switch games (.nsp, .xci, .nsz, .xcz, .nro) dumped from a console you own." \
        "Updates go in $CONTENT_DIR/updates, DLC in $CONTENT_DIR/dlc." > "$ROM_DIR/_info.txt"
fi
[[ -f "$CONTENT_DIR/_info.txt" ]] || printf '%s\n' "Switch updates (in updates/) and DLC (in dlc/): .nsp, .nsz, .xci, .xcz." \
    "Every emulator uses them from here without installing them." > "$CONTENT_DIR/_info.txt"
[[ -f "$SOURCE_ROOT/install.sh" ]] && cp -f "$SOURCE_ROOT/install.sh" "$DEST/install.sh" && chmod +x "$DEST/install.sh"
if [[ -f "$SOURCE_ROOT/.addon-version" ]]; then cp -f "$SOURCE_ROOT/.addon-version" "$DEST/addon-version"
else rm -f "$DEST/addon-version"; fi
log "Installed the add-on to $DEST and the Switch system to $ES_DEST"
MOVED="$(USERDATA="$USERDATA" python3 "$DEST/switch.py" move-old-content 2>/dev/null)"
[[ -n "$MOVED" && "$MOVED" != "nothing to move" ]] && log "$MOVED"
STRAY="$(USERDATA="$USERDATA" python3 "$DEST/switch.py" move-content --list 2>/dev/null | wc -l)"
(( STRAY > 0 )) && log "$STRAY update and DLC file(s) are in the games folder: Switch Manager > Settings > Updates and DLC moves them to $CONTENT_DIR/updates and /dlc."

changed="$(USERDATA="$USERDATA" python3 "$DEST/switch.py" migrate-conf 2>/dev/null)"
[[ "$changed" == 0\ * ]] || log "batocera.conf: $changed (to this add-on's names; backup batocera.conf.switch-bak)"

# ---------------------------------------------------------- boot service --
mkdir -p "$SERVICE_DIR"
cp -f "$SOURCE_ROOT/system/services/switch" "$SERVICE_DIR/switch" && chmod +x "$SERVICE_DIR/switch" \
    || fail "Could not install the boot service."
SERVICE_HINT=1
command -v batocera-services >/dev/null 2>&1 && batocera-services enable switch >/dev/null 2>&1 && SERVICE_HINT=""

# ------------------------------------------------------------- emulators --
RESULT=0
if (( DO_DOWNLOAD )); then
    log "Downloading the emulators (this can take a while)..."
    ARGS=(--install-missing)
    [[ -n "$ONLY" ]] && ARGS+=(--only "$ONLY")
    USERDATA="$USERDATA" python3 "$DEST/Switch-Updater.py" "${ARGS[@]}" \
        || warn "Some emulators could not be downloaded (see above). Switch Manager > Update everything, or installing again, tries again."
    if (( UPDATE_EMULATORS )); then
        BUILDS="$(USERDATA="$USERDATA" python3 "$DEST/switch.py" installed 2>/dev/null | paste -sd, -)"
        [[ -n "$BUILDS" ]] && { USERDATA="$USERDATA" python3 "$DEST/Switch-Updater.py" --update --only "$BUILDS" \
            || warn "Some emulators could not be updated (see above); the installed builds stay."; }
    fi
fi
USERDATA="$USERDATA" python3 "$DEST/switch.py" link-saves 2>&1 | sed 's/^/[Switch install] /'

USERDATA="$USERDATA" APPS_SYS="$APPS_SYS" bash "$DEST/switch-shortcuts.sh" \
    && log "F1 menu: Applications > the installed emulators and Switch Manager." \
    || warn "Could not make the F1 shortcuts."
[[ -n "$SERVICE_HINT" ]] && log "Turn on the 'switch' service (Main menu > System settings > Services) so the F1 shortcuts come back after a reboot."

log "Checking..."
USERDATA="$USERDATA" bash "$DEST/Switch-Check.sh" || RESULT=2
curl -fs http://127.0.0.1:1234/reloadgames >/dev/null 2>&1 || true
log "Done. Restart EmulationStation (Main menu > Quit > Restart EmulationStation) to see the Switch system."
exit "$RESULT"
