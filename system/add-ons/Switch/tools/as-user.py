#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Starts a program as user 1000 instead of root, for Ryujinx (Emuendo), which refuses to start as root ("Ryujinx
is not intended to be run as administrator"). Batocera runs everything as root and has no other user.

The program runs in its own user namespace, where root (uid 0) is mapped to 1000: every way of asking says "not
root", while files owned by root still look like its own, so it reads and writes them as before. Batocera has no
'unshare' tool, so this asks Linux directly. If the kernel refuses, the program starts as it is.

Usage: as-user.py <program> [arguments...]
"""
import ctypes
import os
import sys

CLONE_NEWUSER = 0x10000000
USER = 1000


def into_user_namespace():
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.unshare(CLONE_NEWUSER) != 0:
        raise OSError(ctypes.get_errno(), os.strerror(ctypes.get_errno()))
    for name, text in (("setgroups", "deny"), ("uid_map", f"{USER} 0 1"), ("gid_map", f"{USER} 0 1")):
        with open(f"/proc/self/{name}", "w") as file:
            file.write(text)


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    if os.geteuid() == 0:
        try:
            into_user_namespace()
        except OSError as error:
            print(f"as-user: could not leave root ({error}); starting as root", file=sys.stderr, flush=True)
    os.execvp(sys.argv[1], sys.argv[1:])


if __name__ == "__main__":
    main()
