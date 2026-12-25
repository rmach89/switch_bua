#!/bin/bash
# switch_bua uninstaller. Unlike BUA's own switch_uninstall.sh,
# which is an empty stub, this actually removes the install.
# Keeps games, keys, firmware and saves.  Option: --purge (also delete emulator settings)

ADDON_UNINSTALL="${SWA_USERDATA:-/userdata}/system/switch-addon/bin/uninstall.sh"
if [ -x "$ADDON_UNINSTALL" ]; then
  exec bash "$ADDON_UNINSTALL" "$@"
fi
here="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" 2>/dev/null && pwd)"
if [ -f "$here/lib/uninstall.sh" ]; then
  exec bash "$here/lib/uninstall.sh" "$@"
fi
echo "Switch add-on is not installed."
