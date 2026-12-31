#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""The numbers each yuzu-family emulator uses for the choices they number differently. EmulationStation keeps a
choice by its name (2x, fsr, stretch...), so it means the same in every emulator; yuzu-settings.py writes the
number of the build that starts. Read from each emulator's own source or program."""

EDEN_FILTERS = ("nearest", "bilinear", "bicubic", "gaussian", "lanczos", "scaleforce", "fsr", "area", "zerotangent",
                "bspline", "mitchell", "spline1", "mmpx")
SGSR = ("sgsr", "sgsr_edge")
EDEN_RESOLUTIONS = ("0.25x", "0.5x", "0.75x", "1x", "1.25x", "1.5x", "2x", "3x", "4x", "5x", "6x", "7x", "8x")
ASPECTS = ("16_9", "4_3", "21_9", "16_10")


def numbered(*names):
    return {name: str(number) for number, name in enumerate(names)}


EDEN = {
    "yuzu_resolution": numbered(*EDEN_RESOLUTIONS),
    "yuzu_scaling_filter": numbered(*EDEN_FILTERS),
    "yuzu_anti_aliasing": numbered("none", "fxaa", "smaa"),
    "yuzu_aspect_ratio": numbered(*ASPECTS, "stretch"),
    "yuzu_gpu_accuracy": numbered("low", "medium", "high"),
}
EDEN_NIGHTLY = {**EDEN, "yuzu_scaling_filter": numbered(*EDEN_FILTERS, *SGSR),
                "yuzu_gpu_accuracy": numbered("low", "high")}
CITRON = {
    "yuzu_resolution": numbered("0.25x", "0.5x", "0.75x", "1x", "1.5x", "2x", "3x", "4x", "5x", "6x", "7x", "8x",
                                "1.25x", "1.75x"),
    "yuzu_scaling_filter": numbered("nearest", "bilinear", "bicubic", "gaussian", "scaleforce", "scalefx", "lanczos",
                                    "fsr", "fsr2", "crt_easymode", "crt_royale", "cas"),
    "yuzu_anti_aliasing": numbered("none", "fxaa", "smaa", "taa"),
    "yuzu_aspect_ratio": numbered(*ASPECTS, "32_9", "stretch"),
    "yuzu_gpu_accuracy": numbered("low", "medium", "high", "extreme"),
}
SUYU = {**EDEN_NIGHTLY, "yuzu_aspect_ratio": numbered(*ASPECTS, "32_9", "stretch")}
YUZU = {
    "yuzu_resolution": numbered("0.5x", "0.75x", "1x", "1.5x", "2x", "3x", "4x", "5x", "6x", "7x", "8x"),
    "yuzu_scaling_filter": numbered("nearest", "bilinear", "bicubic", "gaussian", "scaleforce", "fsr"),
    "yuzu_anti_aliasing": numbered("none", "fxaa", "smaa"),
    "yuzu_aspect_ratio": numbered(*ASPECTS, "stretch"),
    # Yuzu's lowest is called Normal
    "yuzu_gpu_accuracy": {"low": "0", "high": "1", "extreme": "2"},
}
VALUES = {"eden": EDEN, "eden_pgo": EDEN, "eden_nightly": EDEN_NIGHTLY, "citron_neo": CITRON, "suyu": SUYU,
          "sudachi": YUZU, "yuzu": YUZU, "yuzu_ea": YUZU}

# Options an emulator doesn't have
MISSING = {
    "citron_neo": {"yuzu_backend", "yuzu_dma_accuracy", "yuzu_vram_usage", "yuzu_frame_pacing"},  # Vulkan only
    **{build: {"yuzu_dma_accuracy", "yuzu_frame_pacing", "yuzu_dyna_state"} for build in ("sudachi", "yuzu", "yuzu_ea")},
}
# Options an emulator keeps under another name
KEYS = {"citron_neo": {"yuzu_dyna_state": ("Renderer", "extended_dynamic_state")}}

# Before, every emulator's menu had these numbers (Eden's), kept in batocera.conf as they are
OLD_NUMBERS = {
    "yuzu_resolution": EDEN_RESOLUTIONS,
    "yuzu_scaling_filter": (*EDEN_FILTERS, *SGSR, "fsr"),
    "yuzu_anti_aliasing": ("none", "fxaa", "smaa"),
    "yuzu_aspect_ratio": (*ASPECTS, "stretch"),
    "yuzu_gpu_accuracy": ("low", "high"),
}


def named(option, value):
    """A choice's name; an old number becomes the name its menu showed."""
    names = OLD_NUMBERS.get(option)
    if names and value.isdigit() and int(value) < len(names):
        return names[int(value)]
    return value


def number(build, option, value):
    """What to write for a choice in this build's settings, or None when it doesn't have that option or choice."""
    if option in MISSING.get(build, ()):
        return None
    if option == "yuzu_backend" and VALUES.get(build) is YUZU:
        return "1" if value == "1" else "0"  # its OpenGL kinds are another setting
    table = VALUES.get(build, EDEN).get(option)
    return table.get(named(option, value)) if table else value
