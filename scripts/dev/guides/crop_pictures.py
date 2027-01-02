"""Cuts screenshots and saves them as WebP for the guides (docs/guides.md, "Taking the pictures").

    uv run --with pillow python scripts/dev/guides/crop_pictures.py jobs.json

jobs.json is a list of {"src": "<screenshot.png>", "box": [left, top, width, height], "dest": "<picture.webp>"}.
A relative path is taken from the repository's root; the box is what markers.js printed as `crop`.
"""

import json
import pathlib
import sys

from PIL import Image

ROOT = pathlib.Path(__file__).resolve().parents[3]


def path(text: str) -> pathlib.Path:
    place = pathlib.Path(text)
    return place if place.is_absolute() else ROOT / place


jobs = json.loads(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8"))
for job in jobs:
    image = Image.open(path(job["src"])).convert("RGB")
    left, top, width, height = job["box"]
    dest = path(job["dest"])
    dest.parent.mkdir(parents=True, exist_ok=True)
    cut = image.crop((left, top, left + width, top + height))
    cut.save(dest, "WEBP", quality=82, method=6)
    print(f"{dest.name}: {cut.width}x{cut.height}, {dest.stat().st_size // 1024} kB")
