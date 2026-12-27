"""QA：关键帧拼图（contact sheet）。"""
from __future__ import annotations

from pathlib import Path

from PIL import Image


def contact_sheet(paths, out_path: str | Path, cols: int = 4, thumb_w: int = 480, gap: int = 10):
    imgs = [Image.open(p).convert("RGB") for p in paths]
    if not imgs:
        return None
    w, h = imgs[0].size
    th = int(round(thumb_w * h / w))
    rows = (len(imgs) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * thumb_w + (cols + 1) * gap, rows * th + (rows + 1) * gap), (10, 14, 22))
    for i, im in enumerate(imgs):
        r, c = divmod(i, cols)
        sheet.paste(im.resize((thumb_w, th), Image.LANCZOS), (gap + c * (thumb_w + gap), gap + r * (th + gap)))
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path)
    return out_path
