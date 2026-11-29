#!/usr/bin/env python3
"""Atomic Blender pipeline for campus.fish.koi_gold (UT_Fish_KoiGold)."""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import TASK_DIR, run_fish_species

DEFAULT_GLB_OUT = os.path.join(TASK_DIR, "outputs/web/assets/campus/fish/koi_gold.glb")
DEFAULT_RENDER_OUT = os.path.join(TASK_DIR, "outputs/renders/campus/fish_koi_gold_showcase.png")

SPECIES_SPEC = {'key': 'koi_gold', 'name': 'UT_Fish_KoiGold', 'mat_name': 'UT_Mat_Fish_KoiGold', 'length': 0.52, 'width_ratio': 0.205, 'height_ratio': 0.222, 'tail_frac': 0.245, 'is_koi': True, 'coat_weight': 0.56}


def main():
    run_fish_species(SPECIES_SPEC, DEFAULT_GLB_OUT, DEFAULT_RENDER_OUT)


if __name__ == "__main__":
    main()
