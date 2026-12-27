#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Switch for Batocera: checks this computer and the install. Switch Manager > Tools > Check this computer runs it; it
# also runs at the end of an install. Nothing is changed.  Exit code 0: no problems, 1: problems found.
set -u
USERDATA="${USERDATA:-/userdata}"
DEST="${SWITCH_ADDON_DIR:-$USERDATA/system/add-ons/Switch}"
export SWITCH_ADDON_DIR="$DEST"
PROBLEMS=0

hdr()  { printf '\n--- %s ---\n' "$1"; }
ok()   { printf '  OK    %s\n' "$*"; }
note() { printf '  NOTE  %s\n' "$*"; }
bad()  { printf '  FIX   %s\n' "$*"; PROBLEMS=$((PROBLEMS + 1)); }

hdr "Batocera"
ok "version $(head -n 1 /usr/share/batocera/batocera.version 2>/dev/null || echo unknown), $(uname -m)"
[[ "$(uname -m)" == x86_64 ]] || bad "the emulators publish Linux builds for x86_64 only"
GLIBC="$(getconf GNU_LIBC_VERSION 2>/dev/null)"; ok "glibc: ${GLIBC:-unknown}"
if command -v batocera-launch >/dev/null 2>&1; then ok "Batocera's launcher: batocera-launch"
elif command -v emulatorlauncher >/dev/null 2>&1; then ok "Batocera's launcher: emulatorlauncher"
else note "Batocera's launcher not found: games start directly (the exit hotkey still works)"; fi

hdr "CPU and memory"
MODEL="$(grep -m1 'model name' /proc/cpuinfo 2>/dev/null | cut -d: -f2- | sed 's/^ *//')"
ok "${MODEL:-unknown CPU}, $(nproc 2>/dev/null || echo ?) threads"
FLAGS="$(grep -m1 '^flags' /proc/cpuinfo 2>/dev/null)"
if [[ "$FLAGS" == *avx2* && "$FLAGS" == *bmi2* && "$FLAGS" == *fma* ]]; then ok "x86-64-v3 (AVX2): the faster builds are used"
else note "CPU older than x86-64-v3: Eden's legacy build is used; Sudachi can't run"; fi
MEM="$(awk '/MemTotal/{printf "%.0f", $2/1048576}' /proc/meminfo 2>/dev/null)"
if (( ${MEM:-0} >= 8 )); then ok "${MEM} GB of RAM"; else note "${MEM:-?} GB of RAM; 8 GB or more is recommended"; fi

hdr "Graphics"
if command -v vulkaninfo >/dev/null 2>&1; then
    GPU="$(vulkaninfo --summary 2>/dev/null | awk -F'= ' '/deviceName/{print $2; exit}')"
    if [[ -n "$GPU" ]]; then ok "Vulkan: $GPU"; else bad "no Vulkan graphics card found; the emulators need Vulkan (or OpenGL 4.6)"; fi
else
    note "vulkaninfo is missing; can't check Vulkan"
fi

hdr "Emulators"
if [[ -d "$DEST" ]]; then
    INSTALLED="$(python3 "$DEST/switch.py" installed 2>/dev/null)"
    if [[ -n "$INSTALLED" ]]; then
        while IFS= read -r build; do ok "$build: $(python3 "$DEST/switch.py" executable "$build")"; done <<<"$INSTALLED"
    else
        bad "no emulator installed: Switch Manager > Update everything, or reinstall Switch in BUA or SBUA"
    fi
    ok "default: $(python3 "$DEST/switch.py" default 2>/dev/null)"
else
    bad "the add-on is not installed in $DEST"
fi

hdr "EmulationStation"
ES="$USERDATA/system/configs/emulationstation"
if grep -qs 'add-ons/Switch/switch-launch.py' "$ES/es_systems_switch.cfg"; then ok "Switch system: $ES/es_systems_switch.cfg"
else bad "the Switch system file is missing or belongs to another add-on: install again"; fi
[[ -f "$ES/es_features_switch.cfg" ]] && ok "Switch options: es_features_switch.cfg" || bad "es_features_switch.cfg is missing"

hdr "Games and saves"
ROMS="$USERDATA/roms/switch"
COUNT="$(find "$ROMS" -maxdepth 1 -type f \( -iname '*.nsp' -o -iname '*.xci' -o -iname '*.nsz' -o -iname '*.xcz' -o -iname '*.nro' \) 2>/dev/null | wc -l)"
ok "$COUNT games in $ROMS"
for d in "$USERDATA/saves/switch/yuzu" "$USERDATA/saves/switch/ryujinx"; do
    [[ -d "$d" ]] && ok "saves: $d"
done
LINK_TEST="$USERDATA/.switch-link-test"
if ln -s / "$LINK_TEST" 2>/dev/null; then rm -f "$LINK_TEST"; ok "userdata can hold links (saves are linked to $USERDATA/saves/switch)"
else note "userdata can't hold links (exFAT/NTFS): saves stay in each emulator's own folder"; fi

hdr "F1 menu"
N=0; for f in "$USERDATA/system/.local/share/applications"/switch-*.desktop; do [[ -f "$f" ]] && N=$((N + 1)); done
(( N > 0 )) && ok "$N shortcuts" || bad "no F1 shortcuts: install again"
if [[ -f "$USERDATA/system/services/switch" ]]; then
    ok "boot service: $(USERDATA="$USERDATA" bash "$USERDATA/system/services/switch" status)"
    if command -v batocera-services >/dev/null 2>&1 && ! batocera-services list 2>/dev/null | grep -q 'switch.*\*'; then
        note "turn on the 'switch' service (Main menu > System settings > Services) so the shortcuts come back after a reboot"
    fi
else
    bad "the boot service is missing: install again"
fi
command -v yad >/dev/null 2>&1 && ok "yad (Switch Manager's windows)" || bad "yad is missing: Switch Manager can't open"
python3 -c 'import PIL' 2>/dev/null && ok "Pillow (pictures in Switch Manager)" || note "Pillow is missing: Switch Manager shows fewer pictures"

echo
if (( PROBLEMS )); then echo "$PROBLEMS thing(s) to fix (FIX above)."; exit 1; fi
echo "No problems found."
exit 0
