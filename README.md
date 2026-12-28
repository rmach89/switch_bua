<p align="center">
  <img src="system/add-ons/Switch/assets/icon-switch.png" alt="Switch for Batocera" width="160">
</p>

<h1 align="center">Switch for Batocera</h1>

<p align="center">
  Adds a <b>Switch</b> system to Batocera's EmulationStation, running <b>Eden</b> (Stable, PGO and Nightly),
  <b>Ryujinx</b> and <b>NxEmu</b>, with <b>Citron Neo</b>, <b>Sudachi</b>, <b>Suyu</b> and
  <b>Yuzu</b> as optional extras. Games start through Batocera's own launcher, with per-game settings, automatic
  controllers, saves in <code>/userdata/saves</code>, and <b>Switch Manager</b> for updates, settings and
  uninstalling.
</p>

> [!IMPORTANT]
> This package includes **no games**. Use only games dumped from a console you own.

## Install (one command)

On Batocera (terminal or SSH):

```bash
curl -fsSL https://raw.githubusercontent.com/rmach89/switch_bua/main/install.sh | bash
```

It runs in plain text with no menus or questions: it installs the add-on, downloads the emulators, adds the F1
shortcuts and checks the computer. Then:

1. Restart EmulationStation (*Main menu > Quit > Restart EmulationStation*) so the Switch system and its options appear.
2. Put your games in `/userdata/roms/switch/`.

Controllers need no setup: the ones configured in Batocera are used.

Options go after `bash -s --`:

```bash
curl -fsSL https://raw.githubusercontent.com/rmach89/switch_bua/main/install.sh | bash -s -- --only eden_pgo,ryujinx   # only these
curl -fsSL https://raw.githubusercontent.com/rmach89/switch_bua/main/install.sh | bash -s -- --no-download             # no emulators yet
```

Running the command again repairs or updates an install. If an earlier Switch add-on is there (Foclabroc's pack
or an earlier version of this repo), its program files are replaced; its
emulator settings, saves and games are kept, and its emulator choices in `batocera.conf` are changed to this
add-on's names.

To uninstall (or use **Uninstall Switch** in Switch Manager):

```bash
curl -fsSL https://raw.githubusercontent.com/rmach89/switch_bua/main/uninstall.sh | bash
```

Your games, saves, mods, save backups, updates and DLC stay; add `bash -s -- --remove-settings` to also remove the
Switch options from `batocera.conf`.

**Installed from BUA or SBUA**, the add-on is updated and uninstalled there: Switch Manager leaves out **Update
everything** and **Uninstall Switch**, and still says when an update is available. Updating or reinstalling it there
also brings the installed emulators up to date. The installer reports the version to BUA's Updater, asks its
questions in BUA's window, and restarts EmulationStation at the end. On Team Pixel
Nostalgia's RGS build, which has its own Switch, the installer stops without changing anything (`--force` installs
anyway).

**Requirements:** Batocera on x86_64, a Vulkan graphics card, 8 GB of RAM or more, and userdata on ext4 or btrfs
(on exFAT saves stay in each emulator's own folder).

## Emulators

| Emulator | Builds (ES cores) | Source |
|---|---|---|
| **Eden** | Stable (`eden`), PGO (`eden_pgo`), Nightly (`eden_nightly`) | [stable.eden-emu.dev](https://stable.eden-emu.dev) / [nightly.eden-emu.dev](https://nightly.eden-emu.dev), else [git.eden-emu.dev](https://git.eden-emu.dev/eden-emu/eden). The Steam Deck, ROG Ally, x86-64-v3 or older-CPU build is picked for the computer. |
| **Ryujinx** | `ryujinx` | Canary: [ADEMOLA200/Ryujinx-Canary-Builds](https://github.com/ADEMOLA200/Ryujinx-Canary-Builds/releases), else [git.ryujinx.app](https://git.ryujinx.app/Ryubing/Canary). Stable: [git.ryujinx.app/ryubing/ryujinx](https://git.ryujinx.app/ryubing/ryujinx). |
| **NxEmu** | `nxemu` | [nxemu.com](https://www.nxemu.com/downloads.html): the stable release, or the development build |

**Optional**, from **Switch Manager > Optional emulators**. These are no longer developed:

| Emulator | Builds | Source |
|---|---|---|
| **Citron Neo** | `citron_neo` | Its last build, now that it is no longer developed: the `-v3` AppImage on Batocera's x86-64-v3 edition, otherwise the `-x86_64` one, checked against the sizes and SHA-256 sums in `citron-neo.json`. |
| **Sudachi** | `sudachi` | [TechDevangelist/Sudachi-AppImage](https://github.com/TechDevangelist/Sudachi-AppImage/releases): the `x86_64_v3` AppImage on Batocera's x86-64-v3 edition, otherwise the `x86_64` one. |
| **Suyu** | `suyu` | [suyu-emu/suyu-main](https://github.com/suyu-emu/suyu-main/releases/tag/v0.1.4) (v0.1.4) |
| **Yuzu** | Mainline (`yuzu`), Early Access (`yuzu_ea`) | `Yuzu_Linux_AiO.7z` on MediaFire (both from one archive; final versions) |

Builds are downloaded from those pages by the add-on, never bundled here, into
`/userdata/system/add-ons/Switch/emulators`. Downloads are checked (size, file type, and SHA-256 when GitHub
publishes one) before anything is replaced, and the previous build is kept in `update-backups/`.

## In EmulationStation

<p align="center"><img src="docs/es-switch-settings.png" alt="EmulationStation's Switch settings: emulator, core and the option sections" width="900"></p>

**Choosing the emulator.** Each emulator is an EmulationStation emulator of its own, with its builds as cores.

- **One game:** the game's *Advanced game options* > **EMULATOR**.
- **All games:** *Game settings > Per-system advanced configuration > Switch* > **EMULATOR**, or **Switch Manager >
  Settings > Default emulator** (the same setting).

**Options**, per game or for the whole system, in the same menus. Options left on default use whatever is set in the
emulator's own window, and a game's own choice wins over the system's.

| Emulators | Options |
|---|---|
| Eden, Citron Neo, Sudachi, Suyu, Yuzu | console mode, memory layout, language, region; graphics API, resolution, VSync, upscaling filter, FSR sharpness, anti-aliasing, aspect ratio; GPU and DMA accuracy, asynchronous shaders, disk shader cache, anisotropic filtering, ASTC, VRAM, video decoding, frame pacing, extended dynamic state; CPU accuracy, multicore, speed limit; mouse as a USB mouse |
| Ryujinx | console mode, memory, language, region, audio; graphics API, resolution, VSync, aspect ratio, anti-aliasing, upscaling filter, FSR sharpness; anisotropic filtering, shader cache, texture recompression, macro HLE; PPTC cache, memory manager |
| all | updates and DLC from `/userdata/updates_dlc/switch-content`, controllers (automatic or the emulator's own), controller type (Pro Controller or Dual Joy-Cons), and Batocera's power mode, CPU cores, TDP, platform profile and video mode |

Ryujinx only gets options its own `Config.json` already has, so a newer or older build never gets a
setting it doesn't know. Their options apply from the second start: the first start makes `Config.json`.

**Starting games.** A game starts through Batocera's own launcher (batocera-launch, or emulatorlauncher on Batocera
43 and older) with a small plug-in in `launcher/`. So **Hotkey + Start** ends the game, controllers are set up from
Batocera's controller settings player by player, and Batocera's power, TDP, CPU and video mode options apply. If
Batocera's launcher is missing or doesn't get to the game, the game starts directly with those applied by the
add-on. If a game doesn't start, EmulationStation shows why, with the log at
`/userdata/system/logs/switch-launch.log`.

**Updates and DLC** (`.nsp`, `.xci`, `.nsz`, `.xcz`) go in **`/userdata/updates_dlc/switch-content`** (`updates_dlc/switch-content`
on the network share): updates in **`updates/`**, DLC in **`dlc/`**. Unlike Xenia, nothing is installed from
there: with
**UPDATES AND DLC** on (the default), every emulator uses them where they are, so they are kept once for all of them
and stay out of EmulationStation's game list. Update and DLC files already in the games folder (told apart by the
title ID in their names, or an `[UPD]`/`[DLC]` tag) are moved to the right one by **Switch Manager > Settings > Updates and
DLC > Move them**.

**Saves** are kept in `/userdata/saves/switch`: `yuzu/` is shared by Eden, Citron Neo, Sudachi, Suyu and Yuzu, and
`ryujinx/` by Ryujinx, so a game's saves follow it between emulators of the same family. The
emulators' own save folders become links there, and saves already in an emulator are moved over the first time.
NxEmu keeps its own.

**Mods** are kept in one folder for every emulator, `/userdata/saves/switch/mods/<TITLE ID>/<mod name>/`
(with `exefs`, `romfs` or `cheats` inside), so a mod added once works in Eden, Citron Neo, Sudachi, Suyu, Yuzu and
Ryujinx. The emulators' own mod folders (`load` for the yuzu family, `mods/contents` for Ryujinx) become links there,
and mods already in an emulator are moved over the first time.

**Artwork:** Batocera's own scraper (*Main menu > Scraper*) handles the Switch system; ScreenScraper gives the most.

## F1 menu

<p align="center"><img src="docs/f1-menu.png" alt="F1 > Applications with the Switch shortcuts" width="720"></p>
<p align="center"><img src="docs/f1-open-eden-ryujinx.png" alt="Opening Eden or Ryujinx from F1 asks which build" width="720"></p>

**F1 > Applications** has one shortcut per installed emulator, each with the add-on's own picture, and **Switch
Manager**. Eden asks Stable, PGO or Nightly; Yuzu asks mainline or Early Access; Ryujinx asks Ryujinx or Ryujinx
(Emuendo) once online play is set up. Citron Neo, Sudachi, Suyu and Yuzu show up once installed from **Optional
emulators**. Opening an emulator there uses the same folders as your games, for its own settings or to install
updates and DLC.

**Switch Home Menu** (in EmulationStation's Switch Apps, with Eden installed) starts the default emulator on its home screen instead of its game list, without asking: the default build when it is an Eden build, otherwise the first Eden build installed (the home screen needs Eden).

The same entries are in EmulationStation's Switch list, in a **Switch Apps** folder at the top: one per installed
emulator, Switch Home Menu and Switch Manager, opened with the controller like a game (EmulationStation comes back when
the window closes), each with its own box art, logo and description. They are small `.switchapp` files in
`/userdata/roms/switch/Switch Apps`, kept in step with the F1 menu; their lines in the Switch `gamelist.xml` are kept
up to date (your games' lines are not touched; the first change keeps `gamelist.xml.switch-bak`). The folder is named
" Switch Apps" there, with a leading space, so it stays above the games. **Switch Manager > Settings > Switch Apps in
EmulationStation** chooses which entries it shows (untick all to turn the folder off); the F1 menu keeps them all.

Batocera rebuilds `/usr/share` at every boot, so a small service, `/userdata/system/services/switch`, links the
shortcuts back at startup. It only makes links to files in `/userdata`. If the shortcuts are missing after a reboot,
turn on **switch** in *Main menu > System settings > Services*.

## Switch Manager

<p align="center"><img src="docs/switch-manager.png" alt="Switch Manager's main menu" width="720"></p>
<p align="center"><img src="docs/switch-manager-submenus.png" alt="Switch Manager's Play together, Games and Tools menus" width="900"></p>

**F1 > Applications > Switch Manager** works with a controller as well as a mouse and keyboard: A goes ahead, B
cancels (and goes back from a sub-menu), X closes, Y does the window's extra button.

- **Update everything**: the add-on itself from this repo, then every installed emulator, on a progress bar.
  Not shown when installed from BUA or SBUA, which update it.
- **Optional emulators**: download or remove Citron Neo, Sudachi, Suyu, Yuzu and Yuzu Early Access.
- **Play together**:
  - **Online play (Emuendo)**: see below.
  - **Ryujinx: local wireless over the internet (LDN)**: a game's local wireless mode with Ryujinx players
    anywhere. On, off, or left to Ryujinx's own setting, with an optional server and passphrase (give friends the
    same passphrase to play only with them). Applied each time a game starts in Ryujinx.
  - **Eden rooms**: the same for Eden, through rooms. Lists the public lobby's rooms (players, game, password). Picking one fills it into the
    emulator's *Multiplayer > Direct Connect* and opens its window with your games listed; connect there, then
    start the game from that window so you stay in the room.
  - **Joy-Cons**: joins a left and a right Joy-Con into one controller, which EmulationStation and the emulators see
    as *Nintendo Switch Combined Joy-Cons* (the same controller joycond makes, so it is already known). Once on, it
    starts with Batocera; both Joy-Cons show player 1's light when joined.
- **Games**:
  - **Game patches**: 60 FPS, resolution, ultrawide and graphics patches for your games, with a controller. It lists
    the games on this computer that have patches (or **All games**); tick a game's patches to add them and untick to
    remove them. Patches are downloaded when you pick them, straight from the community collections:
    [StevensND](https://github.com/StevensND/switch-port-mods) ([UE4 60 FPS](https://github.com/StevensND/ue4-emuswitch-60fps)),
    [Kenji-NX](https://github.com/Kenji-NX/switch-pchtxt-mods), [Fl4sh9174](https://github.com/Fl4sh9174/Switch-Ultrawide-Mods),
    [theboy181](https://github.com/theboy181/switch-ptchtxt-mods), [Wollnashorn](https://github.com/Wollnashorn/switch-mods)
    and the [yuzu mod archive](https://github.com/yuzu-mirror/yuzu-mod-archive). An archive holding several patches
    (60 and 120 FPS, say) lets you pick which. They go into the shared mods folder, so they work in every emulator.
  - **Save backup**: back up games' saves to zips in `/userdata/saves/switch/backups`, put a backup back, or copy a
    game's save between the Eden-type emulators and Ryujinx (the game has to have been started once in the one it
    goes to). The save being replaced is always backed up first. **Automatic backups** (on by default) backs up
    the saves a game changed each time it closes, keeping the newest few of each game (5 unless you choose; backups
    made by hand are never deleted); turn it off or change how many are kept there.
  - **Clear shader cache**: per game and emulator, and optionally the graphics driver's. Use it when a game shows
    glitches after an emulator update.
- **Tools**:
  - **Check this computer**: CPU, graphics, memory, Batocera's launcher, installed emulators, the Switch system,
    games, saves, shortcuts and the boot service.
  - **Show the last game log**.
  - **Theme artwork**: Batocera's own themes have Switch artwork; themes you added in `/userdata/themes` may not.
    **Add** copies Batocera's Switch logo, console, controller and background into them, sized and named like that
    theme's art for the other Nintendo consoles (Wii U, Wii, GameCube, N64). Themes that already have Switch art are
    left alone; **Remove** takes out what it added. Uninstalling does that too.
  - **Move over from other add-ons**: finds saves, mods, installed updates and DLC, and settings left by other Switch
    add-ons (Foclabroc's pack, BUA's and SBUA's Switch add-ons, SX Mod Manager) and copies the ones you tick into this
    add-on's folders. Their folders stay as they are and nothing here is replaced; Ryujinx saves come over only while
    this add-on's Ryujinx has none, as Ryujinx keeps its own list of them.
- **Settings**: default emulator; emulator builds (Ryujinx Canary or Stable, NxEmu stable or development); updates and DLC; emulator updates when a game starts; Switch Apps in EmulationStation; window style.
- **Send to the developer** (also a button on the last game log): sends your logs and this computer's details as an
  issue on this repo, through a small relay, so no GitHub account is needed. You see everything before it's sent;
  logins, tokens, email and network addresses are blanked first, because the issue is public. It's for problems with
  this add-on: installing, updating, Switch Manager, controllers, the menus, or a game that doesn't start at all. A
  game that crashes, runs slowly or looks wrong belongs on that emulator's own page.
- **Uninstall Switch**: removes the add-on, the Switch system, the shortcuts and the emulators. Your games, saves,
  mods, save backups, updates and DLC (`updates_dlc`) and the emulators' own settings stay. It asks whether to remove your Switch options from `batocera.conf` too.
  Not shown when installed from BUA or SBUA, which uninstall it.

From the command line:

```bash
python3 /userdata/system/add-ons/Switch/Switch-Updater.py --check
python3 /userdata/system/add-ons/Switch/Switch-Updater.py --update
python3 /userdata/system/add-ons/Switch/Switch-Updater.py --install-missing --only sudachi,yuzu
bash /userdata/system/add-ons/Switch/Uninstall-Switch.sh [--keep-emulators] [--remove-settings]
```

`updater.conf` in the add-on folder holds the channels, the daily update check and the sources; a direct link
(`<build>_url=`) replaces a build's source, for when a project moves.

## Online play (Emuendo)

[Emuendo](https://emuendo.duckdns.org/setup) is a private online server for Mario Kart 8 Deluxe, Super Smash Bros.
Ultimate and Splatoon 2 through Ryujinx, created and hosted by **Klova5** for friends and family. It works by invite.

**Switch Manager > Play together > Online play (Emuendo)** runs Emuendo's own setup, downloaded from the Emuendo server each time so
it is always the host's current one. It runs in Switch Manager's own windows, no terminal: its steps on the
progress bar, its questions as buttons, lists and text boxes. Choose *On this screen* (the invite code, name and
email need a keyboard) or *From my phone* (it shows an address to open on a phone or PC on the same network, and
closes when the setup page says you're done). The setup:

- asks for your invite code, or sends an invite request (name and email) for the host to approve;
- installs the **Ryujinx (Emuendo)** build in `emulators/ryujinx_emuendo`, next to the regular Ryujinx, which keeps
  updating as usual. Both use the same Ryujinx folder, so games, saves and settings are shared;
- points that build at the server and starts Emuendo's small background helper (a Batocera service).

In EmulationStation pick **Ryujinx (Emuendo)** for those games: *Advanced game options > Emulator > ryujinx_emuendo*.
It starts with Ryujinx's guest internet access on. Run the setup again to update the build, refresh your access,
check and fix, change your player name, send the host a problem report, or remove Emuendo. Uninstalling Switch
removes Emuendo as well. If the server can't be reached, a copy of `Emuendo-Setup.py` in `/userdata/system` is used.

## Credits

Built on [Switch 2 for Batocera](https://github.com/rmach89/Switch-2-for-Batocera): the launcher hand-off, Switch
Manager, controller and settings handling come from it. The emulators belong to their own projects.
Huge thanks to **Klova5** for Emuendo: the server, its Ryujinx build and its setup are his work, and online play
here exists because of it. This add-on only runs his setup.
Game patches reads the mod collections the way [SX Mod Manager](https://github.com/schwatter/sx-mod-manager) by
**schwatter** does (MIT License), and the patches themselves are the work of their authors.
