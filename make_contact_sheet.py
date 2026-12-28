# -*- coding: utf-8 -*-
"""
make_contact_sheet.py —— 把各角色的预览图拼成一张总览图（带中文标签）

用法:
    python make_contact_sheet.py <预览图根目录> <输出png> [每行张数]
"""
import os
import sys
import glob

from PIL import Image, ImageDraw, ImageFont

src_dir = sys.argv[1]
out_path = sys.argv[2]
cols = int(sys.argv[3]) if len(sys.argv) > 3 else 6

THUMB_W, THUMB_H = 230, 314
PAD = 8
LABEL_H = 30
BG = (32, 34, 38)
CARD = (48, 51, 56)
FG = (232, 234, 238)


def find_font(size):
    for path in (r"C:\Windows\Fonts\msyh.ttc",
                 r"C:\Windows\Fonts\msyhbd.ttc",
                 r"C:\Windows\Fonts\simhei.ttf",
                 r"C:\Windows\Fonts\simsun.ttc"):
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                continue
    return ImageFont.load_default()


font = find_font(17)
font_small = find_font(14)

# 收集：每个目录下的 *_preview.png
# 标签用文件名而不是目录名 —— 一个目录里可能有两个模型（如"阿贝多"里有主模型和技能模型）
items = []
for root, _dirs, names in os.walk(src_dir):
    for n in sorted(names):
        if n.endswith("_preview.png"):
            label = n[:-len("_preview.png")]
            items.append((label, os.path.join(root, n)))
items.sort()

if not items:
    raise SystemExit(f"没找到预览图: {src_dir}")

rows = (len(items) + cols - 1) // cols
sheet_w = cols * (THUMB_W + PAD) + PAD
sheet_h = rows * (THUMB_H + LABEL_H + PAD) + PAD + 46

sheet = Image.new("RGB", (sheet_w, sheet_h), BG)
draw = ImageDraw.Draw(sheet)

title = f"PMX -> FBX  batch conversion preview   ({len(items)} models)"
draw.text((PAD + 6, 13), title, fill=FG, font=font)

for i, (label, path) in enumerate(items):
    r, c = divmod(i, cols)
    x = PAD + c * (THUMB_W + PAD)
    y = 46 + PAD + r * (THUMB_H + LABEL_H + PAD)

    draw.rectangle([x, y, x + THUMB_W, y + THUMB_H + LABEL_H], fill=CARD)

    try:
        im = Image.open(path).convert("RGB")
        im.thumbnail((THUMB_W - 4, THUMB_H - 4), Image.LANCZOS)
        sheet.paste(im, (x + (THUMB_W - im.width) // 2,
                         y + (THUMB_H - im.height) // 2))
    except Exception as e:
        draw.text((x + 8, y + 8), f"ERR {e}", fill=(255, 120, 120), font=font_small)

    tw = draw.textlength(label, font=font)
    draw.text((x + (THUMB_W - tw) / 2, y + THUMB_H + 6), label, fill=FG, font=font)

sheet.save(out_path)
print(f"[sheet] 已生成 {out_path}  ({sheet_w}x{sheet_h}, {len(items)} 张)")
