#!/usr/bin/env python3
"""Atomic Blender pipeline for campus.fish.koi_red_white (UT_Fish_KoiRedWhite)."""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import TASK_DIR, run_fish_species

DEFAULT_GLB_OUT = os.path.join(TASK_DIR, "outputs/web/assets/campus/fish/koi_red_white.glb")
DEFAULT_RENDER_OUT = os.path.join(TASK_DIR, "outputs/renders/campus/fish_koi_red_white_showcase.png")

SPECIES_SPEC = {'key': 'koi_rw', 'name': 'UT_Fish_KoiRedWhite', 'mat_name': 'UT_Mat_Fish_KoiRedWhite', 'length': 0.58, 'width_ratio': 0.215, 'height_ratio': 0.228, 'tail_frac': 0.24, 'is_koi': True, 'coat_weight': 0.3}


def main():
    run_fish_species(SPECIES_SPEC, DEFAULT_GLB_OUT, DEFAULT_RENDER_OUT)


if __name__ == "__main__":
    main()
