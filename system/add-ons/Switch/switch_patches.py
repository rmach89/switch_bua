#!/usr/bin/env python3
# Switch for Batocera: Game patches (60 FPS, resolution, ultrawide and graphics fixes) for every emulator.
# Patches are downloaded when chosen, straight from the community collections below; nothing is kept in this
# add-on. They go into /userdata/saves/switch/mods/<TITLE ID>/<patch>/, which every emulator reads (switch.py
# link_mods).
#
# How the collections are read is adapted from SX Mod Manager by schwatter
# (https://github.com/schwatter/sx-mod-manager), MIT License, Copyright (c) 2026 schwatter.
# SPDX-License-Identifier: GPL-2.0-or-later
"""switch_patches.py games [--all]          games with patches: title ID, installed count, patch count, name
switch_patches.py list <title ID>          a game's patches: id, installed (yes/no), source, name
switch_patches.py install <patch id> ...   download and install patches
switch_patches.py remove <patch id> ...    remove patches
switch_patches.py refresh                  read the collections again (they are kept for a day)"""

from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import switch  # noqa: E402

# (repository, branch, name shown as the source)
COLLECTIONS = [
    ("StevensND/switch-port-mods", "main", "StevensND"),
    ("StevensND/ue4-emuswitch-60fps", "main", "StevensND UE4"),
    ("Kenji-NX/switch-pchtxt-mods", "main", "Kenji-NX"),
    ("Fl4sh9174/Switch-Ultrawide-Mods", "main", "Fl4sh9174 Ultrawide"),
    ("theboy181/switch-ptchtxt-mods", "main", "theboy181"),
    ("Wollnashorn/switch-mods", "master", "Wollnashorn"),
]
# keeps every patch twice, as files and as a zip: the zips are left out
ZIP_COPIES = {"Wollnashorn/switch-mods"}
# yuzu's mod archive lists its patches in a table in its README, by game name
YUZU_ARCHIVE = ("yuzu-mirror/yuzu-mod-archive", "main", "yuzu archive")
WAYBACK = "https://web.archive.org/web/2021id_/"
AGENT = "Switch-for-Batocera (+https://github.com/rmach89/switch_bua)"

TID = re.compile(r"(01[0-9A-Fa-f]{14})")
ARCHIVES = (".zip", ".rar", ".7z")
SKIP = (".md", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".yml", ".yaml", ".gitattributes", ".txt.bak")
PARTS = {"exefs", "romfs", "cheats"}
CONSOLE_ONLY = re.compile(r"only for switch|switch users|not emulat|real hardware|for switch\)", re.I)
NOISE = {"zip folder", "mods", "..."}
SECTION = re.compile(r"^### (.+?)\s*$(.*?)(?=^#)", re.M | re.S)
ROW = re.compile(r"\[(.+?)\]\((https?://[^)\s]+)\)\s*\|\s*(.*?)\s*\|\s*(.*?)\s*\|")

CACHE = switch.HOME / "patches"
INSTALLED = switch.HOME / "patches-installed.json"
DAY = 24 * 3600


# ------------------------------------------------------------------------- downloads

def fetch(url, timeout=60):
    request = urllib.request.Request(url, headers={"User-Agent": AGENT, "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def download(url, target, report=None):
    request = urllib.request.Request(url, headers={"User-Agent": AGENT})
    with urllib.request.urlopen(request, timeout=60) as response, open(target, "wb") as out:
        total, done = int(response.headers.get("Content-Length") or 0), 0
        while chunk := response.read(262144):
            out.write(chunk)
            done += len(chunk)
            if report and total:
                report.percent(done * 100 / total)
                report.check()


def cached(name, url, refresh):
    """A collection's listing, kept for a day; an old copy when GitHub cannot be reached."""
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / name
    if path.exists() and not refresh and time.time() - path.stat().st_mtime < DAY:
        return path.read_bytes()
    try:
        data = fetch(url)
    except OSError:
        if path.exists():
            return path.read_bytes()
        raise
    path.write_bytes(data)
    return data


# ------------------------------------------------------------------------- the index

def clean(text):
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", text).strip(" .")[:80] or "patch"


def parse_collection(repository, branch, source, paths):
    """[patch] from a repository's file list. A patch is a folder under .../<[TITLE ID]>/... holding .pchtxt or
    .ips files, exefs, romfs or cheats folders, or one archive."""
    patches, names = {}, {}

    def add(tid, parts, kind, path, inside=None):
        parts = [p for p in parts if p.lower() not in NOISE] or ["Patch"]
        name = " - ".join(parts[-3:])
        patch = patches.setdefault((tid, name), {"id": f"{repository}:{tid}:{name}", "tid": tid, "name": name,
                                                  "source": source, "repo": repository, "branch": branch,
                                                  "kind": kind, "files": []})
        patch["files"].append([path, inside])

    for path in paths:
        parts = path.split("/")
        if parts[0].startswith(".") or path.lower().endswith(SKIP) or CONSOLE_ONLY.search(path):
            continue
        at = next((i for i, part in enumerate(parts) if TID.search(part)), None)
        if at is None:
            continue
        tid = TID.search(parts[at]).group(1).upper()
        title = re.sub(r"\s*\[?01[0-9A-Fa-f]{14}\]?\s*", " ", parts[at]).strip(" -_") or (parts[at - 1] if at else "")
        if title:
            names.setdefault(tid, title)
        rest = parts[at + 1:]
        if not rest:
            if path.lower().endswith(ARCHIVES):
                add(tid, ["Pack"], "archive", path)
            continue
        file, folders = rest[-1], rest[:-1]
        if file.lower().endswith(ARCHIVES):
            add(tid, folders + [file.rsplit(".", 1)[0]], "archive", path)
            continue
        part = next((i for i, folder in enumerate(folders) if folder.lower() in PARTS), None)
        if part is not None:
            add(tid, folders[:part], "files", path, "/".join([folders[part].lower(), *folders[part + 1:], file]))
        elif file.lower().endswith((".pchtxt", ".ips")):
            add(tid, folders, "files", path, "exefs/" + file)
    found = list(patches.values())
    for patch in found:
        if patch["kind"] == "archive":
            del patch["files"][1:]
    if repository in ZIP_COPIES:
        with_files = {p["tid"] for p in found if p["kind"] == "files"}
        found = [p for p in found if not (p["kind"] == "archive" and p["tid"] in with_files)]
    return found, names


def simple(name):
    name = re.sub(r"[™®©]", "", name)
    name = re.sub(r"\(.*?\)", "", name)
    return re.sub(r"[^a-z0-9]", "", name.lower())


def name_variants(game):
    """'Pokemon Sword/Shield (romFS)' -> ['Pokemon Sword', 'Pokemon Shield']"""
    game = re.sub(r"\(.*?\)", "", game).strip()
    parts = [p.strip() for p in game.split("/")]
    if len(parts) == 1:
        return parts
    prefix = parts[0].rsplit(" ", 1)[0]
    return [parts[0]] + [f"{prefix} {p}" for p in parts[1:]]


def parse_yuzu_archive(text, names):
    """The yuzu archive names games, not title IDs: matched to the names known from the other collections and
    from this computer's games."""
    repository, branch, source = YUZU_ARCHIVE
    by_name = {}
    for tid, name in names.items():
        by_name.setdefault(simple(name), set()).add(tid)
    found = []
    for game, body in SECTION.findall(text + "\n#"):
        tids = sorted({t for variant in name_variants(game) for t in by_name.get(simple(variant), ())})
        for title, url, _, versions in ROW.findall(body):
            path = urllib.parse.urlparse(url).path
            if not path.lower().endswith(ARCHIVES):
                continue
            title = re.sub(r"[*_`]", "", title).strip()
            version = " ".join(re.findall(r"`([^`]+)`", versions))
            for tid in tids:
                found.append({"id": f"{repository}:{tid}:{title}", "tid": tid,
                              "name": title + (f" ({version})" if version and version != "Any" else ""),
                              "source": source, "repo": repository, "branch": branch, "kind": "archive",
                              "files": [[urllib.parse.unquote(path), None]], "url": url})
    return found


def load_index(refresh=False, report=None):
    """({title ID: [patch]}, {title ID: name}, [problems])"""
    index, names, problems = {}, {}, []
    steps = len(COLLECTIONS) + 1
    for step, (repository, branch, source) in enumerate(COLLECTIONS):
        if report:
            report.message(f"Reading {source}")
            report.percent(step * 100 / steps)
            report.check()
        try:
            data = cached(repository.replace("/", "_") + ".json",
                          f"https://api.github.com/repos/{repository}/git/trees/{branch}?recursive=1", refresh)
            paths = [e["path"] for e in json.loads(data).get("tree", []) if e.get("type") == "blob"]
            found, found_names = parse_collection(repository, branch, source, paths)
        except (OSError, ValueError) as error:
            problems.append(f"{source}: {error}")
            continue
        for patch in found:
            index.setdefault(patch["tid"], []).append(patch)
        for tid, name in found_names.items():
            names.setdefault(tid, name)
    for tid, name in local_games().items():
        names[tid] = name or names.get(tid, "")
    if report:
        report.message(f"Reading the {YUZU_ARCHIVE[2]}")
        report.percent(len(COLLECTIONS) * 100 / steps)
    try:
        text = cached("yuzu-archive-README.md",
                      f"https://raw.githubusercontent.com/{YUZU_ARCHIVE[0]}/{YUZU_ARCHIVE[1]}/README.md",
                      refresh).decode("utf-8", "replace")
        for patch in parse_yuzu_archive(text, names):
            index.setdefault(patch["tid"], []).append(patch)
    except OSError as error:
        problems.append(f"{YUZU_ARCHIVE[2]}: {error}")
    can_unpack = unpacker_for(".rar") is not None, unpacker_for(".7z") is not None
    for tid, patches in list(index.items()):
        patches = [p for p in patches if usable(p, can_unpack)]
        seen, unique = set(), []
        for patch in sorted(patches, key=lambda p: (p["source"].lower(), p["name"].lower())):
            if patch["id"] not in seen:
                seen.add(patch["id"])
                unique.append(patch)
        if unique:
            index[tid] = unique
        else:
            del index[tid]
    return index, names, problems


def usable(patch, can_unpack):
    """Leaves out archives this computer has nothing to unpack with."""
    if patch["kind"] != "archive":
        return True
    suffix = Path(patch["files"][0][0]).suffix.lower()
    return suffix == ".zip" or (suffix == ".rar" and can_unpack[0]) or (suffix == ".7z" and can_unpack[1])


# ------------------------------------------------------------------- this computer's games

def local_games():
    """{TITLE ID: name} of the games found on this computer, without opening the game files: the [title ID] in a
    game's file name, the game lists the yuzu-family emulators keep, and Ryujinx's per-game folders."""
    games = {}
    for place in (switch.ROMS, switch.CONTENT):
        if not place.is_dir():
            continue
        for root, folders, files in os.walk(place):
            folders[:] = [f for f in folders if not f.startswith(".") and f.strip() != "Switch Apps"]
            for file in files:
                found = TID.search(file)
                if found and Path(file).suffix.lower() in switch.GAME_SUFFIXES and found.group(1)[-3:] in ("000", "800"):
                    name = re.sub(r"\s*[\[(].*", "", Path(file).stem).strip()
                    games.setdefault(base_game(found.group(1)), name)
    for folder in sorted(set(switch.YUZU_FOLDERS.values())):
        for cache in (switch.DATA_ROOT / folder / "cache/game_list", switch.CACHE_ROOT / folder / "game_list"):
            with contextlib.suppress(OSError):
                for item in cache.glob("*.appname.txt"):
                    found = TID.fullmatch(item.name.split(".")[0])
                    if found:
                        with contextlib.suppress(OSError):
                            name = item.read_text(encoding="utf-8", errors="replace").strip()
                            if name or base_game(found.group(1)) not in games:
                                games[base_game(found.group(1))] = name
    for root in set(switch.RYUJINX_ROOTS.values()):
        with contextlib.suppress(OSError):
            for game in (root / "games").iterdir():
                if TID.fullmatch(game.name):
                    name = ""
                    with contextlib.suppress(OSError, ValueError, AttributeError):
                        name = json.loads((game / "gui/metadata.json").read_text()).get("title", "") or ""
                    if name or base_game(game.name) not in games:
                        games[base_game(game.name)] = name
    return games


def base_game(tid):
    """A game's own title ID from that of its update (…800) or add-on content."""
    tid = tid.upper()
    if tid.endswith("800"):
        return tid[:-3] + "000"
    return tid


# ---------------------------------------------------------------------------- install

def read_installed():
    try:
        return json.loads(INSTALLED.read_text())
    except (OSError, ValueError):
        return {}


def write_installed(data):
    INSTALLED.parent.mkdir(parents=True, exist_ok=True)
    INSTALLED.write_text(json.dumps(data, indent=1, ensure_ascii=False))


def is_installed(patch, installed=None):
    entry = (installed if installed is not None else read_installed()).get(patch["id"])
    return bool(entry) and any(Path(p).exists() for p in entry.get("folders", []))


def folder_for(patch, part=""):
    name = f"{patch['name']}{' - ' + part if part else ''} [{patch['source']}]"
    return switch.MODS / patch["tid"] / clean(name)


def raw_url(patch, path):
    if patch.get("url"):
        return patch["url"]
    return f"https://raw.githubusercontent.com/{patch['repo']}/{patch['branch']}/{urllib.parse.quote(path)}"


def fetch_file(patch, path, target, report=None):
    """Downloads a patch file; a dead outside link is fetched from the Wayback Machine."""
    url = raw_url(patch, path)
    try:
        download(url, target, report)
    except OSError as error:
        if not patch.get("url"):
            raise switch.AddonError(f"Could not download {Path(path).name}: {error}") from None
        try:
            download(WAYBACK + url, target, report)
        except OSError as second:
            raise switch.AddonError(f"Could not download {Path(path).name} ({error}), and the Wayback Machine "
                                    f"has no copy ({second}).") from None
    if target.suffix.lower() == ".zip" and not zipfile.is_zipfile(target):
        raise switch.AddonError(f"{Path(path).name} is not a zip file: the link has probably gone.")


def unpacker_for(suffix):
    tools = {".rar": ("unrar", "7z", "7za", "bsdtar"), ".7z": ("7z", "7za", "7zr", "bsdtar")}.get(suffix, ())
    return next((tool for tool in tools if shutil.which(tool)), None)


def unpack(archive, target):
    target.mkdir(parents=True, exist_ok=True)
    if zipfile.is_zipfile(archive):
        with zipfile.ZipFile(archive) as z:
            for member in z.infolist():
                if not (target / member.filename).resolve().is_relative_to(target.resolve()):
                    raise switch.AddonError(f"{archive.name} holds an unsafe path: {member.filename}")
            z.extractall(target)
        return
    tool = unpacker_for(archive.suffix.lower())
    commands = {"unrar": ["unrar", "x", "-o+", "-inul", str(archive), f"{target}/"],
                "bsdtar": ["bsdtar", "-xf", str(archive), "-C", str(target)]}
    command = commands.get(tool, [tool, "x", "-y", f"-o{target}", str(archive)]) if tool else None
    if not command or subprocess.run(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode:
        raise switch.AddonError(f"Could not unpack {archive.name}.")
    for path in target.rglob("*"):
        if path.is_symlink() or not path.resolve().is_relative_to(target.resolve()):
            raise switch.AddonError(f"{archive.name} holds an unsafe path: {path.name}")


def patch_roots(folder):
    """The folders in an unpacked archive that are patches (hold exefs, romfs or cheats, or .pchtxt files)."""
    roots = []
    for root, folders, files in os.walk(folder):
        if any(f.lower() in PARTS for f in folders):
            roots.append(Path(root))
            folders[:] = []
    if not roots and any(p.suffix.lower() in (".pchtxt", ".ips") for p in folder.rglob("*")):
        roots.append(folder)
    return sorted(roots)


def copy_patch(source, target):
    """Copies one patch folder into target, as exefs, romfs and cheats; loose .pchtxt and .ips go to exefs."""
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)
    for child in source.iterdir():
        if child.is_dir() and child.name.lower() in PARTS:
            shutil.copytree(child, target / child.name.lower(), symlinks=False)
        elif child.is_file() and child.suffix.lower() in (".pchtxt", ".ips"):
            (target / "exefs").mkdir(exist_ok=True)
            shutil.copy2(child, target / "exefs" / child.name)
    if not any(target.iterdir()):
        for loose in source.rglob("*"):
            if loose.is_file() and loose.suffix.lower() in (".pchtxt", ".ips"):
                (target / "exefs").mkdir(exist_ok=True)
                shutil.copy2(loose, target / "exefs" / loose.name)


def unpack_patch(patch, work, report=None):
    """Downloads an archive patch into work. Returns [(part name, folder)]: more than one when the archive holds
    several patches (60 FPS and 120 FPS, say), so they can be chosen one by one."""
    path = patch["files"][0][0]
    archive = work / clean(Path(path).name)
    fetch_file(patch, path, archive, report)
    unpacked = work / "unpacked"
    unpack(archive, unpacked)
    roots = patch_roots(unpacked)
    if not roots:
        raise switch.AddonError(f"{Path(path).name} holds no patch this add-on knows how to install.")
    if len(roots) == 1:
        return [("", roots[0])]
    named = []
    for root in roots:
        label = " - ".join(root.relative_to(unpacked).parts[-2:]) or "Patch"
        named.append((re.sub(r"^\[(.*)\]$", r"\1", label), root))
    return named


def install(patch, parts=None, work=None, report=None):
    """Installs a patch. For archives holding several patches, parts names the ones wanted (all when None);
    work is a folder unpack_patch already filled."""
    switch.MODS.mkdir(parents=True, exist_ok=True)
    installed = read_installed()
    for old in installed.get(patch["id"], {}).get("folders", []):
        shutil.rmtree(old, ignore_errors=True)
    folders = []
    with tempfile.TemporaryDirectory(prefix="switch-patch-") as temporary:
        temporary = Path(temporary)
        if patch["kind"] == "files":
            stage = temporary / "patch"
            for number, (path, inside) in enumerate(patch["files"]):
                if report:
                    report.message(f"Downloading {patch['name']} ({number + 1} of {len(patch['files'])})")
                target = stage / inside
                target.parent.mkdir(parents=True, exist_ok=True)
                fetch_file(patch, path, target)
                if report:
                    report.percent((number + 1) * 100 / len(patch["files"]))
                    report.check()
            folder = folder_for(patch)
            copy_patch(stage, folder)
            folders.append(str(folder))
        else:
            for part, root in (unpack_patch(patch, temporary, report) if work is None else work):
                if parts is None or part in parts:
                    folder = folder_for(patch, part)
                    copy_patch(root, folder)
                    folders.append(str(folder))
    installed[patch["id"]] = {"tid": patch["tid"], "name": patch["name"], "source": patch["source"],
                              "folders": folders, "date": time.strftime("%Y-%m-%d")}
    write_installed(installed)
    return folders


def remove(patch_id):
    installed = read_installed()
    entry = installed.pop(patch_id, None)
    if entry is None:
        return False
    for folder in entry.get("folders", []):
        shutil.rmtree(folder, ignore_errors=True)
        with contextlib.suppress(OSError):
            Path(folder).parent.rmdir()
    write_installed(installed)
    return True


def remove_all():
    for patch_id in list(read_installed()):
        remove(patch_id)
    with contextlib.suppress(OSError):
        INSTALLED.unlink()
    shutil.rmtree(CACHE, ignore_errors=True)


def installed_for(tid):
    return {k: v for k, v in read_installed().items() if v.get("tid") == tid.upper()}


# --------------------------------------------------------------------------- command line

def main(arguments):
    command, rest = (arguments[0], arguments[1:]) if arguments else ("", [])
    if command == "refresh":
        _, _, problems = load_index(refresh=True)
        print("\n".join(problems) or "ok")
        return 0
    if command in ("games", "list", "install"):
        index, names, problems = load_index()
        for problem in problems:
            print(f"# {problem}", file=sys.stderr)
        installed = read_installed()
        if command == "games":
            local = local_games()
            for tid in sorted(index, key=lambda t: names.get(t, t).lower()):
                if "--all" in rest or tid in local:
                    count = sum(is_installed(p, installed) for p in index[tid])
                    print(f"{tid}\t{count}\t{len(index[tid])}\t{names.get(tid, '')}")
            return 0
        if command == "list" and rest:
            for patch in index.get(rest[0].upper(), []):
                print(f"{patch['id']}\t{'yes' if is_installed(patch, installed) else 'no'}\t{patch['source']}\t"
                      f"{patch['name']}")
            return 0
        if command == "install" and rest:
            by_id = {p["id"]: p for patches in index.values() for p in patches}
            for patch_id in rest:
                if patch_id not in by_id:
                    print(f"no such patch: {patch_id}", file=sys.stderr)
                    return 1
                for folder in install(by_id[patch_id], report=switch.Report()):
                    print(folder)
            return 0
    if command == "remove" and rest:
        for patch_id in rest:
            print(("removed " if remove(patch_id) else "not installed: ") + patch_id)
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
