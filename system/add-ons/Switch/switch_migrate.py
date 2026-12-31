#!/usr/bin/env python3
# Switch for Batocera: brings saves, mods, installed updates and DLC, and settings over from other Switch add-ons
# (Foclabroc's pack, BUA's and SBUA's Switch add-ons, SX Mod Manager's folders) into this add-on's folders.
# Everything is copied: the other add-on's folders are left as they are, and nothing of ours is replaced.
# SPDX-License-Identifier: GPL-2.0-or-later
"""switch_migrate.py find     what can be brought over
switch_migrate.py copy     bring all of it over"""

from __future__ import annotations

import contextlib
import os
import re
import shutil
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import switch  # noqa: E402

CONFIGS = switch.SYSTEM_HOME / "configs"
DONE = switch.HOME / "migrated.json"
HEX16 = re.compile(r"[0-9A-Fa-f]{16}")
HEX32 = re.compile(r"[0-9A-Fa-f]{32}")
ZEROS = "0" * 16
# yuzu-family folders other add-ons used: settings and data in configs/<name> (Foclabroc's pack), data in
# saves/switch/eden (SBUA), shared saves and mods in saves/switch/eden_citron (Foclabroc's pack, SX Mod Manager)
YUZU_PLACES = [CONFIGS / n for n in ("yuzu", "eden", "citron", "sudachi", "suyu")] + \
              [switch.SAVES / "eden", switch.SAVES / "eden_citron"] + \
              [CONFIGS / "eden-nightly/eden", switch.SAVES / "eden-nightly/eden", switch.SAVES / "citron",
               switch.SAVES / "suyu"]  # BUA's and SBUA's
# Ryujinx's own data folder, or its bis folder kept in saves/switch; the settings folder that goes with it
RYUJINX_PLACES = {CONFIGS / "Ryujinx": "Ryujinx", switch.SAVES / "ryujinx/bis": "Ryujinx",
                  CONFIGS / "Ryujinx-canary": "Ryujinx-canary", switch.SAVES / "ryujinx-canary/bis": "Ryujinx-canary",
                  CONFIGS / "Kenji-NX": "Kenji-NX", switch.SAVES / "kenjinx/bis": "Kenji-NX"}
MOD_PLACES = [switch.SAVES / "eden_citron/mods", switch.SAVES / "ryujinx/mods/contents",
              CONFIGS / "Ryujinx/mods/contents"]


def real(path):
    with contextlib.suppress(OSError):
        return Path(os.path.realpath(path))
    return Path(path)


def size_of(path):
    total = 0
    for folder, _, files in os.walk(path, followlinks=True):
        for name in files:
            with contextlib.suppress(OSError):
                total += os.stat(os.path.join(folder, name)).st_size
    return total


def has_files(path):
    return any(p.is_file() for p in Path(path).rglob("*")) if Path(path).is_dir() else False


def ours():
    """Our own folders, never used as a source."""
    return {real(p) for p in (switch.SAVES / "yuzu", switch.SAVES / "ryujinx", switch.MODS,
                              switch.DATA_ROOT / "eden", switch.CONFIG_ROOT / "eden", switch.CONFIG_ROOT / "Ryujinx")}


def copy_missing(source, target, skip=(), report=None):
    """Copies what source holds into target, file by file, never replacing a file; links are followed. skip:
    paths (relative to source) left out. Returns the number of files copied."""
    source, target = Path(source), Path(target)
    copied = 0
    for folder, folders, files in os.walk(source, followlinks=True):
        relative = Path(folder).relative_to(source)
        folders[:] = [f for f in folders if str(relative / f) not in skip
                      and real(Path(folder) / f) not in ours()]
        for name in files:
            destination = target / relative / name
            if str(relative / name) in skip or destination.exists():
                continue
            destination.parent.mkdir(parents=True, exist_ok=True)
            with contextlib.suppress(OSError):
                shutil.copy2(os.path.join(folder, name), destination)
                copied += 1
                if report and copied % 200 == 0:
                    report.message(f"Copied {copied} files")
                    report.check()
    return copied


# ------------------------------------------------------------------------------ finding

def yuzu_save_dir(place):
    """The save folder in an old yuzu-family place: <data>/nand/user/save, or the place itself when it holds
    0000000000000000/<user>/<game> (a shared save folder)."""
    for candidate in (place / "nand/user/save", place):
        if (candidate / ZEROS).is_dir():
            return candidate
    return None


def done():
    import json
    with contextlib.suppress(OSError, ValueError):
        return json.loads(DONE.read_text())
    return {}


def find():
    """[{id, label, size, kind, source, done}] of what can be brought over; done: copied before (its date)."""
    found, seen = [], set(ours())

    def add(ident, label, kind, source, **extra):
        resolved = real(source)
        if resolved in seen or not has_files(source):
            return
        seen.add(resolved)
        found.append({"id": ident, "label": label, "kind": kind, "source": Path(source),
                      "size": size_of(source), **extra})

    for place in YUZU_PLACES:
        if not place.is_dir() or real(place) in ours():
            continue
        where = str(place).replace(str(switch.USERDATA) + "/", "")
        saves = yuzu_save_dir(place)
        if saves:
            add(f"yuzu-saves:{place}", f"Eden-type saves from {where}", "yuzu-saves", saves)
        if (place / "nand").is_dir():
            add(f"yuzu-nand:{place}", f"Eden-type installed updates, DLC and profiles from {where}", "yuzu-nand",
                place / "nand")
        if (place / "sdmc").is_dir():
            add(f"yuzu-sdmc:{place}", f"Eden-type SD card from {where}", "yuzu-sdmc", place / "sdmc")
        if (place / "load").is_dir():
            add(f"mods:{place}/load", f"Mods from {where}/load", "mods", place / "load")
        if (place / "qt-config.ini").is_file() and not switch.qt_config("eden").exists():
            found.append({"id": f"yuzu-settings:{place}", "label": f"Eden settings from {where}",
                          "kind": "yuzu-settings", "source": place, "size": 0})
    for place in MOD_PLACES:
        if place.is_dir():
            add(f"mods:{place}", f"Mods from {str(place).replace(str(switch.USERDATA) + '/', '')}", "mods", place)
    for place in RYUJINX_PLACES:
        bis = place / "bis" if (place / "bis").exists() else place
        if not (bis / "user/save").is_dir() or real(bis) == real(switch.ryujinx_root("ryujinx") / "bis"):
            continue
        where = str(place).replace(str(switch.USERDATA) + "/", "")
        home = CONFIGS / RYUJINX_PLACES[place]
        home = home if home.is_dir() and real(home) not in ours() else None
        add(f"ryujinx:{place}", f"Ryujinx saves, installed updates, DLC and profiles from {where}", "ryujinx",
            bis, home=home)
    copied_before = done()
    for item in found:
        item["done"] = copied_before.get(item["id"], "")
    return found


# ------------------------------------------------------------------------------ copying

def user_folders():
    base = switch.SAVES / "yuzu" / ZEROS
    with contextlib.suppress(OSError):
        return [p for p in base.iterdir() if p.is_dir() and HEX32.fullmatch(p.name) and p.name.strip("0")]
    return []


def copy_yuzu_saves(source, report):
    mine = user_folders()
    copied = copy_missing(source, switch.SAVES / "yuzu", report=report)
    # saves made under another emulator profile go into this emulator's profile(s) too, where that game has none
    for old_user in (source / ZEROS).iterdir():
        if not (old_user.is_dir() and HEX32.fullmatch(old_user.name) and old_user.name.strip("0")):
            continue
        for user in mine:
            if user.name.upper() != old_user.name.upper():
                for game in old_user.iterdir():
                    if game.is_dir() and not (user / game.name).exists():
                        copied += copy_missing(game, user / game.name, report=report)
    return copied


def ryujinx_has_saves():
    import switch_saves
    return any(s["family"] == "ryujinx" for s in switch_saves.find_saves())


def copy_ryujinx(item, report):
    """A Ryujinx bis folder: its saves only when ours has none (Ryujinx numbers saves in an index of its own,
    which is brought along); its installed updates and DLC always."""
    bis, root = item["source"], switch.ryujinx_root("ryujinx")
    notes, copied = [], 0
    if ryujinx_has_saves():
        notes.append("Ryujinx already has saves here, so the other add-on's Ryujinx saves were not copied (use "
                     "Save backup to copy games one by one)")
        copied += copy_missing(bis, root / "bis", skip={"user/save", "system/save", "user/saveMeta"}, report=report)
    else:
        target_saves = switch.SAVES / "ryujinx"
        target_saves.mkdir(parents=True, exist_ok=True)
        copied += copy_missing(bis / "user/save", target_saves, report=report)
        for index in ("system/save", "user/saveMeta"):
            if (bis / index).is_dir():
                shutil.rmtree(root / "bis" / index, ignore_errors=True)
                copied += copy_missing(bis / index, root / "bis" / index, report=report)
        copied += copy_missing(bis, root / "bis", skip={"user/save", "system/save", "user/saveMeta"}, report=report)
        home = item.get("home")
        if home and (home / "system/Profiles.json").is_file():
            (root / "system").mkdir(parents=True, exist_ok=True)
            shutil.copy2(home / "system/Profiles.json", root / "system/Profiles.json")
            copied += 1
    home = item.get("home")
    if home and (home / "Config.json").is_file() and not (root / "Config.json").exists():
        shutil.copy2(home / "Config.json", root / "Config.json")
        copied += 1
    return copied, notes


def record(ident):
    import json
    data = done()
    data[ident] = time.strftime("%Y-%m-%d")
    DONE.parent.mkdir(parents=True, exist_ok=True)
    DONE.write_text(json.dumps(data, indent=1))


def tidy_nested():
    """SBUA kept Ryujinx's bis, and SX Mod Manager its mods, inside saves/switch/ryujinx, which is this add-on's
    Ryujinx save folder: once copied they are moved out of it, to saves/switch/from-other-add-ons."""
    moved = []
    for name in ("bis", "mods"):
        folder = switch.SAVES / "ryujinx" / name
        if folder.is_dir() and not folder.is_symlink():
            target = switch.SAVES / "from-other-add-ons" / f"ryujinx-{name}-{time.strftime('%Y%m%d-%H%M%S')}"
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(folder), str(target))
            moved.append(str(target))
    return moved


def copy(items, report=None):
    """Brings the chosen items over. Returns lines saying what was done."""
    lines = []
    for number, item in enumerate(items):
        if report:
            report.message(item["label"])
            report.percent(number * 100 / max(len(items), 1))
            report.check()
        kind, source = item["kind"], item["source"]
        notes = []
        if kind == "yuzu-saves":
            copied = copy_yuzu_saves(source, report)
        elif kind == "yuzu-nand":
            copied = copy_missing(source, switch.nand("eden"), skip={"user/save"}, report=report)
        elif kind == "yuzu-sdmc":
            copied = copy_missing(source, switch.yuzu_data("eden") / "sdmc", report=report)
        elif kind == "mods":
            copied = copy_missing(source, switch.MODS, report=report)
            switch.upper_case_mods()
        elif kind == "yuzu-settings":
            target = switch.qt_config("eden").parent
            copied = 0
            if not (target / "qt-config.ini").exists():
                target.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source / "qt-config.ini", target / "qt-config.ini")
                copied = 1 + (copy_missing(source / "input", target / "input") if (source / "input").is_dir() else 0)
        elif kind == "ryujinx":
            copied, notes = copy_ryujinx(item, report)
        else:
            continue
        lines.append(f"{item['label']}: {copied} file(s) copied")
        lines += notes
        record(item["id"])
    moved = tidy_nested()
    if moved:
        lines.append("Folders the other add-ons kept inside this add-on's Ryujinx save folder were moved to "
                     "saves/switch/from-other-add-ons once copied.")
    for build in switch.installed_builds():
        with contextlib.suppress(OSError):
            switch.link_saves(build)
            switch.link_mods(build)
    return lines


# --------------------------------------------------------------------------- command line

def main(arguments):
    command = arguments[0] if arguments else ""
    if command == "find":
        for item in find():
            print(f"{item['size'] / 1048576:8.1f} MB  {item['label']}")
        return 0
    if command == "copy":
        for line in copy(find(), switch.Report()):
            print(line)
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
