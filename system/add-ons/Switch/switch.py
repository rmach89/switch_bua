#!/usr/bin/env python3
# Switch for Batocera: the builds, their folders, saves and settings. Used by the launcher, Switch Manager,
# the updater and the installer.
# SPDX-License-Identifier: GPL-2.0-or-later
"""switch.py installed                 the installed builds, one per line
switch.py default                   the build used when a game has none chosen
switch.py executable <build>        the program to start for a build
switch.py family <build>            yuzu, ryujinx or nxemu
switch.py icon <build> [--refresh]  the emulator's own icon (taken from the build; nothing when it has none)
switch.py qt-config <build>         a yuzu-family build's qt-config.ini
switch.py ryujinx-root <build>      a Ryujinx-family build's data folder (Config.json lives there)
switch.py prepare <build>           copy /userdata/bios/switch in and link the saves (before a start)
switch.py link-saves [build ...]    keep the emulators' saves and mods in /userdata/saves/switch
switch.py migrate-conf              turn other Switch add-ons' emulator choices in batocera.conf into ours
switch.py move-content [--list]     move update and DLC files from the games folder to updates_dlc/switch-content"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.dont_write_bytecode = True

USERDATA = Path(os.environ.get("USERDATA", "/userdata"))
HOME = Path(os.environ.get("SWITCH_ADDON_DIR", USERDATA / "system/add-ons/Switch"))
EMULATOR_DIR = HOME / "emulators"
CONF = HOME / "switch.conf"
UPDATER_CONF = HOME / "updater.conf"
UPDATE_STATE = HOME / "update-info.json"
SELECTED = HOME / "selected-emulator"
LOGS = Path(os.environ.get("SWITCH_LOG_DIR", USERDATA / "system/logs"))
BATOCERA_CONF = Path(os.environ.get("BATOCERA_CONF", USERDATA / "system/batocera.conf"))
ROMS = Path(os.environ.get("SWITCH_ROMS", USERDATA / "roms/switch"))
SAVES = USERDATA / "saves/switch"
# updates and DLC: every emulator reads them from here where they are, without installing them
CONTENT = Path(os.environ.get("SWITCH_CONTENT", USERDATA / "updates_dlc/switch-content"))
CONTENT_FOLDERS = {"update": CONTENT / "updates", "dlc": CONTENT / "dlc"}
# where they were kept before (moved over by move_old_content)
OLD_CONTENT = USERDATA / "switch-content"
# every emulator's mods, one folder for all: mods/<title ID>/<mod name>/(exefs|romfs|cheats)
MODS = SAVES / "mods"
BIOS = USERDATA / "bios/switch"
SYSTEM_HOME = USERDATA / "system"
CONFIG_ROOT = SYSTEM_HOME / ".config"
DATA_ROOT = SYSTEM_HOME / ".local/share"
CACHE_ROOT = SYSTEM_HOME / ".cache"
SYSTEM = "switch"

# build -> name shown everywhere
BUILDS = {
    "eden": "Eden", "eden_pgo": "Eden PGO", "eden_nightly": "Eden Nightly",
    "ryujinx": "Ryujinx", "ryujinx_emuendo": "Ryujinx (Emuendo)", "citron_neo": "Citron Neo", "nxemu": "NxEmu",
    "sudachi": "Sudachi", "suyu": "Suyu", "yuzu": "Yuzu", "yuzu_ea": "Yuzu Early Access",
}
# Downloaded only when asked for in Switch Manager > Optional emulators
OPTIONAL = ("citron_neo", "sudachi", "suyu", "yuzu", "yuzu_ea")
# EmulationStation's emulators and their cores (the builds); the first core is the emulator's default.
# Keep in step with es_systems_switch.cfg and switch-launch.py.
EMULATORS = {
    "eden": ("eden", "eden_pgo", "eden_nightly"),
    "ryujinx": ("ryujinx", "ryujinx_emuendo"),
    "citron": ("citron_neo",),
    "nxemu": ("nxemu",),
    "sudachi": ("sudachi",),
    "suyu": ("suyu",),
    "yuzu": ("yuzu", "yuzu_ea"),
}
# How each build keeps its settings: the yuzu family (qt-config.ini), the Ryujinx family (Config.json), NxEmu.
FAMILY = {"eden": "yuzu", "eden_pgo": "yuzu", "eden_nightly": "yuzu", "citron_neo": "yuzu", "sudachi": "yuzu",
          "suyu": "yuzu", "yuzu": "yuzu", "yuzu_ea": "yuzu", "ryujinx": "ryujinx", "ryujinx_emuendo": "ryujinx",
          "nxemu": "nxemu"}
# yuzu family: the folder name under ~/.config and ~/.local/share (all Eden builds share one)
YUZU_FOLDERS = {"eden": "eden", "eden_pgo": "eden", "eden_nightly": "eden", "citron_neo": "citron",
                "sudachi": "sudachi", "suyu": "suyu", "yuzu": "yuzu", "yuzu_ea": "yuzu"}
# Ryujinx family: the data folder, given to the emulator with --root-data-dir.
# Ryujinx (Emuendo), set up in Switch Manager > Online play, shares the regular Ryujinx's folder.
RYUJINX_ROOTS = {"ryujinx": CONFIG_ROOT / "Ryujinx"}
# Other Switch add-ons' emulator and core names (Foclabroc's pack, BUA, the first switch_bua) -> our build
OLD_NAMES = {"eden-emu": "eden", "eden-pgo": "eden_pgo", "eden-nightly": "eden_nightly",
             "eden-nightly-emu": "eden_nightly", "ryujinx-canary-emu": "ryujinx", "ryujinx-canary": "ryujinx",
             "kenjinx-emu": "ryujinx", "kenjinx": "ryujinx",
             "ryujinx-emu": "ryujinx", "citron-emu": "citron_neo", "sudachi-emu": "sudachi",
             "suyu-emu": "suyu", "yuzu-emu": "yuzu", "yuzu-ea": "yuzu_ea", "yuzu-early-access": "yuzu_ea"}
# Emulator projects that offer a stable or a newer channel (Switch Manager > Settings > Emulator builds)
PROJECTS = {"ryujinx": "Ryujinx", "nxemu": "NxEmu"}
CHANNELS = {"ryujinx": ("canary", "stable"), "nxemu": ("stable", "dev")}
SAVE_FAMILY = {"yuzu": "yuzu", "ryujinx": "ryujinx"}
EXTERNAL_OPTION = "switch_external_content"
DRIVER_CACHES = ("mesa_shader_cache", "mesa_shader_cache_db", "nvidia", "radv_builtin_shaders")


class AddonError(Exception):
    pass


class Cancelled(Exception):
    pass


class Report:
    """Progress for long work. Switch Manager's window shows it; on the command line it is printed."""

    def message(self, text):
        print(text, flush=True)

    def percent(self, value):
        pass

    def check(self):
        pass


# -------------------------------------------------------------------- settings files

def read_conf(path=CONF):
    values = {}
    with contextlib.suppress(OSError):
        for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip()
    return values


def set_conf(key, value, path=CONF):
    path = Path(path)
    lines = []
    with contextlib.suppress(OSError):
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    pattern = re.compile(rf"^\s*{re.escape(key)}\s*=")
    lines = [line for line in lines if not pattern.match(line)] + [f"{key}={value}"]
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def batocera_value(key):
    value = ""
    with contextlib.suppress(OSError):
        for line in BATOCERA_CONF.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith(key + "="):
                value = line.split("=", 1)[1].strip()
    return value


def set_batocera_value(key, value):
    """batocera-settings-set when Batocera has it (it knows its own file best), else a careful edit."""
    tool = shutil.which("batocera-settings-set")
    if tool and BATOCERA_CONF == Path("/userdata/system/batocera.conf"):
        subprocess.run([tool, key, value], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        return
    lines = []
    with contextlib.suppress(OSError):
        lines = BATOCERA_CONF.read_text(encoding="utf-8", errors="replace").splitlines()
    lines = [line for line in lines if not line.startswith(key + "=")]
    if value != "":
        lines.append(f"{key}={value}")
    BATOCERA_CONF.parent.mkdir(parents=True, exist_ok=True)
    tmp = BATOCERA_CONF.with_name(BATOCERA_CONF.name + ".switch-tmp")
    tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.replace(tmp, BATOCERA_CONF)


# --------------------------------------------------------------------------- builds

def emulator_of(build):
    return next((name for name, cores in EMULATORS.items() if build in cores), "eden")


def normalize(build):
    build = (build or "").strip().lower().replace("-", "_")
    build = OLD_NAMES.get(build.replace("_", "-"), build)
    if build in EMULATORS and build not in BUILDS:
        build = EMULATORS[build][0]
    if build == "citron":
        build = "citron_neo"
    return build if build in BUILDS else ""


def update_state():
    with contextlib.suppress(OSError, ValueError):
        return json.loads(UPDATE_STATE.read_text(encoding="utf-8"))
    return {}


def executable(build):
    """The program to start for a build: its AppImage, or the program inside its unpacked folder."""
    image = EMULATOR_DIR / f"{build}.AppImage"
    if image.is_file():
        return image
    folder = EMULATOR_DIR / build
    if folder.is_dir():
        named = update_state().get("builds", {}).get(build, {}).get("program")
        if named and (folder / named).is_file():
            return folder / named
        for name in ("Ryujinx", "Ryujinx.sh", "nxemu", "AppRun"):
            for found in sorted(folder.rglob(name)):
                if found.is_file() and os.access(found, os.X_OK):
                    return found
    return None


def installed_builds():
    return [build for build in BUILDS if executable(build)]


def default_build():
    """The system's EMULATOR choice in ES, else the one picked in Switch Manager, else the first installed."""
    core, emulator = normalize(batocera_value(f"{SYSTEM}.core")), batocera_value(f"{SYSTEM}.emulator")
    if core:
        return core
    if emulator in EMULATORS:
        return EMULATORS[emulator][0]
    with contextlib.suppress(OSError):
        chosen = normalize(SELECTED.read_text())
        if chosen:
            return chosen
    installed = installed_builds()
    return installed[0] if installed else "eden"


def set_default_build(build):
    SELECTED.write_text(build + "\n", encoding="utf-8")
    set_batocera_value(f"{SYSTEM}.emulator", emulator_of(build))
    set_batocera_value(f"{SYSTEM}.core", build)


def build_channel(project):
    conf = read_conf(UPDATER_CONF)
    value = conf.get(f"channel_{project}", "").strip().lower()
    return value if value in CHANNELS.get(project, ()) else CHANNELS.get(project, ("",))[0]


def set_build_channels(channels):
    for project, value in channels.items():
        set_conf(f"channel_{project}", value, UPDATER_CONF)


def auto_update():
    return read_conf(UPDATER_CONF).get("auto_update", "0") == "1"


def external_content():
    return batocera_value(f"{SYSTEM}.{EXTERNAL_OPTION}") != "off"


def set_external_content(on):
    set_batocera_value(f"{SYSTEM}.{EXTERNAL_OPTION}", "" if on else "off")


# -------------------------------------------------------------------------- folders

def qt_config(build):
    return CONFIG_ROOT / YUZU_FOLDERS.get(build, "eden") / "qt-config.ini"


def yuzu_data(build):
    """The data folder (nand, keys, shader, load): the NAND folder set in the emulator's window counts."""
    return DATA_ROOT / YUZU_FOLDERS.get(build, "eden")


def ryujinx_root(build):
    return RYUJINX_ROOTS.get(build, CONFIG_ROOT / "Ryujinx")


def online_build(build):
    """Builds set up by Switch Manager > Online play rather than by the updater."""
    return build == "ryujinx_emuendo"


def configured_path(build, key, default):
    """A folder set in a yuzu-family emulator's window ([Data%20Storage] <key>=), else the default."""
    with contextlib.suppress(OSError):
        section = ""
        for line in qt_config(build).read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if line.startswith("["):
                section = line
            elif section == "[Data%20Storage]" and line.startswith(key + "="):
                value = line.split("=", 1)[1].strip().strip('"')
                if value.startswith("/"):
                    return Path(value.rstrip("/"))
    return default


def nand(build):
    return configured_path(build, "nand_directory", yuzu_data(build) / "nand")


def emulator_save_dir(build):
    family = FAMILY.get(build)
    if family == "yuzu":
        return nand(build) / "user/save"
    if family == "ryujinx":
        return ryujinx_root(build) / "bis/user/save"
    return None


# ---------------------------------------------------------------------------- saves

def merge_into(source, target, kept):
    """Moves everything in source into target. Where target already has a file of the same name, target's stays
    and source's goes to kept, so nothing is lost."""
    target.mkdir(parents=True, exist_ok=True)
    for item in sorted(source.iterdir()):
        destination = target / item.name
        if not destination.exists() and not destination.is_symlink():
            shutil.move(str(item), str(destination))
        elif item.is_dir() and not item.is_symlink() and destination.is_dir():
            merge_into(item, destination, kept / item.name)
        else:
            kept.mkdir(parents=True, exist_ok=True)
            shutil.move(str(item), str(kept / item.name))
    source.rmdir()


def emulator_mods_dir(build):
    """Where a build looks for mods: the yuzu family's load folder, the Ryujinx family's mods/contents."""
    family = FAMILY.get(build)
    if family == "yuzu":
        return configured_path(build, "load_directory", yuzu_data(build) / "load")
    if family == "ryujinx":
        return ryujinx_root(build) / "mods/contents"
    return None


def installed_from_bua():
    """Installed from BUA or SBUA (install.sh notes it): they update and uninstall the add-on, so Switch Manager's
    Update everything and Uninstall Switch are left out."""
    with contextlib.suppress(OSError):
        return (HOME / "installed-by").read_text().strip() == "bua"
    return False


def upper_case_mods():
    """The yuzu family looks for mods/<TITLE ID> in capitals; Ryujinx makes its folders in small letters. Folders
    in small letters are merged into the capital one, so every emulator sees every mod."""
    with contextlib.suppress(OSError):
        for folder in list(MODS.iterdir()):
            if (folder.is_dir() and not folder.is_symlink() and re.fullmatch(r"[0-9a-fA-F]{16}", folder.name)
                    and folder.name != folder.name.upper()):
                kept = SAVES / f"mods-kept-{time.strftime('%Y%m%d-%H%M%S')}" / folder.name
                merge_into(folder, MODS / folder.name.upper(), kept)


def link_mods(build):
    """Keeps a build's mods in /userdata/saves/switch/mods, shared by every emulator (they all read
    <title ID>/<mod name>/exefs|romfs|cheats). Mods already in the emulator are moved over first."""
    own = emulator_mods_dir(build)
    if own is None:
        return f"mods: {BUILDS.get(build, build)} keeps its own"
    MODS.mkdir(parents=True, exist_ok=True)
    upper_case_mods()
    if own.is_symlink():
        if own.resolve() == MODS.resolve():
            return f"mods: {MODS}"
        return f"mods: kept the emulator's own link {own} -> {os.readlink(own)}"
    if own.is_dir():
        kept = SAVES / f"mods-kept-{time.strftime('%Y%m%d-%H%M%S')}"
        merge_into(own, MODS, kept)
        note = f"mods: moved to {MODS}" + (f" (the emulator's copies of mods already there: {kept})"
                                           if kept.exists() else "")
    else:
        note = f"mods: {MODS}"
    own.parent.mkdir(parents=True, exist_ok=True)
    os.symlink(MODS, own)
    return note


def link_saves(build):
    """Keeps a build's saves in /userdata/saves/switch/<yuzu|ryujinx>: the emulator's own save folder becomes a
    link there (the yuzu family shares one folder, the Ryujinx family another, as each shares its save format).
    Saves already in the emulator are moved over first. Returns what was done, for the log."""
    own = emulator_save_dir(build)
    if own is None:
        return f"saves: {BUILDS.get(build, build)} keeps its own"
    family = SAVE_FAMILY[FAMILY[build]]
    target = SAVES / family
    target.mkdir(parents=True, exist_ok=True)
    if own.is_symlink():
        if own.resolve() == target.resolve():
            return f"saves: {target}"
        return f"saves: kept the emulator's own link {own} -> {os.readlink(own)}"
    if own.is_dir():
        kept = SAVES / f"{family}-kept-{time.strftime('%Y%m%d-%H%M%S')}"
        merge_into(own, target, kept)
        note = f"saves: moved to {target}" + (f" (the emulator's copies of saves already there: {kept})"
                                               if kept.exists() else "")
    else:
        note = f"saves: {target}"
    own.parent.mkdir(parents=True, exist_ok=True)
    os.symlink(target, own)
    return note


# --------------------------------------------------------------- /userdata/bios/switch

def bios_files(suffix):
    """Files in /userdata/bios/switch (any folder in it) ending in suffix, one per name."""
    found = {}
    if BIOS.is_dir():
        for path in sorted(BIOS.rglob(f"*{suffix}")):
            if path.is_file():
                found.setdefault(path.name, path)
    return list(found.values())


def _stamp(files):
    digest = hashlib.sha1()
    for path in files:
        with contextlib.suppress(OSError):
            info = path.stat()
            digest.update(f"{path.name}:{info.st_size}:{int(info.st_mtime)}".encode())
    return digest.hexdigest()


def _link_or_copy(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    with contextlib.suppress(OSError):
        target.unlink()
    try:
        os.link(source, target)
    except OSError:
        shutil.copy2(source, target)


def sync_bios(build):
    """Copies what is in /userdata/bios/switch into the build's own folders, where it looks for them. Files only
    go in when they changed; nothing is taken out of the emulator. Returns lines for the log."""
    family = FAMILY.get(build)
    if family not in ("yuzu", "ryujinx"):
        return []
    notes = []
    keys = bios_files(".keys")
    if keys:
        target = yuzu_data(build) / "keys" if family == "yuzu" else ryujinx_root(build) / "system"
        if target.is_symlink():
            notes.append(f"bios: {target} is a link of its own; left as it is")
        else:
            copied = 0
            for path in keys:
                destination = target / path.name
                if not destination.exists() or destination.stat().st_size != path.stat().st_size or \
                        destination.read_bytes() != path.read_bytes():
                    _link_or_copy(path, destination)
                    copied += 1
            if copied:
                notes.append(f"bios: {copied} file(s) -> {target}")
    ncas = bios_files(".nca")
    if ncas:
        if family == "yuzu":
            registered = nand(build) / "system/Contents/registered"
        else:
            registered = ryujinx_root(build) / "bis/system/Contents/registered"
        stamp_file = registered.parent / ".switch-bios-stamp"
        stamp = _stamp(ncas)
        current = ""
        with contextlib.suppress(OSError):
            current = stamp_file.read_text().strip()
        if registered.is_symlink():
            notes.append(f"bios: {registered} is a link of its own; left as it is")
        elif current != stamp:
            if registered.is_dir():
                shutil.rmtree(registered)
            registered.mkdir(parents=True, exist_ok=True)
            for path in ncas:
                # the Ryujinx family keeps each file as a folder holding "00"
                _link_or_copy(path, registered / path.name / "00" if family == "ryujinx" else registered / path.name)
            stamp_file.write_text(stamp + "\n")
            notes.append(f"bios: {len(ncas)} file(s) -> {registered}")
    return notes


def move_old_content():
    """Update and DLC files in /userdata/switch-content, where they were kept before, are moved to
    /userdata/updates_dlc/switch-content. Files whose name is already there go to a dated "kept" folder beside it.
    Returns a line saying what happened, or "" when there was nothing to move."""
    if not OLD_CONTENT.is_dir() or OLD_CONTENT.is_symlink() or OLD_CONTENT.resolve() == CONTENT.resolve():
        return ""
    with contextlib.suppress(OSError):
        (OLD_CONTENT / "_info.txt").unlink()
    if not any(OLD_CONTENT.iterdir()):
        OLD_CONTENT.rmdir()
        return ""
    kept = CONTENT.parent / f"switch-content-kept-{time.strftime('%Y%m%d-%H%M%S')}"
    merge_into(OLD_CONTENT, CONTENT, kept)
    if not any(p.is_file() for p in OLD_CONTENT.rglob("*")):
        shutil.rmtree(OLD_CONTENT, ignore_errors=True)
    return f"updates and DLC: moved from {OLD_CONTENT} to {CONTENT}" + (
        f" (files already there by name: {kept})" if kept.exists() else "")


def ryujinx_sdl(build, config=None):
    """"SDL3" or "SDL2": what this Ryujinx is made with. It names its controllers and sound after it."""
    folder = EMULATOR_DIR / build
    if folder.is_dir():
        if any(folder.rglob("*SDL3*")):
            return "SDL3"
        if any(folder.rglob("*SDL2*")):
            return "SDL2"
    return "SDL3" if (config or {}).get("audio_backend") == "SDL3" else "SDL2"


def ryujinx_own_config(build):
    """Ryujinx and Ryujinx (Emuendo) share one data folder but can be of different ages, and an older one throws
    away a newer one's Config.json. Each keeps its own: the other's is put aside (Config.<build>.json) and this
    one's put back when the build changes. Also names the sound and controllers for this build's SDL."""
    root = ryujinx_root(build)
    config, marker = root / "Config.json", root / "Config.build"
    last = ""
    with contextlib.suppress(OSError):
        last = marker.read_text().strip()
    if last != build and config.is_file():
        for other in [last] if last else [b for b in FAMILY if FAMILY[b] == "ryujinx" and b != build]:
            shutil.copy2(config, root / f"Config.{other}.json")
        own = root / f"Config.{build}.json"
        if last and own.is_file():
            shutil.copy2(own, config)
    if last != build:
        root.mkdir(parents=True, exist_ok=True)
        marker.write_text(build + "\n")
    try:
        data = json.loads(config.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return
    sdl, changed = ryujinx_sdl(build, data), False
    if data.get("audio_backend") in ("SDL2", "SDL3") and data["audio_backend"] != sdl:
        data["audio_backend"], changed = sdl, True
    for entry in data.get("input_config") or []:
        if str(entry.get("backend")).startswith("GamepadSDL") and entry["backend"] != f"Gamepad{sdl}":
            entry["backend"], changed = f"Gamepad{sdl}", True
    if changed:
        tmp = root / "Config.json.tmp"
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        os.replace(tmp, config)


def prepare(build):
    lines = []
    if FAMILY.get(build) == "ryujinx":
        with contextlib.suppress(OSError, shutil.Error):
            ryujinx_own_config(build)
    with contextlib.suppress(OSError, shutil.Error):
        moved = move_old_content()
        if moved:
            lines.append(moved)
    with contextlib.suppress(OSError, shutil.Error):
        lines += sync_bios(build)
    try:
        lines.append(link_saves(build))
    except OSError as error:
        lines.append(f"saves: could not link ({error}); saves stay in the emulator's folder")
    try:
        lines.append(link_mods(build))
    except OSError as error:
        lines.append(f"mods: could not link ({error}); mods stay in the emulator's folder")
    return lines


# ---------------------------------------------------------------- emulator icons

ICON_DIR = HOME / "icons"
# a picture of the emulator's own: the app icon its AppImage carries, or one in its unpacked folder
ICON_NAMES = re.compile(r"(?i)(eden|yuzu|suyu|sudachi|citron|ryujinx|nxemu|logo|icon)")


def _picture(path):
    """'png' or 'svg' when the file is one (by its contents), else ''."""
    try:
        with open(path, "rb") as file:
            head = file.read(512)
    except OSError:
        return ""
    if head.startswith(b"\x89PNG"):
        return "png"
    if b"<svg" in head or head.lstrip().startswith(b"<?xml"):
        return "svg"
    return ""


def _png_width(path):
    try:
        with open(path, "rb") as file:
            head = file.read(24)
        return int.from_bytes(head[16:20], "big")
    except (OSError, ValueError):
        return 0


def _best_picture(root):
    """The emulator's own icon in an unpacked AppImage or archive: .DirIcon first, then the biggest app icon."""
    dir_icon = root / ".DirIcon"
    with contextlib.suppress(OSError):
        target = dir_icon.resolve()
        kind = _picture(target)
        if kind == "svg" or (kind == "png" and _png_width(target) >= 64):
            return target
    found = []
    for path in root.rglob("*"):
        if path.suffix.lower() not in (".png", ".svg") or not path.is_file():
            continue
        relative = str(path.relative_to(root))
        if "/apps/" not in relative and "/" in relative.strip("/") and not ICON_NAMES.search(path.name):
            continue  # only app icons, pictures at the top, or ones named after the emulator
        kind = _picture(path)
        if kind == "png":
            found.append((_png_width(path), path))
        elif kind == "svg":
            found.append((10_000, path))  # scales to any size
    found = [item for item in found if item[0] >= 64]
    return max(found, key=lambda item: item[0])[1] if found else None


def _extract_appimage_icon(image, work):
    """Pulls .DirIcon (and what it points to), else the app icons, out of an AppImage without running it."""
    environment = {key: value for key, value in os.environ.items() if key != "APPIMAGE_EXTRACT_AND_RUN"}

    def extract(pattern):
        with contextlib.suppress(OSError, subprocess.SubprocessError):
            subprocess.run([str(image), "--appimage-extract", pattern], cwd=work, env=environment, timeout=90,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)

    root = work / "squashfs-root"
    extract(".DirIcon")
    dir_icon = root / ".DirIcon"
    if dir_icon.is_symlink():
        extract(os.readlink(dir_icon).lstrip("/"))
    if _best_picture(root) is None:
        extract("usr/share/icons/*")
        extract("*.png")
        extract("*.svg")
    return _best_picture(root)


def emulator_icon(build, refresh=False):
    """The emulator's own icon, kept in icons/<build>.png (or .svg); taken from the build again after an
    update. None when the build has none (the add-on's own picture is used then)."""
    program = executable(build)
    if program is None:
        return None
    image = EMULATOR_DIR / f"{build}.AppImage"
    source = image if image.is_file() else program
    stamp = ""
    with contextlib.suppress(OSError):
        stamp = f"{source}:{int(source.stat().st_mtime)}:{source.stat().st_size}"
    stamp_file = ICON_DIR / f"{build}.stamp"
    kept = [ICON_DIR / f"{build}.png", ICON_DIR / f"{build}.svg"]
    current = ""
    with contextlib.suppress(OSError):
        current = stamp_file.read_text().strip()
    if not refresh and current == stamp:
        return next((path for path in kept if path.is_file()), None)
    ICON_DIR.mkdir(parents=True, exist_ok=True)
    for path in kept:
        with contextlib.suppress(OSError):
            path.unlink()
    found = None
    with tempfile.TemporaryDirectory(prefix="switch-icon-", dir=str(ICON_DIR)) as work:
        if image.is_file():
            found = _extract_appimage_icon(image, Path(work))
        else:
            found = _best_picture(program.parent)
        if found is not None:
            kind = _picture(found)
            target = ICON_DIR / f"{build}.{kind}"
            shutil.copyfile(found, target)
            found = target
    stamp_file.write_text(stamp + "\n")
    return found


# ------------------------------------------------------------------------ the games

GAME_SUFFIXES = (".nsp", ".xci", ".nsz", ".xcz", ".nro", ".nca")


def all_games():
    if not ROMS.is_dir():
        return []
    games = []
    for path in ROMS.iterdir():
        if path.suffix.lower() in GAME_SUFFIXES and path.is_file() and not path.name.startswith("."):
            games.append(path)
    return sorted(games)


CONTENT_SUFFIXES = (".nsp", ".nsz", ".xci", ".xcz")
UPDATE_TAG = re.compile(r"[\[(](upd|update)[\])]", re.I)
DLC_TAG = re.compile(r"[\[(](dlc|addon|add-on)[\])]", re.I)


def content_kind(name):
    """'update', 'dlc' or '' for a file name: by the title ID in it (a game's ends in 000, an update's in 800, DLC's
    in anything else), else by an [UPD] or [DLC] tag."""
    tid = re.search(r"\b(01[0-9A-Fa-f]{14})\b", name)
    if tid:
        ending = tid.group(1)[-3:]
        return "" if ending == "000" else "update" if ending == "800" else "dlc"
    return "update" if UPDATE_TAG.search(name) else "dlc" if DLC_TAG.search(name) else ""


def content_in_games():
    """Update and DLC files in the games folder."""
    found = []
    if not ROMS.is_dir():
        return found
    for root, folders, files in os.walk(ROMS):
        folders[:] = [f for f in folders if not f.startswith(".") and f.strip() != "Switch Apps"]
        for name in files:
            if name.startswith(".") or Path(name).suffix.lower() not in CONTENT_SUFFIXES:
                continue
            if content_kind(name):
                found.append(Path(root) / name)
    return sorted(found)


def move_content(files=None):
    """Moves update and DLC files from the games folder into /userdata/updates_dlc/switch-content/updates and /dlc, keeping
    their subfolders. A file whose name is already there is left where it was. Returns (moved, left)."""
    moved, left = [], []
    for path in content_in_games() if files is None else files:
        target = CONTENT_FOLDERS[content_kind(path.name)] / path.relative_to(ROMS)
        if target.exists():
            left.append(path)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            shutil.move(str(path), str(target))
        except OSError:
            left.append(path)
            continue
        moved.append(target)
        with contextlib.suppress(OSError):
            folder = path.parent
            while folder != ROMS and not any(folder.iterdir()):
                folder.rmdir()
                folder = folder.parent
    return moved, left


def title_id(path):
    found = re.search(r"\[(0100[0-9A-Fa-f]{12})\]", path.name)
    return found.group(1).lower() if found else ""


# -------------------------------------------------------------------- shader caches

def folder_size(path):
    total = 0
    for root, _, files in os.walk(path):
        for name in files:
            with contextlib.suppress(OSError):
                total += (Path(root) / name).lstat().st_size
    return total


def shader_caches():
    """Every emulator's shader cache: {(emulator, title ID): [paths]}. Title ID "" is shared by all games."""
    found = {}
    for folder in sorted(set(YUZU_FOLDERS.values())):
        name = next(BUILDS[b] for b, f in YUZU_FOLDERS.items() if f == folder).split(" ")[0]
        # newer Eden builds keep them in cache/shader inside the data folder; older ones in shader
        for base in (DATA_ROOT / folder / "shader", DATA_ROOT / folder / "cache/shader", CACHE_ROOT / folder / "shader"):
            if not base.is_dir():
                continue
            for item in base.iterdir():
                key = item.name.lower() if item.is_dir() and re.fullmatch(r"[0-9a-fA-F]{16}", item.name) else ""
                found.setdefault((name, key), []).append(item)
    for build, root in RYUJINX_ROOTS.items():
        games = root / "games"
        if not games.is_dir():
            continue
        for game in games.iterdir():
            cache = game / "cache"
            if cache.is_dir() and re.fullmatch(r"[0-9a-fA-F]{16}", game.name):
                found.setdefault((BUILDS[build], game.name.lower()), []).append(cache)
    return found


def clear_shader_caches(chosen, driver=False, report=None):
    """chosen: [(emulator, title ID)]. Returns the bytes freed."""
    report = report or Report()
    caches = shader_caches()
    wanted = [key for key in chosen if key in caches]
    steps = len(wanted) + (1 if driver else 0)
    freed = 0
    for number, key in enumerate(wanted):
        report.percent(100 * number / max(1, steps))
        report.message(f"Deleting {key[0]} {'shared files' if key[1] == '' else key[1].upper()}")
        for path in caches[key]:
            freed += folder_size(path) if path.is_dir() else path.lstat().st_size
            if path.is_dir() and not path.is_symlink():
                shutil.rmtree(path, ignore_errors=True)
            else:
                with contextlib.suppress(OSError):
                    path.unlink()
    if driver:
        report.message("Deleting the graphics driver's caches")
        for name in DRIVER_CACHES:
            path = CACHE_ROOT / name
            if path.is_dir():
                freed += folder_size(path)
                shutil.rmtree(path, ignore_errors=True)
    return freed


# ------------------------------------------------------------------- batocera.conf

def migrate_conf():
    """Other Switch add-ons named their emulators differently (eden-emu, ryujinx-emu...). Their choices in
    batocera.conf become ours, so a game keeps the emulator it had. Returns how many lines changed."""
    try:
        lines = BATOCERA_CONF.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return 0
    import switch_values
    pattern = re.compile(r'^(switch(?:\[".*"\])?)\.(emulator|core)=(.*)$')
    choice = re.compile(r'^(switch(?:\[".*"\])?)\.(yuzu_\w+)=(\d+)$')
    changed, out = 0, []
    for line in lines:
        match = pattern.match(line)
        if match:
            prefix, key, value = match.groups()
            build = normalize(value)
            if value.strip() in OLD_NAMES and build:
                new = emulator_of(build) if key == "emulator" else build
                line = f"{prefix}.{key}={new}"
                changed += 1
        # choices kept as numbers before, now by name (switch_values.py)
        match = choice.match(line)
        if match:
            prefix, option, value = match.groups()
            name = switch_values.named(option, value)
            if name != value:
                line = f"{prefix}.{option}={name}"
                changed += 1
        out.append(line)
    if changed:
        shutil.copy2(BATOCERA_CONF, BATOCERA_CONF.with_name(BATOCERA_CONF.name + ".switch-bak"))
        tmp = BATOCERA_CONF.with_name(BATOCERA_CONF.name + ".switch-tmp")
        tmp.write_text("\n".join(out) + "\n", encoding="utf-8")
        os.replace(tmp, BATOCERA_CONF)
    return changed


# ------------------------------------------------------------- Switch Apps artwork
APP_ART = HOME / "assets/apps"
APP_DESCRIPTIONS = {
    "eden": "Opens Eden's window: settings, controllers, updates and DLC. Asks for Stable, PGO or Nightly.",
    "ryujinx": "Opens Ryujinx's window. Asks for the regular build or Ryujinx (Emuendo) for online play.",
    "citron": "Opens Citron Neo's window: settings, controllers, updates and DLC.",
    "nxemu": "Opens NxEmu's window and its settings.",
    "sudachi": "Opens Sudachi's window: settings, controllers, updates and DLC.",
    "suyu": "Opens Suyu's window: settings, controllers, updates and DLC.",
    "yuzu": "Opens Yuzu's window. Asks for mainline or Early Access.",
    "home": "Starts the default emulator on its home screen instead of its game list (an Eden build; the default one when it is Eden).",
    "manager": "Switch Manager: updates, optional emulators, online play, game patches, settings and uninstall.",
}


def es_apps_gamelist():
    """Gives the Switch Apps entries (switch-shortcuts.sh) their artwork and descriptions in the Switch list's
    gamelist.xml: only lines for ./Switch Apps/ are added, changed or removed. Returns True when it changed."""
    import xml.etree.ElementTree as ET
    folder = ROMS / "Switch Apps"
    gamelist = ROMS / "gamelist.xml"
    try:
        tree = ET.parse(gamelist) if gamelist.is_file() else ET.ElementTree(ET.Element("gameList"))
    except (ET.ParseError, OSError):
        return False  # a gamelist this can't read is left alone
    root = tree.getroot()
    before = ET.tostring(root)
    wanted = {}
    for entry in sorted(folder.glob("*.switchapp")) if folder.is_dir() else []:
        with contextlib.suppress(OSError, IndexError):
            ident = entry.read_text(encoding="utf-8", errors="replace").split()[0].strip().lower()
            wanted[f"./Switch Apps/{entry.name}"] = (entry.stem, ident)
    for node in list(root):
        path = (node.findtext("path") or "").strip()
        if node.tag == "game" and path.startswith("./Switch Apps/") and path not in wanted:
            root.remove(node)
    by_path = {(node.findtext("path") or "").strip(): node for node in root if node.tag == "game"}
    for path, (name, ident) in wanted.items():
        node = by_path.get(path)
        if node is None:
            node = ET.SubElement(root, "game")
        fields = {"path": path, "name": name, "desc": APP_DESCRIPTIONS.get(ident, ""), "developer": "Switch for Batocera",
                  "genre": "Application"}
        for kind, field in (("box", "image"), ("box", "thumbnail"), ("logo", "marquee")):
            art = APP_ART / f"{ident}-{kind}.png"
            if art.is_file():
                fields[field] = str(art)
        for key, value in fields.items():
            child = node.find(key)
            if child is None:
                child = ET.SubElement(node, key)
            child.text = value
    folder_node = next((n for n in root if n.tag == "folder" and (n.findtext("path") or "").strip() == "./Switch Apps"), None)
    if wanted:
        if folder_node is None:
            folder_node = ET.SubElement(root, "folder")
        # the leading space sorts the folder above the games
        for key, value in (("path", "./Switch Apps"), ("name", " Switch Apps"),
                           ("desc", "The emulators' windows, the home menu and Switch Manager."),
                           ("image", str(APP_ART / "manager-box.png"))):
            child = folder_node.find(key)
            if child is None:
                child = ET.SubElement(folder_node, key)
            child.text = value
    elif folder_node is not None:
        root.remove(folder_node)
    if ET.tostring(root) == before:
        return False
    backup = gamelist.with_name("gamelist.xml.switch-bak")
    if gamelist.is_file() and not backup.exists():
        shutil.copy2(gamelist, backup)
    ET.indent(tree, space="\t")
    tmp = gamelist.with_name("gamelist.xml.switch-tmp")
    tree.write(tmp, encoding="utf-8", xml_declaration=True)
    os.replace(tmp, gamelist)
    with contextlib.suppress(Exception):  # EmulationStation reloads its lists, when it is running
        import urllib.request
        urllib.request.urlopen("http://127.0.0.1:1234/reloadgames", timeout=3).read()
    return True


# ------------------------------------------------------------------ theme artwork
THEME_ART = HOME / "theme-art"  # the pictures made for each theme; the themes link to them


def theme_folders():
    """{folder: name} for the themes in /userdata (Batocera's own themes already have Switch artwork)."""
    found = {}
    for parent in (USERDATA / "themes", SYSTEM_HOME / "configs/emulationstation/themes"):
        if parent.is_dir():
            for theme in sorted(parent.iterdir()):
                if theme.is_dir() and not theme.name.startswith("."):
                    found[theme.resolve()] = theme.name
    return found


def add_theme_art(report=None):
    """Adds Batocera's Switch artwork to every theme in /userdata that has art for other Nintendo consoles
    (Wii U, Wii, GameCube, N64) and none for the Switch. Returns {theme: files added}."""
    import switch_themes
    art, results = switch_themes.Art(HOME), {}
    themes = theme_folders()
    for number, (theme, name) in enumerate(themes.items()):
        if report:
            report.check()
            report.percent(100 * number / max(1, len(themes)))
            report.message(f"Adding Switch artwork to {name}")
        try:
            results[name] = switch_themes.install(theme, art, THEME_ART / name)
        except (OSError, ValueError) as error:
            print(f"{name}: {error}", file=sys.stderr)
    return results


def remove_theme_art():
    """Takes away every picture add_theme_art added."""
    import switch_themes
    removed = 0
    for theme, name in theme_folders().items():
        with contextlib.suppress(OSError, ValueError):
            switch_themes.uninstall(theme, THEME_ART / name)
            removed += 1
    shutil.rmtree(THEME_ART, ignore_errors=True)
    return removed


def reload_es():
    with contextlib.suppress(Exception):
        import urllib.request
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        opener.open("http://127.0.0.1:1234/reloadgames", timeout=3).read()


# ----------------------------------------------------------------------------- main

def main(arguments):
    command = arguments[0] if arguments else ""
    rest = arguments[1:]
    if command == "installed":
        print("\n".join(installed_builds()))
        return 0
    if command == "default":
        print(default_build())
        return 0
    if command == "executable" and rest:
        path = executable(normalize(rest[0]))
        if path:
            print(path)
            return 0
        return 1
    if command == "family" and rest:
        print(FAMILY.get(normalize(rest[0]), ""))
        return 0
    if command == "qt-config" and rest:
        print(qt_config(normalize(rest[0])))
        return 0
    if command == "ryujinx-root" and rest:
        print(ryujinx_root(normalize(rest[0])))
        return 0
    if command == "prepare" and rest:
        for line in prepare(normalize(rest[0])):
            print(line)
        return 0
    if command == "link-saves":
        for build in [normalize(b) for b in rest] or installed_builds():
            if build:
                with contextlib.suppress(OSError):
                    print(link_saves(build))
                with contextlib.suppress(OSError):
                    print(link_mods(build))
        return 0
    if command == "icon" and rest:
        found = emulator_icon(normalize(rest[0]), refresh="--refresh" in rest)
        if found:
            print(found)
            return 0
        return 1
    if command == "theme-art":
        if "--remove" in rest:
            remove_theme_art()
            print("Switch artwork taken out of the themes")
        else:
            for name, count in add_theme_art().items():
                print(f"{name}: {count} file(s) added")
        reload_es()
        return 0
    if command == "es-apps":
        print("changed" if es_apps_gamelist() else "unchanged")
        return 0
    if command == "move-old-content":
        print(move_old_content() or "nothing to move")
        return 0
    if command == "move-content":
        if "--list" in rest:
            for path in content_in_games():
                print(path)
            return 0
        moved, left = move_content()
        print(f"{len(moved)} update and DLC file(s) moved to {CONTENT}/updates and /dlc"
              + (f"; {len(left)} left in the games folder (a file of that name is already there)" if left else ""))
        if moved:
            reload_es()
        return 0
    if command == "migrate-conf":
        print(f"{migrate_conf()} emulator choices updated")
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
