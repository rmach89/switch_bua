#!/usr/bin/env python3
# Switch for Batocera: starts a game from EmulationStation.
# SPDX-License-Identifier: GPL-2.0-or-later
# The Batocera launcher hand-off is ported from Switch 2 for Batocera (github.com/rmach89/Switch-2-for-Batocera).
"""switch-launch.py launch <EmulationStation's options>   start a game (EmulationStation's command)
switch-launch.py run                                    (called by Batocera's launcher through launcher/)
switch-launch.py stop                                   end the running game (the exit hotkey)

A game is handed to Batocera's own launcher (batocera-launch, or emulatorlauncher on Batocera 43 and older), so
its exit hotkey, controller, power, TDP, CPU and video mode options apply. If that launcher is missing or does not
get to the game, the game starts directly, with the exit hotkey and those options applied here instead.
Launch.sh then picks the game file, applies the ES settings and controllers, and runs the emulator."""

from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import power  # noqa: E402
import switch  # noqa: E402

USERDATA = Path(os.environ.get("USERDATA", "/userdata"))
HOME = Path(os.path.dirname(os.path.realpath(__file__)))
BATOCERA_CONF = Path(os.environ.get("BATOCERA_CONF", USERDATA / "system/batocera.conf"))
LAUNCH = HOME / "Launch.sh"
CONF = HOME / "switch.conf"
RUN = Path(os.environ.get("SWITCH_RUN", "/var/run/switch-game.json"))
LOG = Path(os.environ.get("SWITCH_LOG_DIR", USERDATA / "system/logs")) / "switch-launch.log"
ERROR_FILE = Path(os.environ.get("SWITCH_ERROR_FILE", "/tmp/launch_error.log"))
SYSTEM = "switch"

# the emulator name Batocera's launcher knows the add-on by (launcher/)
LAUNCHER_NAME = "switchaddon"


def read_conf():
    values = {}
    with contextlib.suppress(OSError):
        for line in CONF.read_text(encoding="utf-8", errors="replace").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip()
    return values


def read_batocera(rom):
    """(system's values, game's values) from batocera.conf, as EmulationStation writes them."""
    game = os.path.basename(rom.rstrip("/")).replace("=", "").replace("#", "")
    prefixes = (f"{SYSTEM}.", f'{SYSTEM}["{game}"].')
    layers = ({}, {})
    with contextlib.suppress(OSError):
        for line in BATOCERA_CONF.read_text(encoding="utf-8", errors="replace").splitlines():
            for layer, prefix in zip(layers, prefixes):
                if line.startswith(prefix) and "=" in line[len(prefix):]:
                    key, value = line[len(prefix):].split("=", 1)
                    value = value.strip()
                    if value and value not in ("auto", "default"):
                        layer[key.strip()] = value
    return layers


def read_shared():
    with contextlib.suppress(OSError):
        lines = BATOCERA_CONF.read_text(encoding="utf-8", errors="replace").splitlines()
        pairs = (line.split("=", 1) for line in lines if line.startswith(("global.", "system.cpu.")) and "=" in line)
        return {key.strip(): value.strip() for key, value in pairs}
    return {}


def build_for(rom):
    """The build for a game: its own choice in ES (Emulator, with its core), then the system's, then the default
    chosen in Switch Manager."""
    system, game = read_batocera(rom)
    for layer in (game, system):
        core = switch.normalize(layer.get("core", ""))
        emulator = layer.get("emulator", "")
        if core and (not emulator or emulator not in switch.EMULATORS or core in switch.EMULATORS[emulator]):
            return core
        if emulator in switch.EMULATORS:
            return switch.EMULATORS[emulator][0]
        old = switch.normalize(emulator)
        if old:
            return old
    return switch.default_build()


def read_options(arguments):
    options, index = {}, 0
    while index < len(arguments):
        if arguments[index].startswith("-") and index + 1 < len(arguments):
            options[arguments[index].lstrip("-")] = arguments[index + 1]
            index += 2
        else:
            index += 1
    return options


def players(options):
    """The controllers EmulationStation gave, player by player: [{name, guid, index, path}]."""
    found = []
    for player in range(1, 9):
        name, guid = options.get(f"p{player}name"), options.get(f"p{player}guid")
        if name and guid:
            found.append({"name": name, "guid": guid, "index": options.get(f"p{player}index", ""),
                          "path": options.get(f"p{player}devicepath", "")})
    return found


def hotkeys(*arguments):
    tool = shutil.which("hotkeygen")
    if tool:
        with contextlib.suppress(OSError, subprocess.SubprocessError):
            subprocess.run([tool, *arguments], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10,
                           check=False)


def launch_failed(text):
    """EmulationStation shows this file when the command ends with 250."""
    with contextlib.suppress(OSError):
        ERROR_FILE.write_text(text, encoding="utf-8")
    print(text, file=sys.stderr)
    return 250


def stop_command():
    return f"{sys.executable} {HOME / 'switch-launch.py'} stop"


# ------------------------------------------------------- Batocera's launcher

APPS = ("eden", "ryujinx", "citron", "nxemu", "sudachi", "suyu", "yuzu", "home")


def mouse_pointer(show):
    """EmulationStation keeps the mouse pointer hidden: shows it for a window, or hides it again. batocera-mouse is
    Batocera's own tool for it; unclutter-remote is what its older X11 versions have."""
    for command in (["batocera-mouse", "show" if show else "hide"], ["unclutter-remote", "-s" if show else "-h"]):
        if shutil.which(command[0]):
            with contextlib.suppress(OSError, subprocess.SubprocessError):
                subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, timeout=5, check=False)
            return


def open_app(path):
    """A "Switch Apps" entry (.switchapp, made by switch-shortcuts.sh): opens that emulator's window, or Switch
    Manager, and waits for it to close so EmulationStation comes back afterwards, as after a game."""
    try:
        target = Path(path).read_text(encoding="utf-8", errors="replace").split()[0].strip().lower()
    except (OSError, IndexError):
        target = ""
    if target == "manager":
        command = [sys.executable, str(HOME / "switch-manager")]
    elif target in APPS:
        command = ["bash", str(HOME / "switch-open.sh"), target]
    else:
        return launch_failed(f"This Switch Apps entry names nothing to open ({target or 'empty'}).")
    environment = dict(os.environ, SWITCH_FOREGROUND="1")
    if target == "home":    # full screen and played with a controller, like a game: no mouse pointer
        return subprocess.run(command, env=environment, stdin=subprocess.DEVNULL, check=False).returncode
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))    # so the pointer is hidden again then too
    mouse_pointer(True)
    try:
        return subprocess.run(command, env=environment, stdin=subprocess.DEVNULL, check=False).returncode
    finally:
        mouse_pointer(False)


def launch(arguments):
    options = read_options(arguments)
    rom = options.get("rom", "")
    if not rom or not os.path.exists(rom):
        return launch_failed("This Switch game was not found.")
    if rom.lower().endswith(".switchapp"):
        return open_app(rom)
    with contextlib.suppress(OSError):
        ERROR_FILE.unlink()
    code = launch_through_batocera(options)
    if code is not None:
        return code
    return run_game(options)


def launch_through_batocera(options):
    """Has Batocera's own launcher start the game. Returns None when that did not work and the game still has to
    be started."""
    tool = shutil.which("batocera-launch") or shutil.which("emulatorlauncher")
    if not tool or read_conf().get("BATOCERA_LAUNCHER", "yes").lower() in ("0", "no", "off", "false"):
        return None
    system, _ = read_batocera(options["rom"])
    if not system.get("emulator"):
        # Batocera's launcher stops when the system has no emulator chosen
        set_default_emulator()
    command = [tool]
    for name, value in {**options, "system": SYSTEM, "emulator": LAUNCHER_NAME, "core": build_for(options["rom"])}.items():
        command += [f"-{name}", value]
    started = Path(tempfile.mkdtemp(prefix="switch-launch-")) / "started"
    script = str(HOME / "switch-launch.py")
    environment = {
        **os.environ,
        "PYTHONPATH": os.pathsep.join(filter(None, (str(HOME / "launcher"), os.environ.get("PYTHONPATH")))),
        "PYTHONDONTWRITEBYTECODE": "1",
        "SWITCH_SCRIPT": script,
        "SWITCH_STOP": stop_command(),
        "SWITCH_STARTED": str(started),
        "SWITCH_OPTIONS": json.dumps(options),
    }
    process, cancelled = None, False

    def forward(*_):
        nonlocal cancelled
        cancelled = True
        if process is not None and process.poll() is None:
            stop()
            process.terminate()

    signal.signal(signal.SIGTERM, forward)
    try:
        process = subprocess.Popen(command, env=environment)
        deadline = time.monotonic() + 60
        while process.poll() is None and not started.exists():
            if time.monotonic() > deadline:
                print(f"{tool} did not get to the game within a minute", file=sys.stderr)
                process.terminate()
                with contextlib.suppress(subprocess.TimeoutExpired):
                    process.wait(10)
                process.kill()
                break
            time.sleep(0.1)
        code = process.wait()
        if started.exists():
            # the game ran; a problem is already in ERROR_FILE for EmulationStation
            return 250 if ERROR_FILE.is_file() else code
        if cancelled:
            return 0
        print(f"{tool} did not start the game (exit code {code}); starting it directly", file=sys.stderr)
        return None
    except OSError as error:
        print(f"{tool}: {error}", file=sys.stderr)
        return None
    finally:
        shutil.rmtree(started.parent, ignore_errors=True)


def set_default_emulator():
    build = switch.default_build()
    tool = shutil.which("batocera-settings-set")
    if tool:
        for key, value in ((f"{SYSTEM}.emulator", switch.emulator_of(build)), (f"{SYSTEM}.core", build)):
            subprocess.run([tool, key, value], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)


def run_for_batocera():
    """Called by Batocera's launcher through the plug-ins in launcher/."""
    Path(os.environ["SWITCH_STARTED"]).touch()
    options = json.loads(os.environ["SWITCH_OPTIONS"])
    for name in ("SWITCH_STARTED", "SWITCH_OPTIONS", "SWITCH_SCRIPT", "SWITCH_STOP"):
        os.environ.pop(name, None)
    paths = [path for path in os.environ.pop("PYTHONPATH", "").split(os.pathsep)
             if path and path != str(HOME / "launcher")]
    if paths:
        os.environ["PYTHONPATH"] = os.pathsep.join(paths)
    return run_game(options, batocera=True)


# ---------------------------------------------------------------- the game

def last_error():
    with contextlib.suppress(OSError):
        lines = [line for line in LOG.read_text(errors="replace").splitlines() if "ERROR:" in line]
        if lines:
            return re.sub(r"^\[Switch\] ERROR: ", "", lines[-1]).strip()
    return ""


def run_game(options, batocera=False):
    """Starts Launch.sh. batocera: Batocera's launcher called us, and takes care of hotkeys, power and video
    mode."""
    rom = options["rom"]
    environment = dict(os.environ)
    environment["SWITCH_BUILD"] = build_for(rom)
    environment["SWITCH_PLAYERS"] = json.dumps(players(options))
    environment["SWITCH_RUN"] = str(RUN)
    environment.update({key: value for key, value in read_conf().items() if key.startswith(("SDL_", "QT_"))})
    process = None

    def forward(*_):
        stop()
        if process is not None and process.poll() is None:
            process.terminate()

    signal.signal(signal.SIGTERM, forward)
    own = {} if batocera else {name: value for name, value in {**read_batocera(rom)[0], **read_batocera(rom)[1]}.items()
                               if name in power.NAMES}
    with contextlib.nullcontext() if batocera else power.applied(own, read_shared()) as processors:
        if processors:
            with contextlib.suppress(OSError):
                os.sched_setaffinity(0, processors)  # the game inherits this
        if not batocera:
            hotkeys("--new-context", "switch", json.dumps({"exit": stop_command()}))
        try:
            process = subprocess.Popen(["bash", str(LAUNCH), rom], env=environment, stdin=subprocess.DEVNULL)
            code = process.wait()
        finally:
            if not batocera:
                hotkeys("--default-context")
    try:
        stopped = json.loads(RUN.read_text()).get("stopped", False)
    except (OSError, ValueError):
        stopped = False
    with contextlib.suppress(OSError):
        RUN.unlink()
    if code == 0 or stopped or code in (-signal.SIGTERM, 128 + signal.SIGTERM):
        return 0
    reason = last_error() or f"The emulator stopped with exit code {code}."
    return launch_failed(f"{reason}\n\nFull log: {LOG}")


def stop():
    """Ends the running game: the exit hotkey, or EmulationStation stopping it."""
    try:
        state = json.loads(RUN.read_text())
        pid = int(state["pid"])
    except (OSError, ValueError, KeyError, TypeError):
        return 0
    state["stopped"] = True
    with contextlib.suppress(OSError):
        RUN.write_text(json.dumps(state))
    # the emulator runs in a process group of its own, with the AppImage's children
    for sig, wait in ((signal.SIGTERM, 5), (signal.SIGKILL, 0)):
        with contextlib.suppress(OSError):
            os.killpg(pid, sig)
        for _ in range(wait * 10):
            try:
                os.killpg(pid, 0)
            except OSError:
                return 0
            time.sleep(0.1)
    return 0


def main(arguments):
    command = arguments[0] if arguments else ""
    if command == "launch":
        return launch(arguments[1:])
    if command == "run":
        return run_for_batocera()
    if command == "stop":
        return stop()
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
