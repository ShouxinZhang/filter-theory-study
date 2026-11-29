#!/usr/bin/env python3
"""Rebuild the deck using its published source archive, e.g. --out ./deck."""
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

root = Path(__file__).resolve().parents[2]
relative = Path('resources/metal-deck/downloads/metal-deck-source.zip')
archive = next((p for p in (root/relative, root/'outputs/web'/relative) if p.is_file()), None)
if archive is None:
    raise SystemExit('Missing published source archive: ' + str(relative))
with TemporaryDirectory(prefix='metal-deck-source-') as work:
    with ZipFile(archive) as source:
        source.extractall(work)
    raise SystemExit(subprocess.run([sys.executable, str(Path(work)/'build_deck.py'), *sys.argv[1:]]).returncode)
