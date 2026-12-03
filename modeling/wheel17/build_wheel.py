"""Assemble the tyre and steel rim into one binary glTF scene in memory."""

from .build_rim import add_rim
from .build_tyre import add_tyre, parse_tyre_options
from .glb import GLB

OUTPUT_NAME = "AT-265-70R17-continuous-assembled.glb"

if __name__ == "__main__":
    options = parse_tyre_options(__doc__)
    options.output.mkdir(parents=True, exist_ok=True)
    glb = GLB()
    add_tyre(glb, options.seed, options.font, options.wear)
    add_rim(glb)
    glb.save(options.output / OUTPUT_NAME)
