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

[[ -d /userdata/system || -n "${SWITCH_TARGET:-}" ]] || fail "Run this on Batocera (no /userdata/system found)."
command -v curl >/dev/null 2>&1 || fail "curl is not available."
command -v tar  >/dev/null 2>&1 || fail "tar is not available."

INSTALLER_ARGS=()
MODE=direct
while (( $# )); do
    case "$1" in
        --all|--yes|-y) MODE=direct ;;
        --only)         MODE=direct; INSTALLER_ARGS+=(--only "${2:?--only needs a list}"); shift ;;
        --only=*)       MODE=direct; INSTALLER_ARGS+=(--only "${1#*=}") ;;
        --no-download)  MODE=direct; INSTALLER_ARGS+=(--no-download) ;;
        --download-only) MODE=none ;;
        --update)       MODE=update ;;
        --check)        MODE=check ;;
        -h|--help)      sed -n '3,12p' "$0" 2>/dev/null || true; exit 0 ;;
        *) fail "Unknown option: $1" ;;
    esac
    shift
done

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

# ------------------------------------------- check for a newer add-on version --
if [[ "$MODE" == check ]]; then
    if ! LATEST="$(curl -fsS --retry 2 --connect-timeout 20 "${AUTH[@]}" -H "Accept: application/vnd.github.sha" \
                   "${SWITCH_COMMITS_URL:-https://api.github.com/repos/$REPO/commits/$BRANCH}" 2>"$TMP/curl.err")"; then
        grep -qE '404|401|403' "$TMP/curl.err" && refused
        fail "Could not reach GitHub: $(tr -d '\r' < "$TMP/curl.err" | tail -n 1)"
    fi
    LATEST="$(printf '%s' "$LATEST" | tr -cd '0-9a-f')"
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
        bash "$SRC/Install-Switch.sh" "${INSTALLER_ARGS[@]}" && rc=0 || rc=$?
        (( rc == 0 || rc == 2 )) && remove_old_package
        exit "$rc" ;;
    update)
        # Scripts, menus and configs only; downloaded emulators and settings stay.
        bash "$SRC/Install-Switch.sh" --no-download && rc=0 || rc=$?
        (( rc == 0 || rc == 2 )) && remove_old_package
        say "Add-on updated to version ${SHA:0:7}."
        exit "$rc" ;;
esac
