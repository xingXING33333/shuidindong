# -*- coding: utf-8 -*-
"""生成应用图标 icon.ico"""
import os
from PIL import Image, ImageDraw

S = 4
N = 64 * S


def gradient(size, top, bot):
    img = Image.new("RGB", (size, size), top)
    d = ImageDraw.Draw(img)
    for y in range(size):
        t = y / max(1, size - 1)
        d.line([(0, y), (size, y)], fill=(int(top[0] + (bot[0] - top[0]) * t),
                                          int(top[1] + (bot[1] - top[1]) * t),
                                          int(top[2] + (bot[2] - top[2]) * t)))
    return img


img = Image.new("RGBA", (N, N), (0, 0, 0, 0))
grad = gradient(N, (66, 156, 255), (20, 98, 210))
mask = Image.new("L", (N, N), 0)
ImageDraw.Draw(mask).rounded_rectangle([0, 0, N - 1, N - 1], radius=int(N * 0.235), fill=255)
img.paste(grad, (0, 0), mask)

d = ImageDraw.Draw(img)
cx, cy = N / 2, N * 0.545
r = N * 0.19
# 水滴
d.ellipse([cx - r, cy - r * 0.55, cx + r, cy + r * 1.45], fill=(255, 255, 255, 255))
d.polygon([(cx, cy - N * 0.30), (cx - r * 0.92, cy + r * 0.35), (cx + r * 0.92, cy + r * 0.35)],
          fill=(255, 255, 255, 255))
# 高光
d.ellipse([cx - r * 0.55, cy + r * 0.25, cx - r * 0.1, cy + r * 0.85], fill=(198, 226, 255, 255))

img = img.resize((256, 256), Image.LANCZOS)
out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "icon.ico")
img.save(out, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
img.save(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "icon_preview.png"))
print("saved", out)
