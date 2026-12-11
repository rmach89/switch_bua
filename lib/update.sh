#!/bin/bash
# Switch emulator updater. Same sources and file names as Foclabroc's
# appimage_updater.sh, so the pack's launcher finds them:
#   /userdata/system/switch/appimages/{eden-emu,eden-pgo,eden-nightly,citron-emu}.AppImage
#   /userdata/system/switch/appimages/ryujinx-extracted/usr/bin/Ryujinx
#
#   update.sh               update all five
#   update.sh eden-emu ...  only these
#   update.sh --check       show installed vs latest, change nothing

set -u
. "$(dirname "$(readlink -f "$0")")/common.sh"
load_conf

CURL="curl -fsSL --retry 3 --retry-delay 2 --connect-timeout 10"
CHECK=0; [ "${1:-}" = --check ] && { CHECK=1; shift; }
STAGE="$SWITCH/appimages-updater-temp"

json_field() {
  python3 -c 'import json,sys; print(json.load(sys.stdin).get(sys.argv[1],""))' "$1" 2>/dev/null \
  || grep -oE "\"$1\" *: *\"[^\"]+\"" | head -n1 | sed -E 's/.*: *"([^"]+)"/\1/'
}

is_steamdeck() {
  local p v
  p="$(tr 'A-Z' 'a-z' < /sys/class/dmi/id/product_name 2>/dev/null)"
  v="$(tr 'A-Z' 'a-z' < /sys/class/dmi/id/sys_vendor 2>/dev/null)"
  case "$p" in jupiter|galileo|*"steam deck"*) return 0 ;; esac
  [ "$v" = valve ]
}

# --- resolvers: print "VERSION URL" ----------------------------------------
eden_channel() { # <stable|nightly> <gcc-standard|clang-pgo>
  local host="https://$1.eden-emu.dev" json tag base short
  json="$($CURL "$host/latest/release.json")" || return 1
  tag="$(printf '%s' "$json" | json_field tag_name)"; [ -n "$tag" ] || return 1
  base="$(printf '%s' "$json" | json_field base)"; base="${base:-$host}"
  if [ "$1" = nightly ]; then short="${tag#*.}"; else short="$tag"; fi
  echo "$tag $base/$tag/Eden-Linux-$short-amd64-$2.AppImage"
}

citron_latest() { # Citron nightly from Nextendo (what Foclabroc's updater uses now)
  local page path
  page="$($CURL https://git.nextendo.network/NextendoNetwork/citron-nextendo/releases/tag/nightly-linux)" || return 1
  path="$(printf '%s' "$page" | grep -Eo '/NextendoNetwork/citron-nextendo/releases/download/nightly-linux/citron_nightly-[0-9a-f]+-linux-x86_64_v3\.AppImage' | head -n1)"
  [ -n "$path" ] || return 1
  echo "$(basename "$path" | sed -E 's/citron_nightly-([0-9a-f]+)-.*/nightly-\1/') https://git.nextendo.network$path"
}

ryujinx_latest() {
  local page v
  page="$($CURL https://git.ryujinx.app/Ryubing/Canary/releases)" || return 1
  v="$(printf '%s' "$page" | grep -oE 'releases/download/[0-9.]+' | head -n1 | sed 's#.*/##')"
  [ -n "$v" ] || return 1
  echo "$v https://git.ryujinx.app/Ryubing/Canary/releases/download/$v/ryujinx-canary-$v-x64.AppImage"
}

resolve() {
  local o=""
  case "$1" in
    eden-emu) o="$EDEN_URL" ;; eden-pgo) o="$EDEN_PGO_URL" ;; eden-nightly) o="$EDEN_NIGHTLY_URL" ;;
    citron-emu) o="$CITRON_URL" ;; ryujinx-emu) o="$RYUJINX_URL" ;;
  esac
  if [ -n "$o" ]; then echo "custom-$(printf '%s' "$o" | md5sum | cut -c1-8) $o"; return; fi
  case "$1" in
    eden-emu)     eden_channel stable gcc-standard ;;
    eden-pgo)     eden_channel stable clang-pgo ;;
    eden-nightly) eden_channel nightly gcc-standard ;;
    citron-emu)   citron_latest ;;
    ryujinx-emu)
      if is_steamdeck; then echo "1.3.351-steamdeck $RYUJINX_STEAMDECK_URL"
      else ryujinx_latest || echo "1.3.351-fallback $RYUJINX_FALLBACK_URL"; fi ;;
  esac
}

# --- install ----------------------------------------------------------------
valid_download() { # ELF AppImage or gzip tarball, and >20 MB (Foclabroc's threshold)
  local magic; magic="$(head -c4 "$1" | od -An -tx1 | tr -d ' \n')"
  [ "$(stat -c%s "$1")" -ge 20000000 ] || return 1
  case "$magic" in 7f454c46|1f8b*) return 0 ;; *) return 1 ;; esac
}

install_ryujinx() { # <downloaded file>
  local f="$1" tmp="$APPIMAGES/ryujinx-extracted-tmp"
  rm -rf "$tmp"; mkdir -p "$tmp"
  if [ "$(head -c2 "$f" | od -An -tx1 | tr -d ' \n')" = 1f8b ]; then
    tar -xzf "$f" -C "$tmp" || return 1
    [ -d "$tmp/usr/bin" ] || { d="$(find "$tmp" -maxdepth 3 -type d -path '*/usr/bin' | head -n1)"; [ -n "$d" ] && tmp="$(dirname "$(dirname "$d")")"; }
  else
    chmod +x "$f"; ( cd "$tmp" && "$f" --appimage-extract >/dev/null 2>&1 ) || return 1
    tmp="$tmp/squashfs-root"
  fi
  [ -x "$tmp/usr/bin/Ryujinx" ] || { log "ryujinx: no usr/bin/Ryujinx in download"; rm -rf "$APPIMAGES/ryujinx-extracted-tmp"; return 1; }
  rm -rf "$APPIMAGES/ryujinx-extracted"
  mv "$tmp" "$APPIMAGES/ryujinx-extracted"
  rm -rf "$APPIMAGES/ryujinx-extracted-tmp" "$APPIMAGES/ryujinx-emu.AppImage"
  chmod +x "$SWITCH/extra/ryu_wrapper" 2>/dev/null
  return 0
}

update_one() {
  local emu="$1" key line ver url cur f
  key="$(echo "$emu" | tr 'a-z-' 'A-Z_')"
  line="$(resolve "$emu")" || { log "$emu: could not find a release (host down or moved? set an override in $ADDON_CONF)"; return 1; }
  ver="${line%% *}"; url="${line#* }"; cur="$(version_get "$key")"

  if [ $CHECK = 1 ]; then printf '%-13s installed=%-26s latest=%s\n' "$emu" "${cur:-none}" "$ver"; return 0; fi
  if [ "$cur" = "$ver" ] && emu_installed "$emu"; then log "$emu: up to date ($ver)"; return 0; fi

  log "$emu: downloading $ver"; log "  $url"
  mkdir -p "$STAGE" "$APPIMAGES"; f="$STAGE/$emu.download"; rm -f "$f"
  $CURL -o "$f" "$url" || { log "$emu: download failed, keeping current version"; rm -f "$f"; return 1; }
  valid_download "$f" || { log "$emu: download is not a valid emulator build, keeping current version"; rm -f "$f"; return 1; }

  if [ "$emu" = ryujinx-emu ]; then
    install_ryujinx "$f" || { log "$emu: install failed"; rm -f "$f"; return 1; }
    rm -f "$f"
  else
    chmod +x "$f"; mv -f "$f" "$APPIMAGES/$emu.AppImage"
  fi
  version_set "$key" "$ver"
  log "$emu: installed $ver"
}

fail=0
for e in ${*:-$EMUS}; do update_one "$e" || fail=1; done
rm -rf "$STAGE"
[ $CHECK = 1 ] || { "$ADDON_BIN/desktop.sh" write >/dev/null 2>&1; curl -fs http://127.0.0.1:1234/reloadgames >/dev/null 2>&1; }
exit $fail
