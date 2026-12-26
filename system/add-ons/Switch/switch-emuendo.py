#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Online play with Emuendo (emuendo.duckdns.org), by Klova5: Mario Kart 8 Deluxe, Smash Ultimate and Splatoon 2
through Ryujinx, on a private server, by invite. Emuendo is Klova5's work: thank you, Klova5.

Emuendo's own setup does the work (invites, its Ryujinx build, the server address, its background
helper). It is fetched from the Emuendo server each time, so it stays as the host keeps it, and this
script points it at this add-on:
  - the Emuendo Ryujinx build goes in emulators/ryujinx_emuendo, next to the regular Ryujinx, which keeps
    updating as usual; in EmulationStation it is the Ryujinx emulator's "ryujinx_emuendo" core;
  - both share one Ryujinx data folder (~/.config/Ryujinx), so games, saves and settings are the same.

Usage: switch-emuendo.py            Emuendo's menu (set up, refresh access, remove, check, ...)
       switch-emuendo.py --wizard   Emuendo's setup page, to open on a phone or PC
       switch-emuendo.py --remove   remove Emuendo without questions (used by the uninstaller)
       switch-emuendo.py --status   installed / not installed
"""
import contextlib
import importlib.util
import io
import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import urllib.parse
import urllib.request
import zipfile

sys.dont_write_bytecode = True
# line editing for Emuendo's text prompts (invite code, name, email): Backspace and the arrow keys work
# whichever erase character the terminal sends
with contextlib.suppress(ImportError):
    import readline  # noqa: F401
    readline.parse_and_bind("set enable-bracketed-paste off")
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import switch  # noqa: E402

BUILD = "ryujinx_emuendo"
EMU_DIR = switch.EMULATOR_DIR / BUILD
ROOT = switch.ryujinx_root("ryujinx")
CACHE = switch.HOME / "emuendo"
SCRIPT = CACHE / "Emuendo-Setup.py"
SETUP_PAGE = "https://emuendo.duckdns.org/setup"
LOCAL_COPIES = (switch.SYSTEM_HOME / "Emuendo-Setup.py", switch.USERDATA / "roms/ports/Emuendo-Setup.py")
HELPER_SERVICE = switch.SYSTEM_HOME / "services/emuendo_localnat"
USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) Switch-for-Batocera/1.0"


def say(text=""):
    print(text, flush=True)


# ------------------------------------------------------------------ getting Emuendo's setup
def fetch(url, limit=40 * 1024 * 1024):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=30, context=ssl.create_default_context()) as answer:
        return answer.read(limit), answer.geturl(), answer.headers.get("Content-Type", "")


def looks_like_setup(data):
    return b"SERVER_IP" in data and b"def set_up" in data and b"def text_main" in data


def setup_from(data, url, depth=0):
    """The setup script from what a URL gave: the script, a zip holding it, or a page linking to either."""
    if data[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            for name in archive.namelist():
                if name.lower().endswith(".py") and "emuendo" in name.lower():
                    inner = archive.read(name)
                    if looks_like_setup(inner):
                        return inner
        return None
    if looks_like_setup(data):
        return data
    if depth >= 2:
        return None
    page = data.decode("utf-8", "replace")
    links = re.findall(r"""href\s*=\s*["']([^"'#]+)["']""", page, re.I)
    links = [link for link in links if re.search(r"(?i)emuendo[^/]*\.(py|zip)(\?|$)", link)]
    links.sort(key=lambda link: (not re.search(r"(?i)\.py(\?|$)", link), "batocera" not in link.lower()))
    for link in links:
        with contextlib.suppress(OSError, ValueError, zipfile.BadZipFile):
            inner, where, _ = fetch(urllib.parse.urljoin(url, link))
            found = setup_from(inner, where, depth + 1)
            if found:
                return found
    return None


def get_setup(refresh=True):
    """Newest setup from the Emuendo server; else a copy on this box (the guide's place, or the last one)."""
    CACHE.mkdir(parents=True, exist_ok=True)
    if refresh:
        url = switch.read_conf().get("emuendo_setup_url") or SETUP_PAGE
        try:
            data, where, _ = fetch(url)
            found = setup_from(data, where)
            if found:
                SCRIPT.write_bytes(found)
                return SCRIPT
            say(f"  The Emuendo page ({url}) has no setup to download; using a copy on this box.")
        except (OSError, ValueError, zipfile.BadZipFile) as e:
            say(f"  Could not reach the Emuendo server ({getattr(e, 'reason', e)}); using a copy on this box.")
    for copy in LOCAL_COPIES:
        if copy.is_file() and looks_like_setup(copy.read_bytes()):
            shutil.copyfile(copy, SCRIPT)
            return SCRIPT
    if SCRIPT.is_file() and looks_like_setup(SCRIPT.read_bytes()):
        return SCRIPT
    return None


# ------------------------------------------------------------------ fitting it to this add-on
def load(path):
    spec = importlib.util.spec_from_file_location("emuendo_setup", str(path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def fit(m):
    """Emuendo's setup looks for other Switch packs' folders; give it this add-on's."""
    def find_batocera():
        EMU_DIR.mkdir(parents=True, exist_ok=True)
        m.ok(f"Ryujinx (Emuendo) goes in {EMU_DIR}, next to your regular Ryujinx")
        return str(EMU_DIR)

    def internet_on():
        m.ok("Switch: Ryujinx (Emuendo) starts with guest internet access on")

    m.find_batocera = find_batocera
    m.pick_system = m.detect_system
    m.data_dirs = lambda system, install: [str(ROOT)]
    m.batocera_toggle_ready = lambda install: False
    m.toggle_mod = lambda: {"remove": lambda: {}, "repair": lambda: {}, "can_toggle": lambda: False}
    m.save_toggle_module = lambda: None
    m.batocera_internet_on = internet_on
    m.batocera_pick_ryujinx = lambda: None
    m.BATO_PACK_RYUJINX = str(EMU_DIR)
    m.BATO_EMUENDO_DIR = str(EMU_DIR)
    ROOT.mkdir(parents=True, exist_ok=True)
    return m


def prepare(refresh=True, quiet=False):
    """Emuendo's setup, fitted to this add-on, or None (with why, on stdout)."""
    path = get_setup(refresh=refresh)
    if not path:
        say("Emuendo's setup could not be downloaded, and there is no copy on this box.")
        say(f"Check the internet connection, or put Emuendo-Setup.py in {LOCAL_COPIES[0].parent} and try again.")
        return None
    try:
        return fit(load(path))
    except Exception as e:  # a setup the host changed in a way this add-on doesn't know
        say(f"Emuendo's setup could not be started here: {e!r}")
        return None


def start_wizard(m):
    """Emuendo's setup page for a phone or PC: (address, wizard, server). wizard.done is set when it finishes."""
    m.load_saved_invite()
    wizard = m.Wizard()
    m.say_hook, m.ask_hook = wizard.on_say, wizard.on_ask
    server = wizard.serve(True)
    address = "http://%s:%d/?t=%s" % (m.lan_address(), server.server_address[1], wizard.token)
    return address, wizard, server


def record():
    """Tells the rest of the add-on whether the Emuendo build is here (F1 entry, EmulationStation core)."""
    state = switch.update_state()
    builds = state.setdefault("builds", {})
    program = EMU_DIR / "Ryujinx"
    if program.is_file():
        tag = ""
        with contextlib.suppress(OSError):
            tag = (EMU_DIR / "emuendo-build.txt").read_text().strip()
        builds[BUILD] = {"tag": tag or "emuendo", "program": "Ryujinx"}
        switch.link_saves(BUILD)
    else:
        builds.pop(BUILD, None)
        with contextlib.suppress(OSError):
            EMU_DIR.rmdir()
    for old in switch.EMULATOR_DIR.glob(BUILD + ".emuendo-backup-*"):
        with contextlib.suppress(OSError):
            old.rmdir()                                  # the first install leaves an empty one
    for old in sorted(switch.EMULATOR_DIR.glob(BUILD + ".emuendo-backup-*"))[:-1]:
        shutil.rmtree(old, ignore_errors=True)       # keep only the newest old build
    if not program.is_file():
        for old in switch.EMULATOR_DIR.glob(BUILD + ".emuendo-backup-*"):
            shutil.rmtree(old, ignore_errors=True)
    switch.UPDATE_STATE.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    shortcuts = switch.HOME / "switch-shortcuts.sh"
    if shortcuts.is_file():
        subprocess.run(["bash", str(shortcuts)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)


def installed():
    return (EMU_DIR / "Ryujinx").is_file() or HELPER_SERVICE.exists()


def main(arguments):
    if "--status" in arguments:
        print("installed" if installed() else "not installed")
        return 0
    quiet = "--remove" in arguments
    if quiet and not installed():
        return 0
    say("Switch for Batocera: online play with Emuendo")
    say("Getting Emuendo's setup ...")
    path = get_setup(refresh=not quiet or not SCRIPT.is_file())
    if not path:
        say("\nEmuendo's setup could not be downloaded, and there is no copy on this box.")
        say(f"Check the internet connection, or put Emuendo-Setup.py in {LOCAL_COPIES[0].parent} and try again.")
        return 1
    try:
        m = fit(load(path))
    except Exception as e:  # a setup the host changed in a way this add-on doesn't know
        say(f"\nEmuendo's setup could not be started here: {e!r}")
        return 1
    try:
        if quiet:
            m.ask_hook = lambda prompt, default="": default
            m.remove()
        elif "--wizard" in arguments:
            m.run_wizard(lan=True)
        else:
            m.text_main()
    except m.Stop as e:
        m.bad(str(e))
    except KeyboardInterrupt:
        say("\nStopped.")
    finally:
        record()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
