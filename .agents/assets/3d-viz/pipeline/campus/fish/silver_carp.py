#!/usr/bin/env python3
"""Atomic Blender pipeline for campus.fish.silver_carp (UT_Fish_SilverCarp)."""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import TASK_DIR, run_fish_species

DEFAULT_GLB_OUT = os.path.join(TASK_DIR, "outputs/web/assets/campus/fish/silver_carp.glb")
DEFAULT_RENDER_OUT = os.path.join(TASK_DIR, "outputs/renders/campus/fish_silver_carp_showcase.png")

SPECIES_SPEC = {'key': 'silver_carp', 'name': 'UT_Fish_SilverCarp', 'mat_name': 'UT_Mat_Fish_SilverCarp', 'length': 0.4, 'width_ratio': 0.142, 'height_ratio': 0.218, 'tail_frac': 0.25, 'is_koi': False, 'coat_weight': 0.6}


def main():
    run_fish_species(SPECIES_SPEC, DEFAULT_GLB_OUT, DEFAULT_RENDER_OUT)


if __name__ == "__main__":
    main()
