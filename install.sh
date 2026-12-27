#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Switch for Batocera - one-line installer. Plain text, no menus: it installs everything.
#
#   curl -fsSL https://raw.githubusercontent.com/rmach89/switch_bua/main/install.sh | bash
#
# Options go after "bash -s --", for example:
#   ... | bash -s -- --only eden_pgo,ryujinx   only these emulators
#   ... | bash -s -- --no-download             scripts only, no emulators
#   ... | bash -s -- --update                  update the add-on itself; keeps settings and downloaded emulators
#   ... | bash -s -- --check                   is a newer add-on version out? (exit 0 = up to date, 10 = update)
#   ... | bash -s -- --download-only           only save the package to /userdata/Switch-for-Batocera
#
# Run from BUA (Batocera Unofficial Add-ons) it also follows BUA's rules: it reports the installed version to
# BUA's Updater (bua_register; BUA_REGISTRATION_ONLY=1 only reports the latest one and installs nothing), BUA's
# Updater updates the add-on instead of Switch Manager, and EmulationStation is restarted at the end the way BUA
# expects. Installed from here, none of that changes anything.
# Ported from Switch 2 for Batocera (github.com/rmach89/Switch-2-for-Batocera).
#
# The token is only used for these downloads. It is never written to disk
# or shown in output.
set -euo pipefail

REPO="${SWITCH_REPO:-rmach89/switch_bua}"
BRANCH="${SWITCH_BRANCH:-main}"
# only --download-only keeps the package; installs run it from a temporary folder that is deleted afterwards
TARGET="${SWITCH_TARGET:-/userdata/Switch-for-Batocera}"
OLD_PACKAGE="/userdata/Switch-for-Batocera"
TOKEN="${GH_TOKEN:-${GITHUB_TOKEN:-}}"
USERDATA="${USERDATA:-/userdata}"
VERSION_FILE="$USERDATA/system/add-ons/Switch/addon-version"

say()  { printf '[Switch install] %s\n' "$*"; }
fail() { printf '[Switch install] ERROR: %s\n' "$*" >&2; exit 1; }
# BUA and SBUA run add-on installers with their own dialog defined as a function, and with bua_register when their
# Updater is there
from_bua() { declare -F bua_register >/dev/null 2>&1 || declare -F dialog >/dev/null 2>&1; }
# a message in BUA's window when BUA runs this, else on the terminal
tell() {
    say "$1"
    if from_bua; then { dialog --title "Switch for Batocera" --msgbox "$1" 8 64 </dev/tty >/dev/tty && clear >/dev/tty; } 2>/dev/null; fi
    return 0
}

[[ -d /userdata/system || -n "${SWITCH_TARGET:-}" ]] || fail "Run this on Batocera (no /userdata/system found)."
command -v curl >/dev/null 2>&1 || fail "curl is not available."
command -v tar  >/dev/null 2>&1 || fail "tar is not available."

INSTALLER_ARGS=()
MODE=direct
FORCE=0
while (( $# )); do
    case "$1" in
        --all|--yes|-y) MODE=direct ;;
        --only)         MODE=direct; INSTALLER_ARGS+=(--only "${2:?--only needs a list}"); shift ;;
        --only=*)       MODE=direct; INSTALLER_ARGS+=(--only "${1#*=}") ;;
        --no-download)  MODE=direct; INSTALLER_ARGS+=(--no-download) ;;
        --download-only) MODE=none ;;
        --update)       MODE=update ;;
        --check)        MODE=check ;;
        --force)        FORCE=1 ;;
        -h|--help)      sed -n '3,12p' "$0" 2>/dev/null || true; exit 0 ;;
        *) fail "Unknown option: $1" ;;
    esac
    shift
done

# Team Pixel Nostalgia's RGS build comes with Switch of its own: installing over it would replace RGS's Switch
# system in EmulationStation (the same check BUA's Switch entry makes)
if [[ -f /userdata/system/rgs.version && "$MODE" != check && "$FORCE" == 0 ]]; then
    [[ -n "${BUA_REGISTRATION_ONLY:-}" ]] && exit 0
    tell "Team Pixn comes with Switch. This add-on isn't needed and was not installed (--force installs it anyway)."
    exit 0
fi
[[ "$(uname -m)" == x86_64 || "$MODE" == check ]] \
    || fail "The Switch emulators publish Linux builds for x86_64 only (this is $(uname -m)). Nothing was installed."

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

# Token goes to curl through a config file so it never appears in 'ps' output.
AUTH=()
if [[ -n "$TOKEN" ]]; then
    printf 'header = "Authorization: Bearer %s"\n' "$TOKEN" > "$TMP/auth.conf"
    chmod 600 "$TMP/auth.conf"
    AUTH=(-K "$TMP/auth.conf")
fi
refused() {   # explain a 401/403/404 from GitHub
    if [[ -z "$TOKEN" ]]; then
        fail "GitHub refused the request. The repo is private: set GH_TOKEN to a read-only token first (see README)."
    fi
    fail "GitHub refused the request. Check that the token is valid, not expired, and has read access to $REPO."
}

latest_version() {   # the newest commit on the branch: the add-on's version
    local latest
    if ! latest="$(curl -fsS --retry 2 --connect-timeout 20 "${AUTH[@]}" -H "Accept: application/vnd.github.sha" \
                   "${SWITCH_COMMITS_URL:-https://api.github.com/repos/$REPO/commits/$BRANCH}" 2>"$TMP/curl.err")"; then
        grep -qE '404|401|403' "$TMP/curl.err" && refused
        fail "Could not reach GitHub: $(tr -d '\r' < "$TMP/curl.err" | tail -n 1)"
    fi
    printf '%s' "$latest" | tr -cd '0-9a-f'
}

# tell BUA's Updater which version this is; it offers an update (running this again) when the latest differs
register() {
    declare -F bua_register >/dev/null 2>&1 || return 0
    bua_register "Switch for Batocera ${1:0:7}" "" "" "" reinstall "" "" "" "switch-for-batocera:${1:0:7}"
}

# ------------------------------------------- BUA's Updater asking for the latest --
if [[ -n "${BUA_REGISTRATION_ONLY:-}" ]]; then
    LATEST="$(latest_version)"
    [[ -n "$LATEST" ]] || exit 1
    register "$LATEST"
    exit 0
fi

# ------------------------------------------- check for a newer add-on version --
if [[ "$MODE" == check ]]; then
    LATEST="$(latest_version)"
    INSTALLED="$( { head -n 1 "$VERSION_FILE" 2>/dev/null || true; } | tr -cd '0-9a-f')"
    printf 'installed=%s\nlatest=%s\n' "${INSTALLED:-unknown}" "${LATEST:-unknown}"
    [[ -n "$LATEST" ]] || fail "GitHub returned no version."
    # The installed version is the short commit ID from the package folder's name
    # (7 characters or more); GitHub answers with the full one.
    if [[ ${#INSTALLED} -ge 7 && "$LATEST" == "$INSTALLED"* ]]; then exit 0; fi
    exit 10
fi

# --------------------------------------------------- download the package --
URL="${SWITCH_TARBALL:-https://api.github.com/repos/$REPO/tarball/$BRANCH}"
say "Downloading $REPO ($BRANCH)..."
CURL=(curl -fL --retry 3 --connect-timeout 20 -o "$TMP/pkg.tar.gz")
[[ "$URL" == https://api.github.com/* ]] && CURL+=("${AUTH[@]}")
if ! "${CURL[@]}" "$URL" 2>"$TMP/curl.err"; then
    grep -qE '404|401|403' "$TMP/curl.err" && refused
    fail "Download failed: $(tr -d '\r' < "$TMP/curl.err" | tail -n 1)"
fi

mkdir -p "$TMP/x"
tar -xzf "$TMP/pkg.tar.gz" -C "$TMP/x" || fail "The download is not a valid package archive."
SRC="$(find "$TMP/x" -mindepth 1 -maxdepth 1 -type d | head -n 1)"
[[ -f "$SRC/Install-Switch.sh" ]] || fail "Downloaded package is incomplete."
# GitHub names the archive folder <owner>-<repo>-<commit>; that commit is
# the add-on version. The installer records it for "Update this add-on".
SHA="${SRC##*-}"
printf '%s\n%s\n' "$SHA" "$(date '+%Y-%m-%d %H:%M')" > "$SRC/.addon-version"

chmod +x "$SRC"/*.sh 2>/dev/null || true

# the package copy earlier versions kept in /userdata; nothing uses it any more
remove_old_package() {
    [[ -z "${SWITCH_TARGET:-}" && -f "$OLD_PACKAGE/Install-Switch.sh" ]] || return 0
    rm -rf "$OLD_PACKAGE" && say "Removed the old package copy in $OLD_PACKAGE (no longer needed)."
}

# after an install from BUA: BUA's Updater updates the add-on from now on, BUA hears the version, and
# EmulationStation restarts once, last, to read the Switch system (BUA catches killall -9 and restarts it when
# BUA closes)
installed() {
    local dest="$USERDATA/system/add-ons/Switch"
    if from_bua; then
        printf 'bua\n' > "$dest/installed-by" 2>/dev/null || true
        register "$SHA"
        killall -9 emulationstation 2>/dev/null || true
    else
        rm -f "$dest/installed-by"
    fi
}

# ------------------------------------------------------------------ install --
case "$MODE" in
    none)
        # Swapped in only after the download fully succeeded.
        rm -rf "$TARGET.new"
        mkdir -p "$(dirname "$TARGET")"
        cp -a "$SRC" "$TARGET.new"
        rm -rf "$TARGET"
        mv "$TARGET.new" "$TARGET"
        say "Package saved to $TARGET. Install any time with: bash $TARGET/Install-Switch.sh" ;;
    direct)
        # Switch Manager has no Update everything then, so BUA's update brings the emulators up to date too
        from_bua && INSTALLER_ARGS+=(--update-emulators)
        bash "$SRC/Install-Switch.sh" "${INSTALLER_ARGS[@]}" && rc=0 || rc=$?
        (( rc == 0 || rc == 2 )) && { remove_old_package; installed; }
        # 2: installed, with something for the user to look at. BUA would take it as failed and not record the add-on
        (( rc == 2 )) && from_bua && rc=0
        exit "$rc" ;;
    update)
        # Scripts, menus and configs only; downloaded emulators and settings stay.
        bash "$SRC/Install-Switch.sh" --no-download && rc=0 || rc=$?
        say "Add-on updated to version ${SHA:0:7}."
        (( rc == 0 || rc == 2 )) && { remove_old_package; installed; }
        exit "$rc" ;;
esac
