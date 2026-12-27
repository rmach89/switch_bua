#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Switch Update: updates the add-on itself from GitHub, then every emulator build that is installed. Run from
# F1 > Applications > Switch Manager > Update everything, or:  bash /userdata/system/add-ons/Switch/Update-Switch.sh
# Ported from Switch 2 for Batocera (github.com/rmach89/Switch-2-for-Batocera).
#
# With SWITCH_UI=window (Switch Manager) nothing is asked: the steps and the summary are printed, and what would
# have been asked comes back as a line the window acts on (@@token-needed@@, @@token-refused@@).
# A public repo needs no token; a private one needs a read-only token to update the add-on itself.
set -u

main() {
    local USERDATA="${USERDATA:-/userdata}"
    local DEST="${SWITCH_ADDON_DIR:-$USERDATA/system/add-ons/Switch}"
    local INSTALL_SH="$DEST/install.sh"
    local UPDATER="$DEST/Switch-Updater.py"
    local TOKEN_FILE="$DEST/.github-token"
    local LOG="$DEST/update.log"
    local TITLE="Switch Update"

    local UI=text
    [[ "${SWITCH_UI:-}" == window ]] && UI=window

    msg() {
        if [[ $UI == window ]]; then printf '@@summary@@\n%b\n' "$1"
        else printf '\n%b\n\n' "$1"; fi
    }
    yesno() {   # in the window: only remembering a token, when it was asked for there
        if [[ $UI == window ]]; then [[ "$1" == Remember* && "${SWITCH_REMEMBER:-0}" == 1 ]]
        elif [[ -t 0 ]]; then local a; read -r -p "$(printf '%b' "$1") [y/N] " a; [[ "$a" == [yY]* ]]
        else return 1; fi
    }
    ask_token() {   # prints the token, or nothing if skipped
        if [[ $UI == window ]]; then
            [[ -n "${SWITCH_TOKEN:-}" ]] && printf '%s' "$SWITCH_TOKEN" || echo "@@token-needed@@" >&2
        elif [[ -t 0 ]]; then
            local t; printf '%b\n' "$1" >&2; read -rs -p "Token (Enter to skip): " t >&2 || true; echo >&2; printf '%s' "$t"
        fi
    }

    [[ -d "$DEST" ]] || { msg "The Switch add-on is not installed."; return 1; }
    : > "$LOG"
    local summary=""

    # ------------------------------------------------------ 1. the add-on --
    if [[ "$(cat "$DEST/installed-by" 2>/dev/null)" == bua ]]; then
        # installed from BUA: BUA's Updater updates the add-on itself (its rules: no self-updater)
        summary+="Add-on: installed from BUA, so BUA's Updater updates it.\n\n"
    elif [[ ! -f "$INSTALL_SH" ]]; then
        summary+="Add-on: can't update from here (it was installed from a zip).\nInstall once with the curl command from the README to enable this.\n\n"
    else
        local TOKEN="" remembered=0 new_token=0 no_token_ok=0
        if [[ -s "$TOKEN_FILE" ]]; then
            TOKEN="$(tr -d '[:space:]' < "$TOKEN_FILE")"; remembered=1
        else
            # A public repo needs no token: try without one first, and only
            # ask if GitHub refuses (the repo is private).
            local probe
            probe="$(GH_TOKEN="" GITHUB_TOKEN="" bash "$INSTALL_SH" --check 2>&1)"
            if printf '%s' "$probe" | grep -q 'refused'; then
                TOKEN="$(ask_token "The add-on's GitHub repo is private.\n\nPaste your read-only GitHub token (starts with github_pat_), or leave it empty to update only the emulators.")"
                TOKEN="$(printf '%s' "$TOKEN" | tr -d '[:space:]')"
                [[ -n "$TOKEN" ]] && new_token=1
            else
                no_token_ok=1
            fi
        fi

        if [[ -z "$TOKEN" ]] && (( ! no_token_ok )); then
            summary+="Add-on: skipped (no token).\n\n"
        else
            echo "[Switch Update] Checking for a newer add-on version..."
            local out rc
            out="$(GH_TOKEN="$TOKEN" bash "$INSTALL_SH" --check 2>&1)"; rc=$?
            printf '%s\n' "$out" >> "$LOG"
            local installed latest
            installed="$(printf '%s\n' "$out" | sed -n 's/^installed=//p')"
            latest="$(printf '%s\n' "$out" | sed -n 's/^latest=//p')"
            case $rc in
                0)  summary+="Add-on: up to date (version ${latest:0:7}).\n\n" ;;
                10) echo "[Switch Update] Updating the add-on ${installed:0:7} -> ${latest:0:7}..."
                    if GH_TOKEN="$TOKEN" bash "$INSTALL_SH" --update 2>&1 | tee -a "$LOG"; [[ ${PIPESTATUS[0]} -eq 0 || ${PIPESTATUS[0]} -eq 2 ]]; then
                        summary+="Add-on: updated to version ${latest:0:7}.\n\n"
                    else
                        summary+="Add-on: update failed (see $LOG).\n\n"
                    fi ;;
                *)  summary+="Add-on: $(printf '%s\n' "$out" | grep 'ERROR' | tail -n 1 | sed 's/.*ERROR: //')\n\n"
                    if (( remembered )) && printf '%s' "$out" | grep -q 'refused'; then
                        [[ $UI == window ]] && echo "@@token-refused@@"
                        yesno "GitHub refused the saved token (expired or removed?).\n\nForget it so you're asked for a new one next time?" && rm -f "$TOKEN_FILE"
                    fi
                    new_token=0 ;;
            esac
            if (( new_token )) && [[ $rc -eq 0 || $rc -eq 10 ]]; then
                if yesno "Remember this token on this Batocera, so you aren't asked next time?\n\nIt's stored in the add-on folder, readable only by Batocera's root user, and deleted on uninstall."; then
                    (umask 077; printf '%s\n' "$TOKEN" > "$TOKEN_FILE"); chmod 600 "$TOKEN_FILE"
                fi
            fi
        fi
        TOKEN=""
    fi

    # --------------------------------------------------- 2. the emulators --
    # Re-read: the add-on update may have installed a newer updater.
    local builds
    builds="$(USERDATA="$USERDATA" python3 "$DEST/switch.py" installed 2>/dev/null | paste -sd, -)"
    if [[ -z "$builds" ]]; then
        summary+="Emulators: none installed yet (Switch Manager > Update everything installs them)."
        echo "[Switch Update] Installing the emulators..."
        python3 "$UPDATER" --install-missing 2>&1 | tee -a "$LOG" >/dev/null
        builds="$(USERDATA="$USERDATA" python3 "$DEST/switch.py" installed 2>/dev/null | paste -sd, -)"
        [[ -n "$builds" ]] && summary="${summary%Emulators: none*}Emulators: installed $builds."
    elif ! command -v python3 >/dev/null 2>&1 || [[ ! -f "$UPDATER" ]]; then
        summary+="Emulators: can't update (Python 3 or the updater is missing)."
    else
        # default emulators not installed yet (one added to the add-on, or one that failed before) are installed
        # first; optional ones (Citron Neo, Sudachi, Suyu, Yuzu) only from Switch Manager > Optional emulators
        echo "[Switch Update] Installing any missing emulators..."
        local eout
        eout="$(python3 "$UPDATER" --install-missing 2>&1 | tee -a "$LOG")"
        echo "[Switch Update] Checking emulator builds: ${builds//,/ }"
        eout+=$'\n'"$(python3 "$UPDATER" --update --only "$builds" 2>&1 | tee -a "$LOG")"
        if grep -q 'Installed/updated:' <<<"$eout"; then
            summary+="Emulators: $(grep 'Installed/updated:' <<<"$eout" | sed 's/.*Installed\/updated: //' | paste -sd ';' - | sed 's/;/; /g')"
        else
            summary+="Emulators: all up to date."
        fi
        if grep -q 'ERROR' <<<"$eout"; then
            summary+="\n\nSome checks failed:\n$(grep 'ERROR' <<<"$eout" | sed 's/.*ERROR: /  /' | head -n 8)"
        fi
    fi

    msg "$summary\n\nFull log: $LOG"
    return 0
}

# Everything runs inside main(), which bash reads in full first, so the
# add-on update can safely replace this file while it runs.
main "$@"
exit $?
