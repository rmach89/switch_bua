# The Switch add-on as an emulator for emulatorlauncher (Batocera 43 and older).
# SPDX-License-Identifier: GPL-2.0-or-later
import os

from ... import Command
from ..Generator import Generator


class SwitchaddonGenerator(Generator):

    def getHotkeysContext(self):
        return {"name": "switch", "keys": {"exit": os.environ["SWITCH_STOP"]}}

    def generate(self, system, rom, playersControllers, *_):
        environment = {}
        try:
            from configgen.controller import generate_sdl_game_controller_config
            environment["SDL_GAMECONTROLLERCONFIG"] = generate_sdl_game_controller_config(playersControllers)
        except Exception:
            # this version has another function for it; the emulator then uses its own mappings
            pass
        return Command.Command(array=["python3", os.environ["SWITCH_SCRIPT"], "run"], env=environment)

    def supportsInternalBezels(self):
        # Switch games fill the screen
        return True

    def getInGameRatio(self, *_):
        return 16 / 9
