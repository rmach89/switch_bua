#!/usr/bin/env python3
# Switch for Batocera: save backups, restores, and copies between the yuzu family and Ryujinx.
# Saves live in /userdata/saves/switch (switch.py link_saves):
#   yuzu/0000000000000000/<user>/<TITLE ID>/          Eden, Citron Neo, Sudachi, Suyu, Yuzu
#   ryujinx/<save number>/0/ (+ ExtraData0, which starts with the title ID)   Ryujinx
# Backups are zips in /userdata/saves/switch/backups, each with a switch-backup.json saying what it holds.
# SPDX-License-Identifier: GPL-2.0-or-later
"""switch_saves.py list                       the games' saves: family, title ID, folder, size
switch_saves.py backup [<title ID> ...]     back up those games' saves (all when none given)
switch_saves.py backups                    the backups
switch_saves.py restore <zip>              put a backup back (what is there now is backed up first)
switch_saves.py copy <title ID> yuzu|ryujinx   copy a game's save to the other family
switch_saves.py auto --since <seconds>      back up the saves changed since then, keeping the newest few
                                           (what a game's end runs; off when save_backup_auto=off in switch.conf)"""

from __future__ import annotations

import contextlib
import json
import re
import shutil
import struct
import sys
import tempfile
import time
import zipfile
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import switch  # noqa: E402

BACKUPS = switch.SAVES / "backups"
FAMILIES = {"yuzu": "Eden, Citron Neo, Sudachi, Suyu, Yuzu", "ryujinx": "Ryujinx"}
HEX16 = re.compile(r"[0-9A-Fa-f]{16}")
HEX32 = re.compile(r"[0-9A-Fa-f]{32}")
ZERO_USER = "0" * 32
INFO = "switch-backup.json"


def root(family):
    return switch.SAVES / family


# ------------------------------------------------------------------------------ finding

def ryujinx_title(folder):
    """A Ryujinx save folder's title ID (and user), from its ExtraData: ('', '') when it is not a game's."""
    for name in ("ExtraData0", "ExtraData1"):
        with contextlib.suppress(OSError, struct.error):
            data = (folder / name).read_bytes()[:24]
            program, user_low, user_high = struct.unpack("<QQQ", data)
            if program:
                return f"{program:016X}", f"{user_high:016X}{user_low:016X}"
    return "", ""


def find_saves():
    """[{family, tid, user, folder, size, changed}] for every game save found."""
    found = []
    base = root("yuzu") / ("0" * 16)
    with contextlib.suppress(OSError):
        for user in base.iterdir():
            if user.is_dir() and HEX32.fullmatch(user.name):
                for game in user.iterdir():
                    if game.is_dir() and HEX16.fullmatch(game.name) and int(game.name, 16):
                        found.append(entry("yuzu", game.name.upper(), user.name.upper(), game))
    with contextlib.suppress(OSError):
        for folder in root("ryujinx").iterdir():
            if folder.is_dir() and HEX16.fullmatch(folder.name):
                tid, user = ryujinx_title(folder)
                if tid:
                    found.append(entry("ryujinx", tid, user, folder))
    return found


def entry(family, tid, user, folder):
    size, changed = 0, 0.0
    for path in folder.rglob("*"):
        with contextlib.suppress(OSError):
            if path.is_file():
                info = path.stat()
                size += info.st_size
                changed = max(changed, info.st_mtime)
    return {"family": family, "tid": tid, "user": user, "folder": folder, "size": size, "changed": changed}


def game_names():
    """{TITLE ID: name}, from Game patches' look at this computer's games."""
    with contextlib.suppress(Exception):
        import switch_patches
        return {tid: name for tid, name in switch_patches.local_games().items() if name}
    return {}


# ------------------------------------------------------------------------------ backups

def clean(text):
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", text).strip(" .")[:60] or "game"


def backup(save, names=None, note=""):
    """Zips one save into the backups folder. Returns the zip's path."""
    names = names if names is not None else game_names()
    name = names.get(save["tid"], "")
    BACKUPS.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y-%m-%d %H-%M-%S")
    label = f"{clean(name)} " if name else ""
    base = f"{label}[{save['tid']}] {save['family']} {stamp}{' ' + note if note else ''}"
    target, number = BACKUPS / f"{base}.zip", 2
    while target.exists():
        target, number = BACKUPS / f"{base} ({number}).zip", number + 1
    relative = save["folder"].relative_to(root(save["family"]))
    info = {"tid": save["tid"], "family": save["family"], "user": save["user"], "folder": str(relative),
            "name": name, "date": stamp, "note": note}
    temporary = target.with_suffix(".part")
    with zipfile.ZipFile(temporary, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(INFO, json.dumps(info, indent=1, ensure_ascii=False))
        for path in sorted(save["folder"].rglob("*")):
            if path.is_file() and not path.is_symlink():
                z.write(path, "save/" + str(path.relative_to(save["folder"])))
    temporary.replace(target)
    return target


def backups():
    """[{path, tid, family, name, date, note, folder}] newest first."""
    found = []
    with contextlib.suppress(OSError):
        for path in BACKUPS.glob("*.zip"):
            with contextlib.suppress(OSError, ValueError, KeyError, zipfile.BadZipFile):
                with zipfile.ZipFile(path) as z:
                    info = json.loads(z.read(INFO))
                found.append({**info, "path": path})
    found.sort(key=lambda b: b.get("date", ""), reverse=True)
    return found


def safe_extract(zip_path, target):
    """The zip's save/ folder into target (emptied first)."""
    with zipfile.ZipFile(zip_path) as z:
        members = [m for m in z.infolist() if m.filename.startswith("save/") and not m.is_dir()]
        for member in members:
            if not (target / member.filename[5:]).resolve().is_relative_to(target.resolve()):
                raise switch.AddonError(f"{zip_path.name} holds an unsafe path: {member.filename}")
        if target.exists():
            shutil.rmtree(target)
        target.mkdir(parents=True)
        for member in members:
            destination = target / member.filename[5:]
            destination.parent.mkdir(parents=True, exist_ok=True)
            with z.open(member) as source, open(destination, "wb") as out:
                shutil.copyfileobj(source, out)


def restore(zip_path):
    """Puts a backup back where it came from. What is there now is backed up first. Returns that backup (or
    None when there was nothing)."""
    zip_path = Path(zip_path)
    with zipfile.ZipFile(zip_path) as z:
        info = json.loads(z.read(INFO))
    family = info["family"]
    if family not in FAMILIES or ".." in Path(info["folder"]).parts:
        raise switch.AddonError(f"{zip_path.name} is not a backup this add-on made.")
    target = root(family) / info["folder"]
    if family == "ryujinx":
        if not target.is_dir():
            raise switch.AddonError("Ryujinx no longer has this save. Start the game once in Ryujinx so it makes "
                                    "a new save, then copy the backup in with Copy instead.")
        tid, _ = ryujinx_title(target)
        if tid and tid != info["tid"]:
            raise switch.AddonError("Ryujinx now uses that save folder for another game, so the backup was not "
                                    "put back.")
    before = None
    if target.is_dir() and any(target.iterdir()):
        before = backup(entry(family, info["tid"], info.get("user", ""), target), note="before restore")
    safe_extract(zip_path, target)
    return before


# --------------------------------------------------------------------- automatic backups

AUTO_NOTE = "auto"
KEEP_DEFAULT = 5


def auto_settings():
    """(on, how many automatic backups to keep per game and emulator family)"""
    conf = switch.read_conf()
    try:
        keep = max(1, min(50, int(conf.get("save_backup_keep", KEEP_DEFAULT))))
    except ValueError:
        keep = KEEP_DEFAULT
    return conf.get("save_backup_auto", "on") != "off", keep


def set_auto(on, keep):
    switch.set_conf("save_backup_auto", "on" if on else "off")
    switch.set_conf("save_backup_keep", str(max(1, min(50, int(keep)))))


def auto_backup(since, keep=None):
    """Backs up every save changed since then (a game that just closed), then keeps only the newest automatic
    backups of each game. Returns the backups made."""
    on, kept = auto_settings()
    if not on:
        return []
    keep = keep or kept
    names = game_names()
    made = []
    for save in find_saves():
        if save["changed"] >= since:
            made.append(backup(save, names, AUTO_NOTE))
            prune(save["tid"], save["family"], keep)
    return made


def prune(tid, family, keep):
    """Deletes a game's oldest automatic backups beyond keep. Backups made by hand are never deleted."""
    autos = [b for b in backups() if b.get("note") == AUTO_NOTE and b["tid"] == tid and b["family"] == family]
    for old in autos[keep:]:
        with contextlib.suppress(OSError):
            old["path"].unlink()


# ------------------------------------------------------------------------------- copies

def copy_save(tid, to_family, report=None):
    """Copies a game's save from one family to the other: the newest save of the other family goes into the
    game's save in to_family, which has to exist (the game started once there). Returns the backup of what was
    there before."""
    tid = tid.upper()
    saves = [s for s in find_saves() if s["tid"] == tid]
    sources = sorted((s for s in saves if s["family"] != to_family), key=lambda s: s["changed"], reverse=True)
    targets = sorted((s for s in saves if s["family"] == to_family), key=lambda s: s["changed"], reverse=True)
    other = "Ryujinx" if to_family == "yuzu" else "an Eden-type emulator"
    here = "an Eden-type emulator" if to_family == "yuzu" else "Ryujinx"
    if not sources:
        raise switch.AddonError(f"{other} has no save for this game.")
    if not targets:
        raise switch.AddonError(f"Start the game once in {here} so it makes its save, then copy again.")
    source, target = sources[0], targets[0]
    before = backup(target, note="before copy")
    source_files = source["folder"] / "0" if source["family"] == "ryujinx" else source["folder"]
    target_files = target["folder"] / "0" if to_family == "ryujinx" else target["folder"]
    if source["family"] == "ryujinx" and not source_files.is_dir():
        source_files = source["folder"]
    with tempfile.TemporaryDirectory(prefix="switch-save-") as temporary:
        stage = Path(temporary) / "save"
        shutil.copytree(source_files, stage, symlinks=False,
                        ignore=shutil.ignore_patterns("ExtraData0", "ExtraData1") if source_files == source["folder"]
                        else None)
        if target_files.exists():
            shutil.rmtree(target_files)
        shutil.copytree(stage, target_files)
    if to_family == "ryujinx":
        # Ryujinx's working copy is made again from 0 when the game opens its save
        shutil.rmtree(target["folder"] / "1", ignore_errors=True)
    return before


# --------------------------------------------------------------------------- command line

def main(arguments):
    command, rest = (arguments[0], arguments[1:]) if arguments else ("", [])
    if command == "list":
        names = game_names()
        for save in find_saves():
            print(f"{save['family']}\t{save['tid']}\t{save['size']}\t{save['folder']}\t{names.get(save['tid'], '')}")
        return 0
    if command == "backup":
        wanted = {t.upper() for t in rest}
        names = game_names()
        for save in find_saves():
            if not wanted or save["tid"] in wanted:
                print(backup(save, names))
        return 0
    if command == "backups":
        for item in backups():
            print(f"{item['date']}\t{item['family']}\t{item['tid']}\t{item.get('name', '')}\t{item['path']}")
        return 0
    if command == "restore" and rest:
        before = restore(rest[0])
        print(f"restored; the save that was there is in {before}" if before else "restored")
        return 0
    if command == "auto" and len(rest) == 2 and rest[0] == "--since":
        for made in auto_backup(float(rest[1])):
            print(f"saves backed up: {made.name}")
        return 0
    if command == "copy" and len(rest) == 2 and rest[1] in FAMILIES:
        print(f"copied; the save that was there is in {copy_save(rest[0], rest[1])}")
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
