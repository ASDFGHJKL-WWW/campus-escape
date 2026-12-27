# -*- coding: utf-8 -*-
"""生成游戏图标 icon.ico（纯 PIL 程序化绘制，不依赖外部素材）"""
import math
from PIL import Image, ImageDraw, ImageFilter

S = 256
img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(img)

# 圆角深色底
d.rounded_rectangle([4, 4, S - 5, S - 5], radius=44, fill=(11, 13, 20, 255))
d.rounded_rectangle([4, 4, S - 5, S - 5], radius=44, outline=(46, 50, 66, 255), width=3)

# 手电筒光锥（从底部中央向上扩散）
cone = Image.new("L", (S, S), 0)
cd = ImageDraw.Draw(cone)
apex = (S // 2, S - 34)
cd.polygon([(apex[0], apex[1]), (S // 2 - 104, 22), (S // 2 + 104, 22)], fill=255)
cone = cone.filter(ImageFilter.GaussianBlur(13))
warm = Image.new("RGBA", (S, S), (255, 226, 150, 0))
warm.putalpha(cone.point(lambda p: int(p * 0.62)))
img = Image.alpha_composite(img, warm)
d = ImageDraw.Draw(img)

# 光锥里的高瘦人影
fig = Image.new("RGBA", (S, S), (0, 0, 0, 0))
fd = ImageDraw.Draw(fig)
cx = S // 2
fd.polygon([(cx - 26, 92), (cx + 26, 92), (cx + 40, 216), (cx - 40, 216)],
           fill=(6, 6, 9, 255))
fd.ellipse([cx - 24, 44, cx + 24, 98], fill=(9, 9, 13, 255))
# 乱发
for i in range(-7, 8):
    fd.line([(cx + i * 6, 46), (cx + i * 9, 118)], fill=(5, 5, 8, 235), width=5)
# 手臂
fd.line([(cx - 26, 104), (cx - 52, 176)], fill=(6, 6, 9, 255), width=9)
fd.line([(cx + 26, 104), (cx + 52, 176)], fill=(6, 6, 9, 255), width=9)
img = Image.alpha_composite(img, fig)
d = ImageDraw.Draw(img)

# 两只发光的眼睛
glow = Image.new("L", (S, S), 0)
gd = ImageDraw.Draw(glow)
gd.ellipse([cx - 26, 62, cx - 4, 82], fill=180)
gd.ellipse([cx + 4, 62, cx + 26, 82], fill=180)
glow = glow.filter(ImageFilter.GaussianBlur(7))
eg = Image.new("RGBA", (S, S), (240, 238, 220, 0))
eg.putalpha(glow)
img = Image.alpha_composite(img, eg)
d = ImageDraw.Draw(img)
d.ellipse([cx - 19, 66, cx - 10, 77], fill=(246, 244, 228, 255))
d.ellipse([cx + 10, 66, cx + 19, 77], fill=(246, 244, 228, 255))

# 底部手电筒
d.rounded_rectangle([cx - 11, S - 40, cx + 11, S - 16], radius=5,
                    fill=(84, 86, 96, 255), outline=(38, 40, 48, 255))
d.rounded_rectangle([cx - 13, S - 46, cx + 13, S - 38], radius=3,
                    fill=(226, 214, 176, 255))

img.save("icon.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48),
                            (64, 64), (128, 128), (256, 256)])
img.resize((256, 256)).save("icon_preview.png")
print("icon.ico written")
