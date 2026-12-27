#!/usr/bin/env python3
"""distillwire icon: signal wire with nodes and a distilled drop.
Professional yellow-grey: matte #0f0f0f, yellow #c9a227, greys.
Vector source: icon.svg in the same directory.
Needs Pillow (build time only): pip install pillow
Writes icon.png (512) and icon.ico (multi-size) next to this file.
"""
import os

from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
S = 512
img = Image.new("RGBA", (S, S), (15, 15, 15, 255))
d = ImageDraw.Draw(img, "RGBA")
d.rounded_rectangle([8, 8, 504, 504], radius=84, outline=(51, 51, 51, 255), width=6)
for y in (150, 230, 310):
    d.line([(130, y), (382, y)], fill=(85, 85, 85, 255), width=10)
d.line([(256, 110), (256, 330)], fill=(160, 160, 160, 255), width=9)
for y, col in [(150, (201, 162, 39, 255)), (230, (232, 232, 232, 255)),
               (310, (201, 162, 39, 255))]:
    d.ellipse([256 - 20, y - 20, 256 + 20, y + 20], fill=col)
d.polygon([(256, 352), (216, 420), (296, 420)], fill=(201, 162, 39, 255))
d.ellipse([206, 394, 306, 482], fill=(201, 162, 39, 255))
img.save(os.path.join(HERE, "icon.png"))
img.save(os.path.join(HERE, "icon.ico"),
         sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64),
                (128, 128), (256, 256)])
print("icon.png + icon.ico erzeugt")
