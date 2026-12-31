#!/usr/bin/env python3
# Switch for Batocera: the controllers set up in Batocera, written into the emulator's own settings.
# SPDX-License-Identifier: GPL-2.0-or-later
# The yuzu-family part is ported from Switch 2 for Batocera (github.com/rmach89/Switch-2-for-Batocera).
"""Usage: switch-pads.py yuzu <game>      (SWITCH_QT_CONFIG: the qt-config.ini)
       switch-pads.py ryujinx <game>   (SWITCH_RYUJINX_CONFIG: the Config.json)
SWITCH_PLAYERS: the controllers EmulationStation gave, as JSON.

yuzu family (Eden, Citron Neo, Sudachi, Suyu, Yuzu): each player's controller is looked up in EmulationStation's
controller settings (es_input.cfg) and written as [Controls] keys by EmulationStation's button numbers, as
Batocera does for its emulators. EmulationStation names the face buttons by their place on a Nintendo pad (A
right, B bottom), so they go to the same Switch buttons. Batocera's hotkey becomes Home when it is a button of
its own.

Ryujinx: each player gets an SDL controller entry in input_config. Those emulators
read buttons by their place (SDL's GameController names), so only the controller's id is needed.

Exit codes: 0 controllers written, 3 nothing to set up (the emulator's own setup stays), 1 error."""

from __future__ import annotations

import importlib.util
import json
import os
import re
import sys
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.realpath(__file__))
USERDATA = os.environ.get("USERDATA", "/userdata")
BATOCERA_CONF = os.environ.get("BATOCERA_CONF", f"{USERDATA}/system/batocera.conf")
INPUT_FILES = [os.environ.get("SWITCH_ES_INPUT", ""), "/tmp/es_input_players.cfg",
               f"{USERDATA}/system/configs/emulationstation/es_input.cfg", "/usr/share/emulationstation/es_input.cfg"]
MAX_PLAYERS = 8
# EmulationStation's name -> the yuzu family's button
BUTTONS = {"a": "button_a", "b": "button_b", "x": "button_x", "y": "button_y",
           "pageup": "button_l", "pagedown": "button_r", "l2": "button_zl", "r2": "button_zr",
           "l3": "button_lstick", "r3": "button_rstick", "start": "button_plus", "select": "button_minus",
           "up": "button_dup", "down": "button_ddown", "left": "button_dleft", "right": "button_dright",
           "hotkey": "button_home"}
STICKS = {"lstick": ("joystick1left", "joystick1up"), "rstick": ("joystick2left", "joystick2up")}
HAT = {1: "up", 2: "right", 4: "down", 8: "left"}
TYPES = {"0": "Pro Controller", "1": "Dual Joy-Cons"}


def input_configs():
    found = []
    for path in INPUT_FILES:
        if path and os.path.isfile(path):
            try:
                found += ET.parse(path).getroot().findall("inputConfig")
            except ET.ParseError:
                pass
    return found


def find_config(configs, name, guid):
    for test in (lambda c: c.get("deviceGUID") == guid and c.get("deviceName") == name,
                 lambda c: c.get("deviceGUID") == guid, lambda c: c.get("deviceName") == name):
        for config in configs:
            if config.get("type") == "joystick" and test(config):
                return config
    return None


def option(game, key, default):
    """An ES option from batocera.conf: the game's, else the system's."""
    name = os.path.basename(game.rstrip("/"))
    found = {}
    try:
        with open(BATOCERA_CONF, encoding="utf-8", errors="replace") as file:
            for line in file:
                match = re.match(r'^switch(?:\["(.*)"\])?\.' + re.escape(key) + r'=(.*)$', line.strip())
                if match and (match.group(1) is None or match.group(1) == name):
                    found["game" if match.group(1) is not None else "system"] = match.group(2).strip()
    except OSError:
        pass
    value = found.get("game") or found.get("system") or default
    return default if value in ("auto", "default", "") else value


def players():
    try:
        return json.loads(os.environ.get("SWITCH_PLAYERS") or "[]")[:MAX_PLAYERS]
    except ValueError:
        return []


# ------------------------------------------------------------------------ yuzu family

def yuzu_lines(config, guid, port):
    base = f"engine:sdl,port:{port},guid:{guid}"
    inputs = {item.get("name"): item for item in config.findall("input")}
    keys = {}
    select = inputs.get("select")
    for name, target in BUTTONS.items():
        item = inputs.get(name)
        if item is None:
            continue
        kind, number = item.get("type"), item.get("id")
        value = int(item.get("value") or 0)
        if name == "hotkey" and (kind != "button" or (select is not None and select.get("type") == "button"
                                                     and select.get("id") == number)):
            continue  # the hotkey is Select (Minus) on most pads: no Home button then
        if kind == "button":
            keys[target] = f"{base},button:{number}"
        elif kind == "hat" and value in HAT:
            keys[target] = f"{base},hat:{number},direction:{HAT[value]}"
        elif kind == "axis":
            sign = "+" if value > 0 else "-"
            keys[target] = f"{base},axis:{number},threshold:{'0.500000' if value > 0 else '-0.500000'},invert:{sign}"
    for target, (across, up) in STICKS.items():
        x, y = inputs.get(across), inputs.get(up)
        if x is not None and y is not None and x.get("type") == y.get("type") == "axis":
            invert_x = "+" if int(x.get("value") or -1) < 0 else "-"
            invert_y = "+" if int(y.get("value") or -1) < 0 else "-"
            keys[target] = (f"{base},axis_x:{x.get('id')},axis_y:{y.get('id')},deadzone:0.150000,range:1.000000,"
                            f"invert_x:{invert_x},invert_y:{invert_y}")
    return keys


def yuzu(game):
    spec = importlib.util.spec_from_file_location("yuzu_settings", os.path.join(HERE, "yuzu-settings.py"))
    settings = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(settings)
    configs = input_configs()
    kind = option(game, "switch_controller_type", "0")
    kind = kind if kind in TYPES else "0"
    written, seen = [], {}
    for player in players():
        guid, name = player.get("guid", ""), player.get("name", "")
        config = find_config(configs, name, guid)
        if not guid or config is None:
            print(f"[pads] {name or 'a controller'}: not set up in Batocera, skipped")
            continue
        port = seen.get(guid, 0)  # the emulator numbers controllers of the same kind from 0
        seen[guid] = port + 1
        written.append((name, yuzu_lines(config, guid, port)))
    if not written:
        print("[pads] no controller from EmulationStation; the emulator's own setup stays")
        return 3
    ini = settings.QtIni(settings.QT_CONFIG)
    for number in range(MAX_PLAYERS):
        prefix = f"player_{number}_"
        if number < len(written):
            name, keys = written[number]
            ini.set("Controls", prefix + "connected", "true", "false")
            ini.set("Controls", prefix + "type", kind, "false")
            for key, value in keys.items():
                ini.set("Controls", prefix + key, f'"{value}"', "false")
            print(f"[pads] player {number + 1}: {name} as a {TYPES[kind]} ({len(keys)} controls)")
        elif number:
            ini.set("Controls", prefix + "connected", "false", "false")
    ini.save()
    return 0


# --------------------------------------------------------------------- Ryujinx family

def ryujinx_id(sdl_guid, port):
    """SDL GUID (hex, as EmulationStation gives it) -> the Ryujinx family's controller id: "<n>-<GUID as .NET
    writes it, with the CRC part zeroed>"."""
    raw = bytes.fromhex(sdl_guid)
    text = (raw[3::-1].hex() + "-" + raw[5:3:-1].hex() + "-" + raw[7:5:-1].hex() + "-"
            + raw[8:10].hex() + "-" + raw[10:16].hex())
    return f"{port}-0000{text[4:]}"


def ryujinx_pad(player, port, number, kind, sdl):
    return {
        "left_joycon_stick": {"joystick": "Left", "invert_stick_x": False, "invert_stick_y": False,
                              "rotate90_cw": False, "stick_button": "LeftStick"},
        "right_joycon_stick": {"joystick": "Right", "invert_stick_x": False, "invert_stick_y": False,
                               "rotate90_cw": False, "stick_button": "RightStick"},
        "deadzone_left": 0.1, "deadzone_right": 0.1, "range_left": 1.0, "range_right": 1.0,
        "trigger_threshold": 0.5,
        "motion": {"motion_backend": "GamepadDriver", "sensitivity": 100, "gyro_deadzone": 1, "enable_motion": True},
        "rumble": {"strong_rumble": 1.0, "weak_rumble": 1.0, "enable_rumble": True},
        # SDL names buttons by place (A at the bottom), so the Switch's A (right) is SDL's B, and so on
        "left_joycon": {"button_minus": "Back", "button_l": "LeftShoulder", "button_zl": "LeftTrigger",
                        "button_sl": "Unbound", "button_sr": "Unbound", "dpad_up": "DpadUp",
                        "dpad_down": "DpadDown", "dpad_left": "DpadLeft", "dpad_right": "DpadRight"},
        "right_joycon": {"button_plus": "Start", "button_r": "RightShoulder", "button_zr": "RightTrigger",
                         "button_sl": "Unbound", "button_sr": "Unbound", "button_x": "Y",
                         "button_b": "A", "button_y": "X", "button_a": "B"},
        "version": 1, "backend": f"Gamepad{sdl}", "id": ryujinx_id(player["guid"], port),
        "name": player.get("name", "Gamepad"),
        "controller_type": "JoyconPair" if kind == "1" else "ProController",
        "player_index": f"Player{number + 1}",
    }


def ryujinx(game):
    path = os.environ.get("SWITCH_RYUJINX_CONFIG", f"{USERDATA}/system/.config/Ryujinx/Config.json")
    try:
        with open(path, encoding="utf-8-sig") as f:
            config = json.load(f)
    except (OSError, ValueError):
        print("[pads] Config.json not made yet; controllers are set up from the next start")
        return 3
    kind = option(game, "switch_controller_type", "0")
    sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
    import switch
    sdl = switch.ryujinx_sdl(os.environ.get("SWITCH_BUILD", "ryujinx"), config)
    old = [entry for entry in config.get("input_config", []) if str(entry.get("backend")).startswith("GamepadSDL")]
    pads, seen = [], {}
    for number, player in enumerate(players()):
        guid = (player.get("guid") or "").lower()
        if len(guid) != 32 or not re.fullmatch(r"[0-9a-f]{32}", guid):
            continue
        port = seen.get(guid, 0)
        seen[guid] = port + 1
        pad = ryujinx_pad({**player, "guid": guid}, port, len(pads), kind, sdl)
        if old:
            # keep what newer builds add to an entry (LED colours and the like), and the player's own mapping
            merged = dict(old[min(len(pads), len(old) - 1)])
            merged.update({key: pad[key] for key in ("id", "name", "player_index", "controller_type", "backend")})
            pad = merged
        pads.append(pad)
        print(f"[pads] player {len(pads)}: {pad['name']} ({pad['controller_type']})")
    if not pads:
        print("[pads] no controller from EmulationStation; the emulator's own setup stays")
        return 3
    config["input_config"] = pads
    if "player_input_assignments" in config:  # newer builds: who plays with what, from input_config alone
        config["player_input_assignments"] = []
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(config, f, indent=2)
    os.replace(tmp, path)
    return 0


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in ("yuzu", "ryujinx"):
        print(__doc__, file=sys.stderr)
        return 2
    game = sys.argv[2] if len(sys.argv) > 2 else ""
    return yuzu(game) if sys.argv[1] == "yuzu" else ryujinx(game)


if __name__ == "__main__":
    sys.exit(main())
