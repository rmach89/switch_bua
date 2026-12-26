#!/usr/bin/env python3
# Switch for Batocera: a left and a right Joy-Con as one controller.
# Batocera's kernel driver (hid-nintendo) gives each Joy-Con its own device. This joins a connected pair into one
# virtual controller, made like joycond's "Nintendo Switch Combined Joy-Cons" (same name, ids and buttons), so
# EmulationStation, SDL and the emulators already know its layout. The two Joy-Cons are held (grabbed) while
# joined, so nothing sees them twice; when one goes away the pair is let go. Python only: no packages needed.
# SPDX-License-Identifier: GPL-2.0-or-later
"""switch_joycons.py run        join pairs as they connect (what the boot service and Switch Manager start)
switch_joycons.py start      start that in the background (when Joy-Cons are turned on in switch.conf)
switch_joycons.py stop       stop it
switch_joycons.py status     the Switch controllers connected, and whether pairs are joined"""

from __future__ import annotations

import contextlib
import errno
import fcntl
import os
import select
import signal
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import switch  # noqa: E402

DEVICES = Path("/proc/bus/input/devices")
UINPUT = "/dev/uinput"
PIDFILE = Path("/var/run/switch-joycons.pid")
LOG = switch.LOGS / "switch-joycons.log"
LEFT, RIGHT = "Nintendo Switch Left Joy-Con", "Nintendo Switch Right Joy-Con"
COMBINED = "Nintendo Switch Combined Joy-Cons"
# joycond's virtual controller: bus virtual, Nintendo, product 2008. SDL's controller list has this layout.
BUS_VIRTUAL, VENDOR, PRODUCT, VERSION = 0x06, 0x057E, 0x2008, 0x0000

EV_SYN, EV_KEY, EV_ABS = 0x00, 0x01, 0x03
BTN = {"south": 0x130, "east": 0x131, "north": 0x133, "west": 0x134, "z": 0x135, "tl": 0x136, "tr": 0x137,
       "tl2": 0x138, "tr2": 0x139, "select": 0x13A, "start": 0x13B, "mode": 0x13C, "thumbl": 0x13D,
       "thumbr": 0x13E, "up": 0x220, "down": 0x221, "left": 0x222, "right": 0x223}
ABS_X, ABS_Y, ABS_RX, ABS_RY = 0x00, 0x01, 0x03, 0x04
# what each Joy-Con gives the pair (its SL and SR are left out: they would clash with the other side's L and R)
SIDE_KEYS = {"left": {BTN[k] for k in ("tl", "tl2", "select", "thumbl", "z", "up", "down", "left", "right")},
             "right": {BTN[k] for k in ("south", "east", "north", "west", "tr", "tr2", "start", "mode", "thumbr")}}
SIDE_ABS = {"left": (ABS_X, ABS_Y), "right": (ABS_RX, ABS_RY)}

EVENT = struct.Struct("llHHi")      # struct input_event on 64-bit Linux
ABSINFO = struct.Struct("6i")       # value, minimum, maximum, fuzz, flat, resolution
EVIOCGRAB = 0x40044590
UI_SET_EVBIT, UI_SET_KEYBIT, UI_SET_ABSBIT = 0x40045564, 0x40045565, 0x40045567
UI_DEV_SETUP, UI_ABS_SETUP, UI_DEV_CREATE, UI_DEV_DESTROY = 0x405C5503, 0x401C5504, 0x5501, 0x5502


def eviocgabs(code):
    return 0x80184540 + code


def log(text):
    with contextlib.suppress(OSError):
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as out:
            out.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {text}\n")


# ------------------------------------------------------------------------------ devices

def parse_devices(text):
    """[{name, event, phys, uniq}] from /proc/bus/input/devices."""
    found = []
    for block in text.strip().split("\n\n"):
        info = {"name": "", "event": "", "phys": "", "uniq": ""}
        for line in block.splitlines():
            if line.startswith("N: Name="):
                info["name"] = line.split("=", 1)[1].strip().strip('"')
            elif line.startswith("P: Phys="):
                info["phys"] = line.split("=", 1)[1].strip()
            elif line.startswith("U: Uniq="):
                info["uniq"] = line.split("=", 1)[1].strip()
            elif line.startswith("H: Handlers="):
                for handler in line.split("=", 1)[1].split():
                    if handler.startswith("event"):
                        info["event"] = f"/dev/input/{handler}"
        if info["name"] and info["event"]:
            found.append(info)
    return found


def switch_controllers():
    with contextlib.suppress(OSError):
        return [d for d in parse_devices(DEVICES.read_text(errors="replace")) if d["name"].startswith("Nintendo Switch")
                and not d["name"].endswith("IMU")]
    return []


# ------------------------------------------------------------------------------- joining

class Pair:
    """A left and a right Joy-Con joined into one virtual controller while both are connected."""

    def __init__(self, left, right):
        self.left, self.right = left, right
        self.files = {}
        self.uinput = None
        self.stopped = threading.Event()

    def open(self):
        for side, device in (("left", self.left), ("right", self.right)):
            fd = os.open(device["event"], os.O_RDONLY | os.O_NONBLOCK)
            self.files[fd] = side
            fcntl.ioctl(fd, EVIOCGRAB, 1)
        self.uinput = os.open(UINPUT, os.O_WRONLY | os.O_NONBLOCK)
        for kind in (EV_SYN, EV_KEY, EV_ABS):
            fcntl.ioctl(self.uinput, UI_SET_EVBIT, kind)
        for code in sorted(SIDE_KEYS["left"] | SIDE_KEYS["right"]):
            fcntl.ioctl(self.uinput, UI_SET_KEYBIT, code)
        for fd, side in self.files.items():
            for code in SIDE_ABS[side]:
                fcntl.ioctl(self.uinput, UI_SET_ABSBIT, code)
                info = bytearray(ABSINFO.size)
                try:
                    fcntl.ioctl(fd, eviocgabs(code), info)
                    values = ABSINFO.unpack(info)
                except OSError:
                    values = (0, -32767, 32767, 250, 500, 0)
                fcntl.ioctl(self.uinput, UI_ABS_SETUP, struct.pack("Hxx6i", code, *values))
        setup = struct.pack("HHHH80sI", BUS_VIRTUAL, VENDOR, PRODUCT, VERSION, COMBINED.encode(), 0)
        fcntl.ioctl(self.uinput, UI_DEV_SETUP, setup)
        fcntl.ioctl(self.uinput, UI_DEV_CREATE)
        player_lights(self.left, self.right)
        log(f"joined {self.left['event']} and {self.right['event']}")

    def run(self):
        try:
            self.open()
            while not self.stopped.is_set():
                ready, _, _ = select.select(list(self.files), [], [], 0.5)
                for fd in ready:
                    self.forward(fd)
        except OSError as error:
            if error.errno not in (errno.ENODEV, errno.EBADF, errno.ENOENT):
                log(f"pair stopped: {error}")
        finally:
            self.close()

    def forward(self, fd):
        side = self.files[fd]
        while True:
            try:
                data = os.read(fd, EVENT.size * 64)
            except BlockingIOError:
                return
            if not data:
                raise OSError(errno.ENODEV, "gone")
            out = bytearray()
            for offset in range(0, len(data) - EVENT.size + 1, EVENT.size):
                _, _, kind, code, value = EVENT.unpack_from(data, offset)
                if kind == EV_SYN or (kind == EV_KEY and code in SIDE_KEYS[side]) or \
                        (kind == EV_ABS and code in SIDE_ABS[side]):
                    out += EVENT.pack(0, 0, kind, code, value)
            if out:
                os.write(self.uinput, bytes(out))

    def close(self):
        if self.uinput is not None:
            with contextlib.suppress(OSError):
                fcntl.ioctl(self.uinput, UI_DEV_DESTROY)
            with contextlib.suppress(OSError):
                os.close(self.uinput)
            self.uinput = None
        for fd in list(self.files):
            with contextlib.suppress(OSError):
                fcntl.ioctl(fd, EVIOCGRAB, 0)
            with contextlib.suppress(OSError):
                os.close(fd)
        self.files.clear()
        log(f"let go of {self.left['event']} and {self.right['event']}")


def player_lights(*devices):
    """Player 1's light on both Joy-Cons, to show they are joined."""
    for device in devices:
        leds = Path("/sys/class/input") / Path(device["event"]).name / "device/device/leds"
        with contextlib.suppress(OSError):
            for led in leds.iterdir():
                if "player" in led.name:
                    (led / "brightness").write_text("1" if led.name.endswith("player-1") else "0")


def pairs_to_join(devices, busy):
    """Free left and right Joy-Cons, paired in the order they connected."""
    lefts = [d for d in devices if d["name"] == LEFT and d["event"] not in busy]
    rights = [d for d in devices if d["name"] == RIGHT and d["event"] not in busy]
    return list(zip(lefts, rights))


def run():
    """Joins pairs as they connect, until stopped."""
    running = {}
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    if not os.path.exists(UINPUT):
        subprocess.run(["modprobe", "uinput"], check=False, stderr=subprocess.DEVNULL)
    log("started")
    while not stop.is_set():
        for key, (pair, thread) in list(running.items()):
            if not thread.is_alive():
                del running[key]
        busy = {event for key in running for event in key}
        for left, right in pairs_to_join(switch_controllers(), busy):
            pair = Pair(left, right)
            thread = threading.Thread(target=pair.run, daemon=True)
            running[(left["event"], right["event"])] = (pair, thread)
            thread.start()
        stop.wait(2)
    for pair, thread in running.values():
        pair.stopped.set()
        thread.join(2)
    log("stopped")


# --------------------------------------------------------------------- starting, stopping

def running_pid():
    with contextlib.suppress(OSError, ValueError):
        pid = int(PIDFILE.read_text().strip())
        os.kill(pid, 0)
        if "switch_joycons" in Path(f"/proc/{pid}/cmdline").read_text(errors="replace"):
            return pid
    return 0


def start():
    if running_pid():
        return running_pid()
    process = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "run"], stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    with contextlib.suppress(OSError):
        PIDFILE.write_text(str(process.pid))
    return process.pid


def stop():
    pid = running_pid()
    if pid:
        with contextlib.suppress(OSError):
            os.kill(pid, signal.SIGTERM)
        for _ in range(30):
            if not running_pid():
                break
            time.sleep(0.1)
    with contextlib.suppress(OSError):
        PIDFILE.unlink()


def enabled():
    return switch.read_conf().get("joycons", "") == "on"


def status():
    devices = switch_controllers()
    return {"running": bool(running_pid()), "enabled": enabled(),
            "controllers": [d["name"].replace("Nintendo Switch ", "") for d in devices]}


def main(arguments):
    command = arguments[0] if arguments else ""
    if command == "run":
        run()
        return 0
    if command == "start":
        if enabled():
            print(f"running ({start()})")
        else:
            print("Joy-Cons are off in Switch Manager")
        return 0
    if command == "stop":
        stop()
        return 0
    if command == "status":
        info = status()
        print(f"joining pairs: {'on' if info['enabled'] else 'off'}, {'running' if info['running'] else 'not running'}")
        for name in info["controllers"]:
            print(f"  {name}")
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
