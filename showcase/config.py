"""读取片头配置（deck JSON）、合并预设、解析字体与调色板。"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
PRESET_DIR = ROOT / "showcase" / "presets"
FONT_DIR = ROOT / "showcase" / "fonts"

_WIN_FONTS = Path(r"C:\Windows\Fonts")
_FALLBACK_DIRS = [_WIN_FONTS, Path("/usr/share/fonts"), Path("/Library/Fonts")]


def hex_rgb(value: str) -> np.ndarray:
    h = str(value).strip().lstrip("#")
    if len(h) == 3:
        h = "".join(ch * 2 for ch in h)
    if len(h) != 6:
        raise ValueError(f"非法颜色值：{value!r}（应为 #RRGGBB）")
    return np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)], dtype=np.float32) / 255.0


def resolve_font(value: str | None) -> str | None:
    """把字体名解析为绝对路径：绝对路径 → 项目根 → showcase/fonts → 系统字体目录。"""
    if not value:
        return None
    p = Path(value)
    if p.is_absolute():
        return str(p) if p.exists() else None
    for base in (ROOT, FONT_DIR, *_FALLBACK_DIRS):
        cand = base / value
        if cand.exists():
            return str(cand)
    return None


def load_preset(name: str) -> dict:
    p = PRESET_DIR / f"{name}.json"
    if not p.exists():
        raise FileNotFoundError(f"预设不存在：{name}（可用：{', '.join(p.stem for p in sorted(PRESET_DIR.glob('*.json'))) }）")
    with open(p, "r", encoding="utf-8") as f:
        return json.load(f)


def list_presets() -> list[str]:
    return sorted(p.stem for p in PRESET_DIR.glob("*.json"))


def load_deck(path: str | Path) -> dict:
    p = Path(path)
    if not p.is_absolute():
        p = ROOT / p
    with open(p, "r", encoding="utf-8-sig") as f:
        deck = json.load(f)

    preset_name = deck.get("preset")
    if preset_name:
        preset = load_preset(preset_name)
        pal = dict(preset.get("palette", {}))
        pal.update(deck.get("palette", {}))
        deck["palette"] = pal
        fonts = dict(preset.get("fonts", {}))
        fonts.update(deck.get("fonts", {}))
        deck["fonts"] = fonts
        for k in ("transition_style", "transition_sec", "particles"):
            if k not in deck and k in preset:
                deck[k] = preset[k]
        deck["_preset"] = preset_name

    deck["palette"] = {k: hex_rgb(v) for k, v in deck.get("palette", {}).items()}
    # 模板引擎用 primary/secondary/accent，旧 de宝 用 amber/mint/cyan：互相补齐别名
    pal = deck["palette"]
    for a, b in (("primary", "amber"), ("secondary", "mint"), ("accent", "cyan")):
        if a not in pal and b in pal:
            pal[a] = pal[b]
        if b not in pal and a in pal:
            pal[b] = pal[a]
    deck["fonts"] = {k: (resolve_font(v) or v) for k, v in deck.get("fonts", {}).items()}
    deck["_path"] = str(p)
    return deck


def font_path(deck: dict, key: str) -> str:
    fonts = deck.get("fonts", {})
    return fonts.get(key) or fonts.get("cjk") or fonts.get("mono")
