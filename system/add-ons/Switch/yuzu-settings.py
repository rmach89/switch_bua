#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
# Ported from Switch 2 for Batocera (github.com/rmach89/Switch-2-for-Batocera).
"""Apply the Switch settings chosen in EmulationStation (per game or for the whole system) to a yuzu-family
emulator's qt-config.ini (Eden, Citron Neo, Sudachi, Suyu, Yuzu) before a game starts.

A setting left on its default in ES gets back the emulator's own value, the one set in its window, so ES choices
for one game don't leak into the next. If that value is changed in the emulator's window in the meantime, the new
value is kept.

Usage: yuzu-settings.py <game>   (SWITCH_BUILD: the build; SWITCH_QT_CONFIG: its config file; SWITCH_SETTINGS_STATE:
its state file)
"""
import json
import os
import re
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import switch_values  # noqa: E402

USERDATA = os.environ.get("USERDATA", "/userdata")
BATOCERA_CONF = os.environ.get("BATOCERA_CONF", f"{USERDATA}/system/batocera.conf")
QT_CONFIG = os.environ.get("SWITCH_QT_CONFIG", "/userdata/system/.config/eden/qt-config.ini")
STATE_FILE = os.path.join(os.environ.get("SWITCH_ADDON_DIR", f"{USERDATA}/system/add-ons/Switch"),
                          os.environ.get("SWITCH_SETTINGS_STATE", "settings-state-eden.json"))
SYSTEM = "switch"
BUILD = os.environ.get("SWITCH_BUILD", "")

# ES option -> qt-config.ini (section, key). Choices the emulators number differently go by name in ES and through
# switch_values.py; the others are the emulators' own values, written unchanged.
OPTIONS = {
    "yuzu_console_mode": ("System", "use_docked_mode"),
    "yuzu_memory_layout": ("Core", "memory_layout_mode"),
    "yuzu_language": ("System", "language_index"),
    "yuzu_region": ("System", "region_index"),
    "yuzu_backend": ("Renderer", "backend"),
    "yuzu_resolution": ("Renderer", "resolution_setup"),
    "yuzu_vsync": ("Renderer", "use_vsync"),
    "yuzu_scaling_filter": ("Renderer", "scaling_filter"),
    "yuzu_fsr_sharpness": ("Renderer", "fsr_sharpening_slider"),
    "yuzu_anti_aliasing": ("Renderer", "anti_aliasing"),
    "yuzu_aspect_ratio": ("Renderer", "aspect_ratio"),
    "yuzu_gpu_accuracy": ("Renderer", "gpu_accuracy"),
    "yuzu_dma_accuracy": ("Renderer", "dma_accuracy"),
    "yuzu_async_shaders": ("Renderer", "use_asynchronous_shaders"),
    "yuzu_disk_shader_cache": ("Renderer", "use_disk_shader_cache"),
    "yuzu_anisotropy": ("Renderer", "max_anisotropy"),
    "yuzu_astc_decode": ("Renderer", "accelerate_astc"),
    "yuzu_astc_recompression": ("Renderer", "astc_recompression"),
    "yuzu_vram_usage": ("Renderer", "vram_usage_mode"),
    "yuzu_nvdec": ("Renderer", "nvdec_emulation"),
    "yuzu_frame_pacing": ("Renderer", "frame_pacing_mode"),
    "yuzu_dyna_state": ("Renderer", "dyna_state"),
    "yuzu_cpu_accuracy": ("Cpu", "cpu_accuracy"),
    "yuzu_multicore": ("Core", "use_multi_core"),
    "yuzu_use_speed_limit": ("Core", "use_speed_limit"),
    "yuzu_speed_limit": ("Core", "speed_limit"),
    "yuzu_usb_mouse": ("Controls", "mouse_enabled"),
}
# Set on every start from EmulationStation: no "are you sure" when the game is closed, no update check.
FIXED = {("UI", "confirmClose"): "false", ("UI", "confirmStop"): "2", ("UI", "check_for_updates"): "false"}
# Updates and DLC from /userdata/updates_dlc/switch-content (updates/ and dlc/): added to the emulator's external content folders (scanned for .nsp,
# .nsz, .xci and .xcz, subfolders too), so they work where they are, without installing them. On unless ES sets it
# off. The games folder, used for this before, is taken out of that list.
EXTERNAL_OPTION = "switch_external_content"
GAMES_FOLDER = os.environ.get("SWITCH_ROMS", f"{USERDATA}/roms/switch")
CONTENT_FOLDER = os.environ.get("SWITCH_CONTENT", f"{USERDATA}/updates_dlc/switch-content")
CONTENT_FOLDERS = [f"{CONTENT_FOLDER}/updates", f"{CONTENT_FOLDER}/dlc"]
# where they were before, taken out of the emulator's list
OLD_FOLDERS = {f"{USERDATA}/switch-content", f"{USERDATA}/switch-content/updates", f"{USERDATA}/switch-content/dlc"}
EXTERNAL_KEY = "Paths\\external_content_dirs"


def es_settings(game):
    """The yuzu_* options and the add-on's own from batocera.conf: the game's own, else the system's."""
    name = os.path.basename(game.rstrip("/"))
    system, per_game = {}, {}
    game_line = re.compile(r'^' + SYSTEM + r'\["(.*)"\]\.((?:yuzu|switch)_\w+)=(.*)$')
    system_line = re.compile(r'^' + SYSTEM + r'\.((?:yuzu|switch)_\w+)=(.*)$')
    try:
        with open(BATOCERA_CONF, encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                m = game_line.match(line)
                if m:
                    if name and m.group(1) == name:
                        per_game[m.group(2)] = m.group(3)
                    continue
                m = system_line.match(line)
                if m:
                    system[m.group(1)] = m.group(2)
    except OSError:
        pass
    merged = {**system, **per_game}
    return {k: v.strip() for k, v in merged.items()
            if (k in OPTIONS or k == EXTERNAL_OPTION) and v.strip() not in ("", "auto", "default")}


class QtIni:
    """Line-based editing of qt-config.ini that keeps everything else as is.
    Each setting is two lines: key\\default=true|false and key=value."""

    def __init__(self, path):
        self.path = path
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                self.lines = f.read().splitlines()
        except OSError:
            self.lines = []

    def _section(self, section):
        start = None
        for i, line in enumerate(self.lines):
            if line.strip() == f"[{section}]":
                start = i
            elif start is not None and line.startswith("["):
                return start, i
        return (start, len(self.lines)) if start is not None else (None, None)

    def _find(self, section, key):
        start, end = self._section(section)
        if start is None:
            return None
        for i in range(start + 1, end):
            if self.lines[i].startswith(key + "="):
                return i
        return None

    def get(self, section, key):
        """[value, default flag] or None when the key is not there."""
        i = self._find(section, key)
        if i is None:
            return None
        value = self.lines[i].split("=", 1)[1]
        j = self._find(section, key + "\\default")
        default = self.lines[j].split("=", 1)[1] if j is not None else None
        return [value, default]

    def set(self, section, key, value, default):
        start, _ = self._section(section)
        if start is None:
            self.lines += ["", f"[{section}]"]
            start = len(self.lines) - 1
        for name, val in ((key + "\\default", default), (key, value)):
            if val is None:
                continue
            i = self._find(section, name)
            if i is None:
                self.lines.insert(start + 1, f"{name}={val}")
            else:
                self.lines[i] = f"{name}={val}"

    def remove(self, section, key):
        for name in (key, key + "\\default"):
            i = self._find(section, name)
            if i is not None:
                del self.lines[i]

    def save(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write("\n".join(self.lines) + "\n")
        os.replace(tmp, self.path)


def external_folders(ini):
    start, end = ini._section("UI")
    if start is None:
        return []
    found = {}
    pattern = re.compile(r"^" + re.escape(EXTERNAL_KEY) + r"\\(\d+)\\path=(.*)$")
    for line in ini.lines[start + 1:end]:
        m = pattern.match(line)
        if m:
            found[int(m.group(1))] = m.group(2).strip().strip('"')
    return [found[i] for i in sorted(found) if found[i]]


def set_external_folders(ini, folders):
    start, end = ini._section("UI")
    if start is None:
        ini.lines += ["", "[UI]"]
        start, end = len(ini.lines) - 1, len(ini.lines)
    keep = [line for line in ini.lines[start + 1:end] if not line.startswith(EXTERNAL_KEY + "\\")]
    lines = [f"{EXTERNAL_KEY}\\{i}\\path={folder}" for i, folder in enumerate(folders, 1)]
    lines.append(f"{EXTERNAL_KEY}\\size={len(folders)}")
    ini.lines[start + 1:end] = lines + keep


def apply_external_content(ini, on):
    """Adds or removes the switch-content folder (and takes out the games folder, used before); other folders set in
    the emulator's window stay. True if changed."""
    folders = external_folders(ini)
    ours = {GAMES_FOLDER, CONTENT_FOLDER, *CONTENT_FOLDERS, *OLD_FOLDERS}
    wanted = [f for f in folders if f.rstrip("/") not in ours] + (CONTENT_FOLDERS if on else [])
    if wanted == folders:
        return False
    if on:
        for folder in CONTENT_FOLDERS:
            os.makedirs(folder, exist_ok=True)
    set_external_folders(ini, wanted)
    print(f"[settings] updates and DLC from {CONTENT_FOLDER}: {'on' if on else 'off'}")
    return True


def main():
    game = sys.argv[1] if len(sys.argv) > 1 else ""
    chosen = es_settings(game) if game else {}
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            state = json.load(f)
    except (OSError, ValueError):
        state = {}

    ini = QtIni(QT_CONFIG)
    changed = False
    for option, place in OPTIONS.items():
        section, key = switch_values.KEYS.get(BUILD, {}).get(option, place)
        cur = ini.get(section, key)
        cur_value = cur[0] if cur else None
        saved = state.get(option)
        value = chosen.get(option)
        if value is not None:
            value = switch_values.number(BUILD, option, value)
            if value is None:
                print(f"[settings] {option}={chosen[option]}: {BUILD} doesn't have it; its own setting is used")
        if value is not None:
            # remember the emulator's own value, unless this is still the value written for an earlier game
            base = cur if saved is None or cur_value != saved["written"] else saved["base"]
            if cur_value != value or (cur and cur[1] != "false"):
                ini.set(section, key, value, "false")
                changed = True
            state[option] = {"base": base, "written": value}
            print(f"[settings] {section}/{key}={value} (from EmulationStation)")
        elif saved is not None:
            # back to the emulator's own value, unless it was changed in its window since
            if cur_value == saved["written"]:
                if saved["base"] is None:
                    ini.remove(section, key)
                else:
                    ini.set(section, key, saved["base"][0], saved["base"][1])
                changed = True
            del state[option]

    if game:
        for (section, key), value in FIXED.items():
            cur = ini.get(section, key)
            if not cur or cur[0] != value:
                ini.set(section, key, value, "false")
                changed = True
        if apply_external_content(ini, chosen.get(EXTERNAL_OPTION, "on") != "off"):
            changed = True
    if changed:
        ini.save()
    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f)
    os.replace(tmp, STATE_FILE)


if __name__ == "__main__":
    main()
