#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Opens a terminal window running a Switch script.  Usage: switch-terminal.sh <script> [args...]
TITLE="Switch"
for t in xterm lxterminal xfce4-terminal; do
    if command -v "$t" >/dev/null 2>&1; then
        case "$t" in
            # Backspace sends the terminal's own erase character, so it deletes in text prompts
            xterm) exec xterm -T "$TITLE" -fa Monospace -fs 13 -geometry 110x32 \
                       -xrm '*ptyInitialErase: true' -xrm '*backarrowKeyIsErase: true' -xrm '*metaSendsEscape: true' \
                       -e bash "$@" ;;
            *)     exec "$t" -T "$TITLE" -e "bash $(printf '%q ' "$@")" ;;
        esac
    fi
done
exec bash "$@"
