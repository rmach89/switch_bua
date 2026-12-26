#!/usr/bin/env python3
# Switch for Batocera: local wireless play over the internet.
# Ryujinx: its LDN mode, applied by ryujinx-settings.py before each game from the choices kept in switch.conf.
# Eden and the other yuzu-family emulators: rooms. The public lobby is listed here; the room picked is filled
# into the emulator's Direct Connect window, which opens with the games folder in its list.
# SPDX-License-Identifier: GPL-2.0-or-later
"""switch_multiplayer.py ldn                     Ryujinx LDN: mode, server, passphrase
switch_multiplayer.py ldn on|off|own [server]  set Ryujinx LDN (own: leave it to Ryujinx's window)
switch_multiplayer.py rooms                   the public lobby's rooms
switch_multiplayer.py join <build> <address> <port> [nickname]   fill a room into an emulator's Direct Connect"""

from __future__ import annotations

import importlib.util
import json
import re
import secrets
import sys
import urllib.request
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import switch  # noqa: E402

LOBBY = "https://api.ynet-fun.xyz/lobby"
AGENT = "Switch-for-Batocera (+https://github.com/rmach89/switch_bua)"
ROOM_PORT = 24872
# Ryujinx's Config.json: multiplayer_mode 1 is its own LDN (0 off)
LDN_ON, LDN_OFF = 1, 0
PASSPHRASE = re.compile(r"^Ryujinx-[0-9a-f]{8}$")


# --------------------------------------------------------------------------- Ryujinx

def ldn_settings():
    """{'mode': '' (Ryujinx's own) | 'on' | 'off', 'server': str, 'passphrase': str}"""
    conf = switch.read_conf()
    return {"mode": conf.get("ryujinx_ldn", ""), "server": conf.get("ryujinx_ldn_server", ""),
            "passphrase": conf.get("ryujinx_ldn_passphrase", "")}


def set_ldn(mode=None, server=None, passphrase=None):
    if mode is not None:
        switch.set_conf("ryujinx_ldn", mode)
    if server is not None:
        switch.set_conf("ryujinx_ldn_server", server.strip())
    if passphrase is not None:
        passphrase = passphrase.strip()
        if passphrase and not PASSPHRASE.match(passphrase):
            raise switch.AddonError("A passphrase looks like Ryujinx-1a2b3c4d (Ryujinx- and 8 letters a-f or "
                                    "digits).")
        switch.set_conf("ryujinx_ldn_passphrase", passphrase)


def new_passphrase():
    return "Ryujinx-" + secrets.token_hex(4)


def ldn_config_values(settings=None):
    """The Config.json keys a game start writes for Ryujinx's LDN; {} leaves Ryujinx's own choice."""
    settings = settings or ldn_settings()
    if settings["mode"] == "off":
        return {"multiplayer_mode": LDN_OFF}
    if settings["mode"] != "on":
        return {}
    # LDN needs guest internet access off
    return {"multiplayer_mode": LDN_ON, "enable_internet_access": False, "ldn_server": settings["server"],
            "multiplayer_ldn_passphrase": settings["passphrase"]}


# ------------------------------------------------------------------------------ rooms

def rooms(timeout=20):
    """The public lobby: [{name, game, players, max, password, address, port, description}]"""
    request = urllib.request.Request(LOBBY, headers={"User-Agent": AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        data = json.load(response)
    found = []
    for room in data.get("rooms", []) if isinstance(data, dict) else []:
        if not isinstance(room, dict) or not room.get("address"):
            continue
        players = room.get("players") or []
        found.append({
            "name": str(room.get("name") or "Room"),
            "game": str(room.get("preferredGameName") or room.get("preferred_game_name") or ""),
            "players": len(players) if isinstance(players, list) else int(players or 0),
            "max": int(room.get("maxPlayers") or room.get("max_players") or 0),
            "password": bool(room.get("hasPassword") or room.get("has_password")),
            "address": str(room["address"]),
            "port": int(room.get("port") or ROOM_PORT),
            "description": str(room.get("description") or "")})
    found.sort(key=lambda r: (-r["players"], r["game"].lower(), r["name"].lower()))
    return found


def qt_ini(build):
    spec = importlib.util.spec_from_file_location("yuzu_settings", Path(__file__).resolve().parent / "yuzu-settings.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.QtIni(str(switch.qt_config(build))), module


def nickname(build):
    ini, _ = qt_ini(build)
    found = ini.get("Multiplayer", "nickname")
    return found[0] if found else switch.read_conf().get("room_nickname", "")


def prepare_join(build, address, port, name=""):
    """Fills Direct Connect's address, port and nickname, and puts the games folder in the emulator's game list
    so a game can be started from its window while in the room."""
    ini, module = qt_ini(build)
    ini.set("Multiplayer", "ip", address, "false")
    ini.set("Multiplayer", "port", str(port), "false" if int(port) != ROOM_PORT else "true")
    if name:
        ini.set("Multiplayer", "nickname", name, "false")
        switch.set_conf("room_nickname", name)
    add_games_folder(ini)
    ini.save()


def add_games_folder(ini):
    """[UI] Paths\\gamedirs: the games folder, after the emulator's own entries, unless it is there."""
    start, end = ini._section("UI")
    if start is None:
        ini.lines += ["", "[UI]"]
        start, end = len(ini.lines) - 1, len(ini.lines)
    pattern = re.compile(r"^Paths\\gamedirs\\(\d+)\\path=(.*)$")
    entries = {}
    for line in ini.lines[start + 1:end]:
        found = pattern.match(line)
        if found:
            entries[int(found.group(1))] = found.group(2).strip().strip('"').rstrip("/")
    folder = str(switch.ROMS)
    if folder in entries.values():
        return False
    number = max(entries, default=0) + 1
    keep = [line for line in ini.lines[start + 1:end] if not line.startswith("Paths\\gamedirs\\size=")]
    if not entries:
        added = [f"Paths\\gamedirs\\{n}\\{key}={value}" for n, path in ((1, "SDMC"), (2, "UserNAND"), (3, "SysNAND"))
                 for key, value in (("path", path), ("deep_scan", "false"), ("expanded", "true"))]
        number = 4
    else:
        added = []
    added += [f"Paths\\gamedirs\\{number}\\path={folder}", f"Paths\\gamedirs\\{number}\\deep_scan=true",
              f"Paths\\gamedirs\\{number}\\expanded=true", f"Paths\\gamedirs\\size={number}"]
    ini.lines[start + 1:end] = keep + added
    return True


def room_builds():
    """Installed builds that have rooms (the yuzu family), the default one first."""
    installed = [b for b in switch.installed_builds() if switch.FAMILY.get(b) == "yuzu"]
    default = switch.default_build()
    return sorted(installed, key=lambda b: (b != default, list(switch.BUILDS).index(b)))


def open_target(build):
    """The switch-open.sh target that opens this build's window."""
    for target, builds in switch.EMULATORS.items():
        if build in builds:
            return target
    return "eden"


# --------------------------------------------------------------------------- command line

def main(arguments):
    command, rest = (arguments[0], arguments[1:]) if arguments else ("", [])
    if command == "ldn":
        if rest:
            mode = {"on": "on", "off": "off", "own": ""}.get(rest[0])
            if mode is None:
                print(__doc__, file=sys.stderr)
                return 2
            set_ldn(mode, rest[1] if len(rest) > 1 else None)
        print(json.dumps(ldn_settings()))
        return 0
    if command == "rooms":
        for room in rooms():
            print(f"{room['players']}/{room['max']}\t{'locked' if room['password'] else 'open'}\t"
                  f"{room['address']}:{room['port']}\t{room['game']}\t{room['name']}")
        return 0
    if command == "join" and len(rest) >= 3:
        prepare_join(switch.normalize(rest[0]), rest[1], rest[2],
                     rest[3] if len(rest) > 3 else "")
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
