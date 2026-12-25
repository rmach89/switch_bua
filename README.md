# switch_bua

Nintendo Switch emulation for Batocera, built as a clone of the **Switch** entry in [Batocera Unofficial Add-ons (BUA)](https://github.com/batocera-unofficial-addons/batocera-unofficial-addons). It installs Eden, Eden PGO, Eden Nightly, Citron and Ryujinx, and adds each one to the **F1 menu** alongside the updater and an uninstaller.

```sh
curl -fsSL https://raw.githubusercontent.com/rmach89/switch_bua/main/install.sh | bash
```

Run it over SSH or from a terminal on Batocera. There are no prompts: it prints progress and installs everything. Requires Batocera 42 or later on x86_64, with userdata on ext4 or btrfs and at least 3 GB free.

## How BUA does it, and what this copies

BUA's `switch/switch.sh` runs Foclabroc's installer. That installer downloads Foclabroc's Switch pack ([foclabroc/New-batocera-switch](https://github.com/foclabroc/New-batocera-switch)), which contains:

- the EmulationStation system
- a launcher that works with both Batocera's old configgen and v44's batocera-launch
- the Eden and Ryujinx controller and config generators
- the config-app and Home Menu entries

It then runs his AppImage updater.

This add-on reproduces those steps. The pack is downloaded from Foclabroc's GitHub at install time, pinned to commit `ca1a2db`; nothing from it is copied into this repo. Emulators come from the same places his updater uses:

| Emulator | Source | Installed as |
|---|---|---|
| Eden / Eden PGO | `stable.eden-emu.dev` | `eden-emu.AppImage`, `eden-pgo.AppImage` |
| Eden Nightly | `nightly.eden-emu.dev` | `eden-nightly.AppImage` |
| Citron | `git.nextendo.network` (citron-nextendo nightly-linux) | `citron-emu.AppImage` |
| Ryujinx | `git.ryujinx.app` Ryubing Canary (latest); falls back to Foclabroc's 1.3.351 mirror, and uses his patched build on Steam Deck | `ryujinx-extracted/` |

All of these go in `/userdata/system/switch/appimages`.

## What's different from BUA / Foclabroc

- **F1 menu:** every installed emulator, **Switch Emulator Updater** and **Switch Uninstall**. Entries go in `/usr/share/applications`, the same as other BUA apps, and are restored from `custom.sh` at every boot.
- **F1 emulator entries** open the emulator without a game, using the same folders as your games, and they don't rewrite controller mappings.
- **Real uninstaller:** BUA's `switch_uninstall.sh` is an empty stub. Ours removes everything it added and keeps your games, keys, firmware and saves. `--purge` also deletes emulator settings and caches.
- **Your keys and firmware are never deleted.** Foclabroc's installer removes `/userdata/bios/switch` on every run.
- **Nintendo keys and firmware are never downloaded.** Put your own dumps in `/userdata/bios/switch/keys/prod.keys` and `/userdata/bios/switch/firmware/`.
- **`batocera.conf` is left alone apart from its own lines.** Foclabroc's installer deletes every `switch…` line.
- **Saves are moved before the pack touches them.** Old saves stored inside emulator folders are moved to `/userdata/saves/switch`, using the same layout as his restore step, after a `.tar` backup.
- **Reinstalling keeps downloaded emulators**, so it doesn't re-download about 1 GB.

## Uninstall

Use **Switch Uninstall** in the F1 menu or Ports, or over SSH:

```sh
curl -fsSL https://raw.githubusercontent.com/rmach89/switch_bua/main/uninstall.sh | bash
```

## Files

```
install.sh             install (curl | bash, or run from a checkout)
uninstall.sh           uninstall: keeps settings; --purge removes them
lib/install.sh         installer steps
lib/update.sh          emulator updater (--check shows versions)
lib/desktop.sh         F1 entries: write / restore (boot) / remove
lib/f1-launch.sh       opens an emulator from F1
lib/uninstall.sh       uninstaller
lib/gamelist.py        gamelist.xml editing (replaces xmlstarlet)
extra/*.png            icons
addon.conf.example     source overrides; copied to /userdata/system/switch-addon/addon.conf
```

## Credits

Switch pack, generators and update sources by **Foclabroc**, **DreamerCG** and **Spirit**. The BUA project is GPL-3.0.
