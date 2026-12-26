/* SPDX-License-Identifier: GPL-2.0-or-later
 *
 * not-root.so: the Ryujinx (Emuendo) build refuses to start when it runs as root ("Ryujinx is not intended to be
 * run as administrator"). Batocera runs everything as root and has no other user, so Switch for Batocera loads this
 * library into that build only (LD_PRELOAD), and its "am I root?" question (geteuid) answers no. Nothing else
 * changes: the process keeps root's permissions, since the kernel never asks this function.
 *
 * Built without the C library, so it loads on any Batocera:
 *   gcc -O2 -fPIC -shared -nostdlib -o not-root.so not-root.c
 */
typedef unsigned int uid_t;

uid_t geteuid(void)
{
    return 1000;
}
