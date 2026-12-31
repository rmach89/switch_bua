#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Apply the Switch settings chosen in EmulationStation to Ryujinx's Config.json before a game starts.

Only keys the emulator's own Config.json already has are written, so a newer or older build never gets a key it
does not know. A setting left on its default in ES gets back the emulator's own value, unless it was changed in
the emulator's window since. Config.json is made by the emulator on its first start; until then nothing is
written.

Usage: ryujinx-settings.py <game>   (SWITCH_RYUJINX_CONFIG: the Config.json; SWITCH_SETTINGS_STATE: state file)
"""
import json
import os
import re
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))

USERDATA = os.environ.get("USERDATA", "/userdata")
BATOCERA_CONF = os.environ.get("BATOCERA_CONF", f"{USERDATA}/system/batocera.conf")
CONFIG = os.environ.get("SWITCH_RYUJINX_CONFIG", "/userdata/system/.config/Ryujinx/Config.json")
STATE_FILE = os.path.join(os.environ.get("SWITCH_ADDON_DIR", f"{USERDATA}/system/add-ons/Switch"),
                          os.environ.get("SWITCH_SETTINGS_STATE", "settings-state-ryujinx.json"))
GAMES_FOLDER = os.environ.get("SWITCH_ROMS", f"{USERDATA}/roms/switch")
# updates and DLC: read from here where they are (autoload_dirs), without installing them
CONTENT_FOLDER = os.environ.get("SWITCH_CONTENT", f"{USERDATA}/updates_dlc/switch-content")
CONTENT_FOLDERS = [f"{CONTENT_FOLDER}/updates", f"{CONTENT_FOLDER}/dlc"]
# where they were before, taken out of the emulator's list
OLD_FOLDERS = {f"{USERDATA}/switch-content", f"{USERDATA}/switch-content/updates", f"{USERDATA}/switch-content/dlc"}
SYSTEM = "switch"


def boolean(value):
    return value == "true"


def number(value):
    return float(value) if "." in value else int(value)


# ES option -> [(Config.json key, convert)]. Several keys: the first one this Config.json has is used.
OPTIONS = {
    "ryujinx_console_mode": [("docked_mode", boolean)],
    "ryujinx_backend": [("graphics_backend", str)],
    "ryujinx_resolution": [("res_scale", number)],
    "ryujinx_aspect_ratio": [("aspect_ratio", str)],
    "ryujinx_anti_aliasing": [("anti_aliasing", str)],
    "ryujinx_scaling_filter": [("scaling_filter", str)],
    "ryujinx_scaling_level": [("scaling_filter_level", number)],
    "ryujinx_anisotropy": [("max_anisotropy", number)],
    "ryujinx_shader_cache": [("enable_shader_cache", boolean)],
    "ryujinx_texture_recompression": [("enable_texture_recompression", boolean)],
    "ryujinx_macro_hle": [("enable_macro_hle", boolean)],
    "ryujinx_ptc": [("enable_ptc", boolean)],
    "ryujinx_memory_manager": [("memory_manager_mode", str)],
    "ryujinx_dram": [("dram_size", str)],
    "ryujinx_language": [("system_language", str)],
    "ryujinx_region": [("system_region", str)],
    "ryujinx_audio": [("audio_backend", str)],
}
# VSync: newer builds have vsync_mode, older ones enable_vsync
# Ryujinx writes these two as numbers; a name there makes it drop the whole file
NUMBERS = {"vsync_mode": {"Switch": 0, "Unbounded": 1},
           "dram_size": {"MemoryConfiguration4GiB": 0, "MemoryConfiguration6GiB": 1, "MemoryConfiguration8GiB": 2}}
VSYNC = {"on": [("vsync_mode", "Switch"), ("enable_vsync", True)],
         "off": [("vsync_mode", "Unbounded"), ("enable_vsync", False)]}
# Set on every start from EmulationStation
FIXED = {"show_confirm_exit": False, "check_updates_on_start": False, "start_fullscreen": True,
         "hide_cursor": 2}
# Ryujinx (Emuendo) plays online on the Emuendo server: guest internet on, normal (not LAN) multiplayer
if os.environ.get("SWITCH_BUILD") == "ryujinx_emuendo":
    FIXED.update({"enable_internet_access": True, "multiplayer_mode": 0})
else:
    # local wireless play over the internet, as chosen in Switch Manager > Play together
    try:
        import switch_multiplayer
        FIXED.update(switch_multiplayer.ldn_config_values())
    except Exception as error:  # noqa: BLE001  (never stop a game over it)
        print(f"[settings] multiplayer choice not read: {error}")


def es_settings(game):
    name = os.path.basename(game.rstrip("/"))
    system, per_game = {}, {}
    game_line = re.compile(r'^' + SYSTEM + r'\["(.*)"\]\.((?:ryujinx|switch)_\w+)=(.*)$')
    system_line = re.compile(r'^' + SYSTEM + r'\.((?:ryujinx|switch)_\w+)=(.*)$')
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
    return {k: v.strip() for k, v in merged.items() if v.strip() not in ("", "auto", "default")}


def wanted(chosen, config):
    """{Config.json key: value} for what ES asks for, only keys this config has."""
    values = {}
    for option, places in OPTIONS.items():
        if option in chosen:
            for key, convert in places:
                if key in config:
                    try:
                        values[key] = convert(chosen[option])
                    except ValueError:
                        pass
                    break
    for key, value in VSYNC.get(chosen.get("ryujinx_vsync", ""), []):
        if key in config:
            values[key] = value
            break
    for key, numbers in NUMBERS.items():
        if key in values and not isinstance(config[key], str):
            values[key] = numbers[values[key]] if values[key] in numbers else config[key]
    # its SDL sound is SDL2 or SDL3 depending on the build
    if values.get("audio_backend") == "SDL2":
        import switch
        values["audio_backend"] = switch.ryujinx_sdl(os.environ.get("SWITCH_BUILD", "ryujinx"), config)
    return values


def every_key():
    return {key for places in OPTIONS.values() for key, _ in places} | {k for v in VSYNC.values() for k, _ in v}


def external_content(config, on):
    """The games folder in the emulator's game list (game_dirs), and, when on, the switch-content folder as where it
    loads updates and DLC from without installing them (autoload_dirs, in newer builds; the games folder, used for
    this before, is taken out). True if changed."""
    changed = False
    dirs = config.get("game_dirs")
    if isinstance(dirs, list) and GAMES_FOLDER not in [d.rstrip("/") for d in dirs if isinstance(d, str)]:
        dirs.append(GAMES_FOLDER)
        changed = True
    auto = config.get("autoload_dirs")
    if isinstance(auto, list):
        ours = {GAMES_FOLDER, CONTENT_FOLDER, *CONTENT_FOLDERS, *OLD_FOLDERS}
        wanted = [d for d in auto if not (isinstance(d, str) and d.rstrip("/") in ours)] + (CONTENT_FOLDERS if on else [])
        if wanted != auto:
            config["autoload_dirs"] = wanted
            changed = True
            if on:
                for folder in CONTENT_FOLDERS:
                    os.makedirs(folder, exist_ok=True)
            print(f"[settings] updates and DLC from {CONTENT_FOLDER}: {'on' if on else 'off'}")
    return changed


def main():
    game = sys.argv[1] if len(sys.argv) > 1 else ""
    try:
        with open(CONFIG, encoding="utf-8-sig") as f:
            config = json.load(f)
    except (OSError, ValueError):
        print(f"[settings] {CONFIG} not made yet; EmulationStation's settings apply from the next start")
        return 0
    chosen = es_settings(game) if game else {}
    values = wanted(chosen, config)
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            state = json.load(f)
    except (OSError, ValueError):
        state = {}

    changed = False
    for key in sorted(every_key()):
        if key not in config:
            continue
        current, saved = config[key], state.get(key)
        if key in values:
            base = current if saved is None or current != saved["written"] else saved["base"]
            if current != values[key]:
                config[key] = values[key]
                changed = True
            state[key] = {"base": base, "written": values[key]}
            print(f"[settings] {key}={values[key]} (from EmulationStation)")
        elif saved is not None:
            if current == saved["written"]:
                config[key] = saved["base"]
                changed = True
            del state[key]
    if game:
        for key, value in FIXED.items():
            if key in config and config[key] != value:
                config[key] = value
                changed = True
        if external_content(config, chosen.get("switch_external_content", "on") != "off"):
            changed = True
    if changed:
        tmp = CONFIG + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(config, f, indent=2)
        os.replace(tmp, CONFIG)
    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f)
    os.replace(tmp, STATE_FILE)
    return 0


if __name__ == "__main__":
    sys.exit(main())
