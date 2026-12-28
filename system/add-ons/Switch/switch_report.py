#!/usr/bin/env python3
# Switch for Batocera: "Send to the developer", the logs as an issue on the add-on's repository, without a GitHub
# account. They go to the small relay PS5 on Batocera, Switch 2 for Batocera and Xenia Manager use too (source:
# github.com/rmach89/ps5bato, relay/), which holds the GitHub login and opens the issue. Issues are public, so private
# details are blanked first and everything is shown before it is sent. Nothing is sent without being asked to.
# Ported from Switch 2 for Batocera (switch2.py) and Xenia Manager (report.py).
# SPDX-License-Identifier: GPL-2.0-or-later
"""switch_report.py ready     whether the relay takes this add-on's logs
switch_report.py show      what would be sent (nothing is)"""

from __future__ import annotations

import contextlib
import ipaddress
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import switch  # noqa: E402

RELAY = "https://ps5bato-log-relay.rmachnowski2000.workers.dev/"
HEADERS = {"X-Switch-Batocera": "log-1", "User-Agent": "switch-for-batocera"}
# the relay takes 6 logs and 60,000 characters, 4,000 of them for the computer's details
MAX_TOTAL, MAX_TITLE, MAX_WHAT, MAX_SYSTEM = 55000, 80, 2000, 3900
CHECK = "Switch-Check.sh"


def relay():
    """The relay's address (log_relay in switch.conf replaces it)."""
    address = os.environ.get("SWITCH_LOG_RELAY") or switch.read_conf().get("log_relay") or RELAY
    return address if address.endswith("/") else address + "/"


# ------------------------------------------------------------- blanking private details

def private_words():
    """[(word, what it is replaced with)]: what this computer's own settings hold, longest first."""
    conf = switch.read_conf()
    found = [(conf.get("room_nickname", ""), "[name]"), (conf.get("ryujinx_ldn_passphrase", ""), "[hidden]"),
             (conf.get("ryujinx_ldn_server", ""), "[address]")]
    with contextlib.suppress(OSError):
        found.append(((switch.HOME / ".github-token").read_text().strip(), "[hidden]"))
    return sorted(((word, label) for word, label in found if len(word) >= 3), key=lambda item: -len(item[0]))


VERSION_BEFORE = re.compile(r"(?i)(?:\bv|\b(?:version|build|release|tag|canary|stable|nightly|driver|mesa|vulkan|"
                            r"batocera|ryujinx|eden|citron|neo|sudachi|suyu|yuzu|nxemu)\W{0,3})$")
VERSION_AFTER = re.compile(r"(?i)[-_.](?:linux|x86|x64|amd64|appimage|tar|zip|7z|canary)")


def blank_ipv4(match):
    """An IP address, but not a version number (v1.2.3.4, Ryujinx 1.3.2.5, 1.3.2.5-linux)."""
    text, before = match.group(0), match.string[max(0, match.start() - 14):match.start()]
    numbers = [int(part) for part in text.split(".")]
    if text == "127.0.0.1" or numbers[0] == 0 or max(numbers) > 255:
        return text
    if ipaddress.ip_address(".".join(map(str, numbers))).is_private and not re.search(r"(?i)\bv$", before):
        return "[address]"
    if VERSION_BEFORE.search(before) or VERSION_AFTER.match(match.string, match.end()):
        return text
    return "[address]"


def blank_ipv6(match):
    text = match.group(0)
    with contextlib.suppress(ValueError):
        address = ipaddress.IPv6Address(text)
        if re.search(r"\d", text) and not address.is_loopback and not address.is_unspecified:
            return "[address]"
    return text


def blank_hex(match):
    """Long hexadecimal values (console values, profile IDs, checksums), but not a 40-digit commit."""
    return match.group(0) if len(match.group(1)) == 40 else "[hidden]"


def hide_private(text, words=None):
    for word, label in private_words() if words is None else words:
        text = re.sub(r"(?<!\w)" + re.escape(word) + r"(?!\w)", label, text, flags=re.I)
    text = re.sub(r"github_pat_\w+|gh[opsur]_\w{16,}", "[hidden]", text)
    text = re.sub(r"(?i)\bRyujinx-[0-9a-f]{8}\b", "[hidden]", text)            # a multiplayer passphrase
    text = re.sub(r"(?i)\b(bearer|basic)\s+[\w.~+/=-]{8,}", r"\1 [hidden]", text)
    text = re.sub(r"(\w://)[^/\s:@]+:[^/\s@]+@", r"\1[hidden]@", text)
    text = re.sub(r"(?i)((?:token|password|passwd|passphrase|secret|api_?key|authorization|cookie|invite[ _]?code)"
                  r"[\"']?\s*[=:]\s*)[^\n]+", r"\1[hidden]", text)
    text = re.sub(r"(?i)([?&](?:key|sig|signature|code|invite|t)=)[^&\s\"']+", r"\1[hidden]", text)
    text = re.sub(r"(?i)(\b\w*(?:key|kek|seed)\w*[\"']?\s*[=:]\s*[\"']?)[0-9a-z+/]{16,}={0,2}", r"\1[hidden]", text)
    text = re.sub(r"(?<![0-9A-Za-z])(?:0x)?([0-9A-Fa-f]{32,})(?![0-9A-Za-z])", blank_hex, text)
    text = re.sub(r"(?<![0-9A-Za-z])(?:(?:0x)?[0-9A-Fa-f]{2}[ ,:-]{1,2}){15,}(?:0x)?[0-9A-Fa-f]{2}(?![0-9A-Za-z])",
                  "[hidden]", text)
    text = re.sub(r"[\w.+-]+@[\w-]+\.[\w.-]*\w", "[email]", text)
    text = re.sub(r"(?<![0-9A-Fa-f])(?:[0-9A-Fa-f]{2}([:_-]))(?:[0-9A-Fa-f]{2}\1){4}[0-9A-Fa-f]{2}(?![0-9A-Fa-f])",
                  "[address]", text)
    text = re.sub(r"(?i)(\bmac\b[^\n:=]{0,20}[:=]\s*)(?:0x)?[0-9a-f]{12}\b", r"\1[address]", text)
    text = re.sub(r"(?<![\w:.])(?:[0-9A-Fa-f]{0,4}:){2,7}[0-9A-Fa-f]{0,4}(?![\w:])", blank_ipv6, text)
    text = re.sub(r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?!\.?\d)", blank_ipv4, text)
    return re.sub(r"(/home/)[^/\s\"']+", r"\1[user]", text)


# ------------------------------------------------------------------------- what is sent

def readable(text):
    text = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", text).replace("\r\n", "\n").replace("\r", "\n")
    return "".join(char for char in text if char in "\n\t" or char.isprintable()).strip("\n")


def shorten(text, limit):
    """The end of a text, from the start of a line."""
    if len(text) <= limit:
        return text
    note = "[earlier lines left out]\n"
    end = text[-(limit - len(note)):]
    return note + (end.split("\n", 1)[1] if "\n" in end[:-1] else end)


def read_end(path, limit):
    """The end of a log. Its first line, which may be cut in the middle of a private detail, is left out."""
    size = path.stat().st_size
    with open(path, "rb") as file:
        file.seek(max(0, size - limit * 2))
        text = file.read().decode("utf-8", "replace")
    return text if size <= limit * 2 else "[earlier lines left out]\n" + text.partition("\n")[2]


def computer():
    lines = []
    with contextlib.suppress(OSError):
        sha, *rest = (switch.HOME / "addon-version").read_text().split()
        lines.append(f"Switch for Batocera {sha[:7]} {' '.join(rest[:1])}".rstrip())
    if not lines:
        lines.append("Switch for Batocera (installed from a zip)")
    if switch.installed_from_bua():
        lines[0] += ", installed from BUA or SBUA"
    with contextlib.suppress(OSError):
        lines.append("Batocera version " + Path("/usr/share/batocera/batocera.version").read_text().strip())
    with contextlib.suppress(OSError):
        model = re.search(r"model name\s*:\s*(.+)", Path("/proc/cpuinfo").read_text())
        if model:
            lines.append("CPU: " + model.group(1).strip())
    with contextlib.suppress(OSError, subprocess.SubprocessError):
        graphics = subprocess.run(["lspci", "-mm"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                                  timeout=10, check=False).stdout
        lines += ["Graphics: " + line.split('" "', 2)[-1].strip('"') for line in graphics.splitlines()
                  if '"VGA' in line or '"3D' in line or '"Display' in line]
    lines.append(f"Default emulator: {switch.BUILDS.get(switch.default_build(), switch.default_build())}")
    builds = {}
    with contextlib.suppress(OSError, ValueError, AttributeError):
        builds = json.loads(switch.UPDATE_STATE.read_text()).get("builds", {})
    installed = switch.installed_builds()
    lines += [f"{switch.BUILDS.get(build, build)}: version {(builds.get(build) or {}).get('tag', 'unknown')}"
              for build in installed] or ["No emulator installed"]
    return "\n".join(lines)


def collect(title, what, check_text=""):
    """Exactly what is sent, private details blanked: {"summary", "what", "system", "logs": [{"name", "text"}]}."""
    words = private_words()
    logs = []
    for name, source, limit in (("switch-launch.log", switch.LOGS, 18000), (CHECK, None, 7000),
                                ("update.log", switch.HOME, 7000), ("switch-manager.log", switch.LOGS, 5000),
                                ("es_launch_stderr.log", switch.LOGS, 5000),
                                ("es_launch_stdout.log", switch.LOGS, 5000)):
        text = check_text
        if source is not None:
            try:
                text = read_end(source / name, limit)
            except OSError:
                continue
        text = shorten(hide_private(readable(text), words), limit)
        if text.strip():
            logs.append({"name": name, "text": text})
    data = {"summary": hide_private(" ".join(title.split()), words)[:MAX_TITLE],
            "what": hide_private(readable(what), words)[:MAX_WHAT],
            "system": hide_private(computer(), words)[:MAX_SYSTEM], "logs": logs}
    while (over := size_of(data) - MAX_TOTAL) > 0:
        longest = max(logs, key=lambda log: len(log["text"]))
        longest["text"] = shorten(longest["text"], len(longest["text"]) - over)
    return data


def size_of(data):
    return len(data["summary"]) + len(data["what"]) + len(data["system"]) + sum(
        len(log["name"]) + len(log["text"]) for log in data["logs"])


def preview(data):
    parts = [f"Title: [Log] {data['summary']}", "", "What happened:", data["what"] or "(nothing written)", "",
             "This computer:", data["system"]]
    for log in data["logs"]:
        parts += ["", f"===== {log['name']} =====", log["text"]]
    return "\n".join(parts)


# --------------------------------------------------------------------------- the relay

def ready(timeout=15):
    """Whether the relay takes this add-on's logs. Asked first, so nobody writes a report that can't be sent."""
    request = urllib.request.Request(relay() + "switch/ready", headers=HEADERS)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read(4096)).get("ready") is True
    except (urllib.error.HTTPError, ValueError, AttributeError):
        return False                       # a relay from before this add-on was added
    except OSError:
        raise switch.AddonError("Can't reach the internet. Check the connection and try again.") from None


def send(data, timeout=60):
    """Sends collect()'s data. Returns the new issue's (number, address)."""
    request = urllib.request.Request(relay(), method="POST",
                                     data=json.dumps(data, ensure_ascii=False).encode("utf-8", "replace"),
                                     headers={**HEADERS, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            reply = json.loads(response.read())
        return int(reply["number"]), str(reply["url"])
    except urllib.error.HTTPError as error:
        try:
            message = json.loads(error.read()).get("error")
        except (ValueError, OSError, AttributeError):
            message = None
        raise switch.AddonError(message or f"The log was not taken (error {error.code}).") from None
    except (ValueError, KeyError, TypeError):
        raise switch.AddonError("The log service gave an answer that couldn't be read.") from None
    except OSError:
        raise switch.AddonError("The log could not be sent. Check the internet connection.") from None


def main(arguments):
    if arguments == ["ready"]:
        print("ready" if ready() else "not available yet")
        return 0
    if arguments == ["show"]:
        print(preview(collect("(title)", "")))
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
