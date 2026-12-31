#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
# Ported from Switch 2 for Batocera (github.com/rmach89/Switch-2-for-Batocera).
"""
Switch emulator updater for Batocera.

Builds: eden, eden_pgo, eden_nightly, ryujinx, nxemu
Optional (only when asked for): citron_neo, sudachi, suyu, yuzu, yuzu_ea

Each build is kept under a fixed name in the add-on's emulators/ folder (<build>.AppImage, or <build>/ for a
build that comes as an archive), so nothing else needs changing after an update.

Usage:
  Switch-Updater.py --install-missing      download the builds that are absent (optional ones only with --only)
  Switch-Updater.py --update               update installed builds that have a newer release
  Switch-Updater.py --update --only ryujinx,eden_pgo
  Switch-Updater.py --check                show installed vs. latest, change nothing
  Switch-Updater.py --remove --only yuzu   delete builds
  Switch-Updater.py --update --force       download again even if the versions match

Options:
  --auto   short network timeouts (used when a game starts with Emulator updates when a game starts on)

Each build is handled on its own: if one host is down, the others still install. Downloads are checked (size,
file type, SHA-256 when GitHub publishes one) before anything is replaced; the previous build is kept in
update-backups/. Sources can be changed in updater.conf (see updater.conf.default).
"""

import contextlib
import hashlib
import html
import json
import os
import platform
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ADDON_DIR = Path(os.environ.get("SWITCH_ADDON_DIR") or Path(os.environ.get("USERDATA", "/userdata")) / "system/add-ons/Switch")
EMULATOR_DIR = ADDON_DIR / "emulators"
BACKUP_DIR = ADDON_DIR / "update-backups"
STATE_FILE = ADDON_DIR / "update-info.json"
CONF_FILE = ADDON_DIR / "updater.conf"
TOOLS = ADDON_DIR / "tools"
USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) Switch-for-Batocera-Updater/1.0"
MIN_BYTES = 20 * 1024 * 1024
PROGRESS = os.environ.get("SWITCH_PROGRESS") == "1"

ARGS = sys.argv[1:]
AUTO_MODE = "--auto" in ARGS


def arg_value(name, default=None):
    if name in ARGS:
        i = ARGS.index(name)
        if i + 1 < len(ARGS):
            return ARGS[i + 1]
    for a in ARGS:
        if a.startswith(name + "="):
            return a.split("=", 1)[1]
    return default


def read_conf():
    conf = {}
    try:
        for line in CONF_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                conf[k.strip()] = v.strip()
    except OSError:
        pass
    return conf


CONF = read_conf()


def setting(key, default):
    return CONF.get(key) or default


def channel(project, default):
    return CONF.get(f"channel_{project}", default).strip().lower() or default


def log(msg):
    print(f"[Switch-Updater] {msg}", flush=True)


def err(msg):
    print(f"[Switch-Updater] ERROR: {msg}", file=sys.stderr, flush=True)


# ---------------------------------------------------------------------------- CPU
def cpu_flags():
    try:
        for line in Path("/proc/cpuinfo").read_text(errors="replace").splitlines():
            if line.startswith("flags"):
                return set(line.split(":", 1)[1].split())
    except OSError:
        pass
    return set()


FLAGS = cpu_flags()
# x86-64-v3: what the "_v3" builds and Eden's amd64 builds are made for
CPU_V3 = {"avx2", "bmi2", "fma", "movbe"} <= FLAGS


def dmi(name):
    try:
        return Path(f"/sys/class/dmi/id/{name}").read_text(errors="replace").strip().lower()
    except OSError:
        return ""


def eden_arch():
    """Eden publishes builds for the Steam Deck and ROG Ally, x86-64-v3 CPUs (amd64) and older ones (legacy)."""
    forced = CONF.get("eden_arch")
    if forced:
        return forced
    product, vendor = dmi("product_name"), dmi("sys_vendor")
    if product in ("jupiter", "galileo") or "steam deck" in product or vendor == "valve":
        return "steamdeck"
    if "rog ally" in product or re.search(r"\brc7[12]", product):
        return "rog-ally"
    return "amd64" if CPU_V3 else "legacy"


# ------------------------------------------------------------------------ network
def request(url, accept=None):
    # code servers (Forgejo) stop what says it is a browser with a check for people: there, only our own name
    forge = urllib.parse.urlparse(url).netloc.startswith("git.")
    headers = {"User-Agent": USER_AGENT.rsplit(" ", 1)[-1] if forge else USER_AGENT}
    if accept:
        headers["Accept"] = accept
    token = os.environ.get("GITHUB_TOKEN") or CONF.get("github_token")
    if token and "api.github.com" in url:
        headers["Authorization"] = f"Bearer {token}"
    return urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=20 if AUTO_MODE else 120)


def get_text(url, accept=None):
    with request(url, accept) as r:
        return r.read().decode("utf-8", errors="replace")


def get_json(url, accept="application/json"):
    return json.loads(get_text(url, accept))


class Release:
    """What to download: version (shown and compared), url, file name, and size/SHA-256 when known."""

    def __init__(self, version, url, name=None, size=None, sha256=None, source=""):
        self.version, self.url, self.size, self.sha256, self.source = version, url, size, sha256, source
        self.name = name or urllib.parse.unquote(os.path.basename(urllib.parse.urlparse(url).path)) or "download"


def github_release(repos, patterns, stable=False):
    """The newest release on GitHub (repos tried in order) with an asset matching one of the patterns (tried in
    order, so the best build wins). stable: skip pre-releases, falling back to the newest build."""
    last = None
    for only_stable in ((True, False) if stable else (False,)):
        for repo in repos:
            try:
                rels = get_json(f"https://api.github.com/repos/{repo}/releases?per_page=30",
                                "application/vnd.github+json")
            except urllib.error.HTTPError as e:
                last = f"{repo}: HTTP {e.code}" + (" (GitHub rate limit? set github_token in updater.conf)"
                                                   if e.code == 403 else "")
                continue
            except (urllib.error.URLError, OSError, ValueError) as e:
                last = f"{repo}: {e}"
                continue
            rels = [r for r in rels if not r.get("draft") and not (only_stable and r.get("prerelease"))]
            rels.sort(key=lambda r: r.get("published_at") or r.get("created_at") or "", reverse=True)
            for rel in rels:
                assets = rel.get("assets", [])
                for pattern in patterns:
                    for a in assets:
                        if re.search(pattern, a.get("name", ""), re.I):
                            digest = a.get("digest") or ""
                            tag = rel.get("tag_name") or rel.get("name") or "?"
                            # rolling releases keep their tag: the file's date tells builds apart
                            version = f"{tag}@{(a.get('updated_at') or '')[:19]}"
                            return Release(version, a["browser_download_url"], a.get("name"), a.get("size"),
                                           digest.split(":", 1)[1] if digest.startswith("sha256:") else None,
                                           f"github.com/{repo}")
        if stable:
            log("  no stable release has a Linux build; using the newest build")
    raise LookupError(f"no release with a Linux build ({last})" if last else "no release with a Linux build")


def forgejo_release(api, repo, patterns):
    """The newest release on a Forgejo/Gitea server (git.eden-emu.dev, git.ryujinx.app)."""
    rels = get_json(f"{api}/repos/{repo}/releases?limit=20")
    rels.sort(key=lambda r: r.get("published_at") or r.get("created_at") or "", reverse=True)
    for rel in rels:
        if rel.get("draft"):
            continue
        for pattern in patterns:
            for a in rel.get("assets", []):
                if re.search(pattern, a.get("name", ""), re.I):
                    tag = rel.get("tag_name") or "?"
                    if re.search(r"(?i)nightly|latest|continuous", tag):
                        tag = f"{tag}@{(a.get('created_at') or rel.get('published_at') or '')[:19]}"  # rolling tag
                    return Release(tag, a.get("browser_download_url"), a.get("name"),
                                   a.get("size"), published_sha256(rel.get("assets", []), a.get("name", "")),
                                   source=f"{api.split('/api')[0]}/{repo}")
    raise LookupError(f"no release with a Linux build on {api.split('/api')[0]}/{repo}")


def published_sha256(assets, name):
    """The file's SHA-256 from a SHA256SUMS file in the same release, else None."""
    for a in assets:
        if re.search(r"(?i)sha256sums(\.txt)?$", a.get("name", "")):
            with contextlib.suppress(urllib.error.URLError, OSError, ValueError):
                for line in get_text(a.get("browser_download_url")).splitlines():
                    parts = line.split()
                    if len(parts) >= 2 and parts[-1].lstrip("*") == name and re.fullmatch(r"[0-9a-fA-F]{64}", parts[0]):
                        return parts[0].lower()
    return None


# ---------------------------------------------------------------------- the builds
def eden(kind):
    """Eden from its own servers: stable.eden-emu.dev (Eden and Eden PGO) or nightly.eden-emu.dev, else the
    releases on git.eden-emu.dev."""
    arch = eden_arch()
    build = "clang-pgo" if kind == "pgo" else "gcc-standard"
    if kind == "nightly":
        try:
            info = get_json(setting("eden_nightly_json", "https://nightly.eden-emu.dev/latest/release.json"))
            tag = info.get("tag_name") or ""
            base = (info.get("base") or "https://nightly.eden-emu.dev").rstrip("/")
            short = tag.split(".", 1)[1] if "." in tag else tag
            if not tag:
                raise LookupError("the nightly server gave no build")
            return Release(f"nightly-{short}", f"{base}/{tag}/Eden-Linux-{short}-{arch}-{build}.AppImage",
                           source="nightly.eden-emu.dev")
        except (LookupError, urllib.error.URLError, OSError, ValueError) as e:
            # some networks can't reach nightly.eden-emu.dev; the same builds are on Eden's code server
            log(f"  nightly.eden-emu.dev: {getattr(e, 'reason', e)}; trying git.eden-emu.dev")
            found = forgejo_release("https://git.eden-emu.dev/api/v1", setting("eden_nightly_repo", "eden-ci/nightly"),
                                    [rf"-{re.escape(arch)}-{build}\.AppImage$", rf"-amd64-{build}\.AppImage$"])
            tag = found.version.split("@", 1)[0]
            found.version = f"nightly-{tag.split('.', 1)[1] if '.' in tag else tag}"  # same as the nightly server's
            return found
    try:
        info = get_json(setting("eden_json", "https://stable.eden-emu.dev/latest/release.json"))
        tag = info.get("tag_name") or ""
        if tag:
            base = (info.get("base") or "https://stable.eden-emu.dev").rstrip("/")
            return Release(tag, f"{base}/{tag}/Eden-Linux-{tag}-{arch}-{build}.AppImage",
                           source="stable.eden-emu.dev")
    except (urllib.error.URLError, OSError, ValueError) as e:
        log(f"  stable.eden-emu.dev: {e}; trying git.eden-emu.dev")
    return forgejo_release("https://git.eden-emu.dev/api/v1", setting("eden_repo", "eden-emu/eden"),
                           [rf"-{re.escape(arch)}-{build}\.AppImage$", rf"-amd64-{build}\.AppImage$"])


def ryujinx():
    """Ryujinx from its own server. The copy on GitHub stopped at 1.3.31 (April 2025), so it is used only when there
    is no Ryujinx here yet and the server can't be reached; never as an update."""
    patterns = [r"^ryujinx-.*linux_x64\.tar\.gz$", r"^ryujinx-.*-x64\.AppImage$"]
    server = "https://git.ryujinx.app/api/v1"
    if channel("ryujinx", "canary") == "stable":
        repo = setting("ryujinx_stable_repo", "ryubing/ryujinx")
    else:
        repo = setting("ryujinx_canary_repo", "ryubing/canary")
    if CONF.get("ryujinx_repos"):
        return github_release([r.strip() for r in CONF["ryujinx_repos"].split(",") if r.strip()], patterns)
    try:
        return forgejo_release(server, repo, patterns)
    except (LookupError, urllib.error.URLError, OSError, ValueError) as e:
        reason = getattr(e, "reason", None) or e
        if present("ryujinx") or "--check" in ARGS:
            raise RuntimeError(f"git.ryujinx.app didn't give its newest build ({reason})") from e
        log(f"  git.ryujinx.app: {reason}; installing the old 1.3.31 from GitHub until it can be reached")
        return github_release(["ADEMOLA200/Ryujinx-Canary-Builds"], patterns)


def batocera_v3():
    """True on Batocera's x86-64-v3 edition (its arch file says so). Off Batocera, or when the file is missing,
    the CPU decides."""
    for path in ("/usr/share/batocera/batocera.arch", "/usr/share/batocera/batocera.version"):
        with contextlib.suppress(OSError):
            text = Path(path).read_text(errors="replace").lower()
            if path.endswith(".arch") or "v3" in text:
                return "v3" in text.replace("-", "_")
    return CPU_V3


def remote_name(url):
    """The file name a download link serves (Content-Disposition), without downloading it; "" if unknown."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Range": "bytes=0-0"})
        with urllib.request.urlopen(req, timeout=30) as r:
            header = r.headers.get("Content-Disposition") or ""
    except (urllib.error.URLError, OSError, ValueError):
        return ""
    match = re.search(r"filename\*=(?:UTF-8'')?([^;]+)", header, re.I) or re.search(r'filename="?([^";]+)"?', header, re.I)
    return urllib.parse.unquote(match.group(1).strip()) if match else ""


def citron():
    """Citron Neo from the links in citron-neo.json (its own server only lets web browsers download). The v3
    AppImage on Batocera's x86-64-v3 edition, else the regular x86_64 one. Each link is asked which file it serves,
    so their order doesn't matter; the download is checked against the size and SHA-256 listed there."""
    manifest = json.loads((ADDON_DIR / "citron-neo.json").read_text(encoding="utf-8"))
    kind = "v3" if batocera_v3() and "v3" in manifest["builds"] else "x86_64"
    build = manifest["builds"][kind]
    links = [link for link in setting("citron_links", "").split(",") if link.strip()] or manifest.get("links", [])
    names = {}
    for link in links:
        name = remote_name(link.strip())
        names[link] = name
        if name == build["file"]:
            return Release(f"{manifest['version']}-{kind}", link.strip(), build["file"], build.get("size"),
                           build.get("sha256"), source=f"citron-neo.json link ({kind} build)")
    seen = ", ".join(n for n in names.values() if n) or "no file names (links not reachable?)"
    raise LookupError(f"none of the Citron Neo links serves {build['file']} (they serve: {seen})")


def nxemu():
    """NxEmu from nxemu.com's download page: the stable release, or the development build."""
    page = get_text(setting("nxemu_page", "https://www.nxemu.com/downloads.html"))
    dev = channel("nxemu", "stable") == "dev"
    links = re.findall(r'href="([^"]*/download/(nxemu-[a-z0-9-]+?-appimage))"', page, re.I)
    for href, slug in links:
        if ("-dev-" in slug.lower()) == dev:
            url = urllib.parse.urljoin("https://www.nxemu.com/", html.unescape(href))
            return Release(slug.replace("-appimage", ""), url, f"{slug}.AppImage", source="nxemu.com")
    raise LookupError(f"no {'development' if dev else 'stable'} Linux build on nxemu.com")


def sudachi():
    """Like Citron Neo: the x86_64_v3 build on Batocera's x86-64-v3 edition, otherwise the plain x86_64 one."""
    repo = setting("sudachi_repo", "TechDevangelist/Sudachi-AppImage")
    if batocera_v3():
        return github_release([repo], [r"x86_64_v3\.AppImage$", r"(?<!aarch)x86_64\.AppImage$"])
    try:
        return github_release([repo], [r"(?<!aarch)x86_64\.AppImage$"])
    except LookupError:
        if not CONF.get("sudachi_any_cpu"):
            raise LookupError("Sudachi has no plain x86_64 build, only one for x86-64-v3 (set sudachi_any_cpu=1 in "
                              "updater.conf to use it anyway)") from None
        return github_release([repo], [r"x86_64_v3\.AppImage$"])


SUYU_FALLBACK = "https://github.com/suyu-emu/suyu-main/releases/download/v0.1.4/suyu-linux-x86_64.AppImage"


def suyu():
    try:
        return github_release([setting("suyu_repo", "suyu-emu/suyu-main")], [r"^suyu-linux-x86_64\.AppImage$"])
    except LookupError as e:
        log(f"  {e}; using Suyu v0.1.4")
        return Release("v0.1.4", setting("suyu_url", SUYU_FALLBACK), source="github.com/suyu-emu/suyu-main")


YUZU_PAGE = "https://www.mediafire.com/file/19wtbfrtwrno15z/Yuzu_Linux_AiO.7z/file"


def yuzu():
    """Yuzu and Yuzu Early Access come in one archive; no newer ones will ever be made."""
    page = setting("yuzu_page", YUZU_PAGE)
    if not page.startswith("https://www.mediafire.com/"):
        return Release("final", page, source=page)
    found = re.search(r'href="(https://download[0-9]*\.mediafire\.com/[^"]+)"', get_text(page))
    if not found:
        raise LookupError("could not read the MediaFire page")
    return Release("final", html.unescape(found.group(1)), "Yuzu_Linux_AiO.7z", source="mediafire.com")


# build -> (finder, how it is kept)
BUILDS = {
    "eden": (lambda: eden("standard"), "appimage"),
    "eden_pgo": (lambda: eden("pgo"), "appimage"),
    "eden_nightly": (lambda: eden("nightly"), "appimage"),
    "ryujinx": (ryujinx, "any"),
    "citron_neo": (citron, "appimage"),
    "nxemu": (nxemu, "appimage"),
    "sudachi": (sudachi, "appimage"),
    "suyu": (suyu, "appimage"),
    "yuzu": (yuzu, "7z"),
    "yuzu_ea": (yuzu, "7z"),
}
OPTIONAL = {"citron_neo", "sudachi", "suyu", "yuzu", "yuzu_ea"}
# Set up and updated by Emuendo's own setup (Switch Manager > Online play), not here
ONLINE_BUILDS = {"ryujinx_emuendo"}
# the program inside an archive, by name
PROGRAMS = ("Ryujinx", "Ryujinx.sh", "nxemu")


def finder(build):
    """A direct link in updater.conf (<build>_url=) wins over the build's own source."""
    url = CONF.get(f"{build}_url")
    if url:
        return lambda: Release("custom-" + hashlib.sha1(url.encode()).hexdigest()[:8], url, source="updater.conf")
    return BUILDS[build][0]


# ------------------------------------------------------------------------ download
def kind_of(path):
    with open(path, "rb") as f:
        head = f.read(8)
    if head[:4] == b"\x7fELF":
        return "appimage"
    if head[:2] == b"\x1f\x8b":
        return "tar.gz"
    if head[:6] == b"7z\xbc\xaf\x27\x1c":
        return "7z"
    if head[:4] == b"PK\x03\x04":
        return "zip"
    return ""


def download(release, staging):
    staging.mkdir(parents=True, exist_ok=True)
    tmp = staging / (release.name + ".download")
    tmp.unlink(missing_ok=True)
    free = shutil.disk_usage(staging).free
    if release.size and free < release.size * 3:
        raise RuntimeError(f"not enough free space ({free >> 20} MiB free)")
    log(f"Downloading {release.name} ...")
    h, total, last = hashlib.sha256(), 0, time.time()
    try:
        with request(release.url, "application/octet-stream") as r, open(tmp, "wb") as out:
            expected = release.size or int(r.headers.get("Content-Length") or 0) or None
            while True:
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                out.write(chunk)
                h.update(chunk)
                total += len(chunk)
                if PROGRESS and time.time() - last > 1:
                    log(f"@@download {100 * total // expected if expected else 0} {total >> 20} {(expected or 0) >> 20}")
                    last = time.time()
                elif not PROGRESS and not AUTO_MODE and time.time() - last > 5:
                    log(f"  {total >> 20} MiB" + (f" ({100 * total // expected}%)" if expected else ""))
                    last = time.time()
        if release.size and total != release.size:
            raise RuntimeError(f"size mismatch: got {total}, expected {release.size}")
        if total < MIN_BYTES:
            raise RuntimeError(f"download too small to be an emulator ({total:,} bytes; an error page?)")
        if release.sha256:
            if h.hexdigest() != release.sha256.lower():
                raise RuntimeError("SHA-256 mismatch: download corrupted or tampered with")
            log("  SHA-256 checked")
        if not kind_of(tmp):
            raise RuntimeError("the download is not an AppImage or an archive (an error page?)")
        return tmp, total, h.hexdigest()
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def seven_zip():
    """A 7-Zip program for the Yuzu archive: Batocera's own, or 7-Zip's official Linux build kept in tools/."""
    for name in ("7zz", "7z", "7za"):
        found = shutil.which(name)
        if found:
            return found
    own = TOOLS / "7zz"
    if own.is_file():
        return str(own)
    TOOLS.mkdir(parents=True, exist_ok=True)
    url = setting("seven_zip_url", "https://github.com/ip7z/7zip/releases/download/24.09/7z2409-linux-x64.tar.xz")
    log("Getting 7-Zip to unpack the archive ...")
    archive = TOOLS / "7z.tar.xz"
    with request(url) as r, open(archive, "wb") as out:
        shutil.copyfileobj(r, out)
    with tarfile.open(archive, "r:xz") as t:
        member = t.getmember("7zz")
        member.name = "7zz"
        t.extract(member, TOOLS)
    archive.unlink(missing_ok=True)
    own.chmod(0o755)
    return str(own)


def keep_previous(target):
    if not target.exists():
        return None
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    backup = BACKUP_DIR / f"{target.name}.previous"
    if backup.is_dir():
        shutil.rmtree(backup)
    else:
        backup.unlink(missing_ok=True)
    os.replace(target, backup)
    return backup


def put_appimage(build, file):
    file.chmod(file.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    target = EMULATOR_DIR / f"{build}.AppImage"
    folder = EMULATOR_DIR / build
    backup = keep_previous(target)
    if folder.is_dir():
        shutil.rmtree(folder)
    os.replace(file, target)
    return backup, None


def put_folder(build, unpacked):
    """An unpacked archive becomes emulators/<build>/; returns the program's path inside it."""
    program = None
    for name in PROGRAMS:
        hits = sorted(p for p in unpacked.rglob(name) if p.is_file())
        if hits:
            program = hits[0]
            break
    if program is None:
        raise RuntimeError("no emulator program found in the archive")
    program.chmod(program.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    root = program.parent
    target = EMULATOR_DIR / build
    backup = keep_previous(target)
    (EMULATOR_DIR / f"{build}.AppImage").unlink(missing_ok=True)
    shutil.move(str(root), str(target))
    return backup, program.name


def unpack_appimage(file, staging):
    """Ryujinx runs unpacked: an AppImage can't mount itself the way it is started (tools/as-user.py)."""
    out = staging / "unpacked"
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    file.chmod(0o755)
    environment = {k: v for k, v in os.environ.items() if k != "APPIMAGE_EXTRACT_AND_RUN"}
    subprocess.run([str(file.resolve()), "--appimage-extract"], cwd=out, env=environment, timeout=300, check=False,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if not (out / "squashfs-root").is_dir():
        raise RuntimeError("could not unpack the AppImage")
    return out


def give_to_root(folder):
    """Started by tools/as-user.py, Ryujinx can only write files that belong to root: archives can bring others."""
    for top, folders, files in os.walk(folder):
        for name in [top, *(os.path.join(top, n) for n in folders + files)]:
            with contextlib.suppress(OSError):
                info = os.lstat(name)
                if info.st_uid or info.st_gid:
                    os.lchown(name, 0, 0)


def unpack_tar(file, staging):
    out = staging / "unpacked"
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    with tarfile.open(file, "r:gz") as t:
        for member in t.getmembers():
            if member.name.startswith("/") or ".." in Path(member.name).parts:
                raise RuntimeError("the archive has unsafe paths")
        t.extractall(out)
    return out


# --------------------------------------------------------------------------- state
def load_state():
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_state(state):
    tmp = STATE_FILE.with_name(STATE_FILE.name + ".tmp")
    tmp.write_text(json.dumps(state, indent=2), encoding="utf-8")
    os.replace(tmp, STATE_FILE)


def present(build):
    return (EMULATOR_DIR / f"{build}.AppImage").is_file() or (EMULATOR_DIR / build).is_dir()


def refresh_shortcuts():
    helper = ADDON_DIR / "switch-shortcuts.sh"
    if helper.is_file():
        try:
            subprocess.run(["bash", str(helper)], timeout=300, check=False,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError):
            pass


# ---------------------------------------------------------------------------- main
def install_yuzu(wanted, release, state, staging):
    """Both Yuzu builds from the one archive."""
    file, size, sha = download(release, staging)
    unpacked = staging / "yuzu"
    shutil.rmtree(unpacked, ignore_errors=True)
    unpacked.mkdir(parents=True)
    result = subprocess.run([seven_zip(), "x", "-y", f"-o{unpacked}", str(file)], stdout=subprocess.DEVNULL,
                            stderr=subprocess.PIPE, text=True, check=False)
    file.unlink(missing_ok=True)
    if result.returncode != 0:
        raise RuntimeError(f"could not unpack the archive: {result.stderr.strip()[-200:]}")
    images = [p for p in unpacked.rglob("*.AppImage") if p.is_file()]
    done = []
    for build in wanted:
        if build == "yuzu_ea":
            hit = next((p for p in images if re.search(r"(?i)(\bea\b|early)", p.stem.replace("-", " "))), None)
        else:
            hit = next((p for p in images if re.search(r"(?i)mainline", p.name)), None) or \
                next((p for p in images if not re.search(r"(?i)(\bea\b|early)", p.stem.replace("-", " "))), None)
        if hit is None:
            err(f"{build}: not found inside the archive")
            continue
        version = (re.search(r"\d{3,}", hit.name) or re.search(r"[\d.]+", hit.name) or [None])[0] or "final"
        backup, _ = put_appimage(build, hit)
        state.setdefault("builds", {})[build] = {
            "tag": f"EA-{version}" if build == "yuzu_ea" else version, "release_id": release.version,
            "source": release.source, "asset": hit.name, "bytes": size, "sha256": sha,
            "installed_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "previous_backup": str(backup) if backup else None}
        done.append(f"{build} -> {state['builds'][build]['tag']}")
    shutil.rmtree(unpacked, ignore_errors=True)
    return done


def main():
    mode = ("check" if "--check" in ARGS else "remove" if "--remove" in ARGS else
            "update" if ("--update" in ARGS or AUTO_MODE) else
            "install-missing" if "--install-missing" in ARGS else None)
    if mode is None:
        print(__doc__)
        return 2
    EMULATOR_DIR.mkdir(parents=True, exist_ok=True)
    force = "--force" in ARGS
    only = arg_value("--only")
    if only:
        kinds = [k.strip().replace("-", "_") for k in only.split(",") if k.strip()]
        online = [k for k in kinds if k in ONLINE_BUILDS]
        if online:
            log(f"{', '.join(online)}: kept up to date by Switch Manager > Play together > Online play")
            kinds = [k for k in kinds if k not in ONLINE_BUILDS]
            if not kinds:
                return 0
    elif mode == "install-missing":
        kinds = [k for k in BUILDS if k not in OPTIONAL]
    else:
        kinds = [k for k in BUILDS if mode == "check" or present(k)]
    unknown = [k for k in kinds if k not in BUILDS]
    if unknown:
        err(f"unknown build(s): {', '.join(unknown)}; valid: {', '.join(BUILDS)}")
        return 2
    if platform.machine().lower() not in ("x86_64", "amd64"):
        err(f"these emulators publish Linux builds for x86_64 only (this is {platform.machine()})")
        return 1
    log(f"CPU: {'x86-64-v3' if CPU_V3 else 'older than x86-64-v3'}; Eden build: {eden_arch()}")

    state = load_state()
    builds_state = state.setdefault("builds", {})

    if mode == "remove":
        for build in kinds:
            for path in (EMULATOR_DIR / f"{build}.AppImage", EMULATOR_DIR / build,
                         BACKUP_DIR / f"{build}.AppImage.previous", BACKUP_DIR / f"{build}.previous"):
                if path.is_dir():
                    shutil.rmtree(path)
                else:
                    path.unlink(missing_ok=True)
            builds_state.pop(build, None)
            log(f"{build}: removed")
        save_state(state)
        refresh_shortcuts()
        return 0

    failures, changed = [], []
    staging = ADDON_DIR / "downloads"
    done_yuzu = False
    for number, build in enumerate(kinds):
        if PROGRESS:
            log(f"@@build {number} {len(kinds)} {build}")
        here = present(build)
        if mode == "install-missing" and here and not force:
            log(f"{build}: already installed")
            continue
        try:
            release = finder(build)()
        except Exception as e:  # noqa: BLE001 - report it and go on with the others
            failures.append(f"{build}: {e}")
            continue
        installed = builds_state.get(build, {})
        if mode == "check":
            current = here and installed.get("release_id") == release.version
            status = "not installed" if not here else (
                "up to date" if current else f"update available (installed: {installed.get('tag', 'unknown')})")
            log(f"{build:13} latest {release.version:<34} {status}")
            continue
        if here and installed.get("release_id") == release.version and not force:
            log(f"{build}: up to date ({installed.get('tag', release.version)})")
            continue
        try:
            if BUILDS[build][1] == "7z" and not CONF.get(f"{build}_url"):
                if done_yuzu:
                    continue
                # one archive holds both Yuzu builds: fetched once, for every one asked for
                done_yuzu = True
                wanted = [k for k in kinds if BUILDS[k][1] == "7z"]
                changed += install_yuzu(wanted, release, state, staging)
                save_state(state)
                continue
            file, size, sha = download(release, staging)
            kind = kind_of(file)
            if kind == "appimage" and build == "ryujinx":
                backup, program = put_folder(build, unpack_appimage(file, staging))
                file.unlink(missing_ok=True)
            elif kind == "appimage":
                backup, program = put_appimage(build, file)
            elif kind == "tar.gz" and BUILDS[build][1] == "any":
                backup, program = put_folder(build, unpack_tar(file, staging))
                file.unlink(missing_ok=True)
            else:
                file.unlink(missing_ok=True)
                raise RuntimeError(f"got a {kind or 'unknown'} file where an AppImage was expected")
        except Exception as e:  # noqa: BLE001
            if BUILDS[build][1] == "7z" and done_yuzu:
                failures.append(f"{', '.join(k for k in kinds if BUILDS[k][1] == '7z')}: {e}")
            else:
                failures.append(f"{build}: {e}")
            continue
        finally:
            shutil.rmtree(staging / "unpacked", ignore_errors=True)
        if build == "ryujinx" and os.geteuid() == 0:
            give_to_root(EMULATOR_DIR / build)
            for root in ("Ryujinx",):
                give_to_root(Path(os.environ.get("USERDATA", "/userdata")) / "system/.config" / root)
        builds_state[build] = {
            "tag": release.version.split("@")[0], "release_id": release.version, "source": release.source,
            "asset": release.name, "program": program, "bytes": size, "sha256": sha,
            "installed_at": time.strftime("%Y-%m-%d %H:%M:%S"), "previous_backup": str(backup) if backup else None}
        changed.append(f"{build} -> {builds_state[build]['tag']}")
        save_state(state)
    shutil.rmtree(staging, ignore_errors=True)

    if mode != "check":
        state["last_run"] = time.strftime("%Y-%m-%d %H:%M:%S")
        save_state(state)
        if changed:
            log("Installed/updated: " + "; ".join(changed))
            refresh_shortcuts()
            log("Tip: after an emulator update, clear that game's shader cache if you see glitches.")
        elif not failures:
            log("Nothing to do.")
    for f in failures:
        err(f)
    return 1 if failures else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        err("interrupted; installed files were not changed")
        sys.exit(130)
