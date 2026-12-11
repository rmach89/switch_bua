#!/bin/bash
# switch_bua uninstaller. Unlike BUA's own switch_uninstall.sh,
# which is an empty stub, this actually removes the install.
# Keeps games, keys, firmware and saves.  Options: --yes | --purge

if [ -x /userdata/system/switch-addon/bin/uninstall.sh ]; then
  exec bash /userdata/system/switch-addon/bin/uninstall.sh "$@"
fi
here="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" 2>/dev/null && pwd)"
if [ -f "$here/lib/uninstall.sh" ]; then
  exec bash "$here/lib/uninstall.sh" "$@"
fi
echo "Switch add-on is not installed."
