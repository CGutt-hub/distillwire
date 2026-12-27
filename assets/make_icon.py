#!/usr/bin/env python3
"""distillwire icon: signal wire with nodes and a distilled drop inside a
pointed (gothic) arch. Matte black #0a0a0c, gold #c9a227, copper #b87333,
silver #c7c9d1. Vector source: icon.svg in the same directory.
Needs Pillow (build time only): pip install pillow
Writes icon.png (512) and icon.ico (multi-size) next to this file.
"""
import os

from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
S = 512
img = Image.new("RGBA", (S, S), (10, 10, 12, 255))
d = ImageDraw.Draw(img, "RGBA")
# pointed arch frame
arch = [(256, 28), (360, 110), (436, 200), (436, 484), (76, 484),
        (76, 200), (152, 110)]
d.line(arch + [arch[0]], fill=(201, 162, 39, 255), width=10, joint="curve")
# signal wire
d.line([(256, 110), (256, 330)], fill=(199, 201, 209, 255), width=8)
for y, col in [(150, (184, 115, 51, 255)), (225, (201, 162, 39, 255)),
               (300, (199, 201, 209, 255))]:
    d.ellipse([256 - 17, y - 17, 256 + 17, y + 17], fill=col)
    d.line([(150, y), (362, y)], fill=(43, 43, 49, 255), width=5)
# distilled drop
d.polygon([(256, 352), (216, 420), (296, 420)], fill=(201, 162, 39, 255))
d.ellipse([216, 392, 296, 452], fill=(201, 162, 39, 255))
img.save(os.path.join(HERE, "icon.png"))
img.save(os.path.join(HERE, "icon.ico"),
         sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64),
                (128, 128), (256, 256)])
print("icon.png + icon.ico erzeugt")
