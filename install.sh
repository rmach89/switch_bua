#!/bin/bash
# switch_bua - Nintendo Switch emulation for Batocera (BUA-style add-on).
#
#   curl -fsSL https://raw.githubusercontent.com/rmach89/switch_bua/main/install.sh | bash
#
# Downloads this add-on, then runs lib/install.sh from it.
# Everything is inside main() so bash reads the whole file before running it
# (needed when the script arrives through curl | bash).

main() {
  local repo="${ADDON_REPO:-rmach89/switch_bua}" ref="${ADDON_REF:-main}" here tmp

  # Pixel Nostalgia builds ship Switch natively (same check as BUA).
  if [ -f /userdata/system/rgs.version ]; then
    echo "Team Pixel Nostalgia's build supports Switch emulation natively. No need to install it."
    return 0
  fi

  # Run from a local checkout if we're in one, otherwise download it.
  here="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" 2>/dev/null && pwd)"
  if [ -n "$here" ] && [ -f "$here/lib/install.sh" ]; then
    tmp="$here"
  else
    tmp="$(mktemp -d /userdata/tmp-switch-addon-src.XXXXXX 2>/dev/null || mktemp -d)"
    trap 'rm -rf "$tmp"' EXIT
    echo "Downloading switch_bua ($repo@$ref)..."
    curl -fsSL --retry 3 "https://github.com/$repo/archive/$ref.tar.gz" | tar -xz -C "$tmp" --strip-components=1 \
      || { echo "Download failed."; return 1; }
  fi

  if [ ! -t 0 ] && ( : </dev/tty ) 2>/dev/null; then
    bash "$tmp/lib/install.sh" --from "$tmp" "$@" </dev/tty
  else
    bash "$tmp/lib/install.sh" --from "$tmp" "$@"
  fi
}
main "$@"
