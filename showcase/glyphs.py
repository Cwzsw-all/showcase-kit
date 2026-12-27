"""把文字 / 图片 / SVG 栅格化成点云（用于粒子 Logo 与图标采样）。"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
_CACHE = ROOT / "out" / ".cache"

_EDGE_CANDIDATES = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
]


def _sample_mask(mask: np.ndarray, n: int, rng: np.random.Generator, world_width: float,
                 z_spread: float, jitter: float, threshold: int):
    """从 0..255 灰度/透明度掩码采样 n 个粒子，返回 (pos[N,3], u[N], (世界宽, 世界高))。"""
    H, W = mask.shape
    ys, xs = np.nonzero(mask > threshold)
    if len(xs) == 0:
        xs = np.array([W // 2], dtype=np.int64)
        ys = np.array([H // 2], dtype=np.int64)
    pick = rng.integers(0, len(xs), int(n))
    px = xs[pick].astype(np.float32) + rng.uniform(-jitter, jitter, int(n)).astype(np.float32)
    py = ys[pick].astype(np.float32) + rng.uniform(-jitter, jitter, int(n)).astype(np.float32)
    scale = world_width / float(W)
    x = (px - W / 2.0) * scale
    y = (H / 2.0 - py) * scale
    z = rng.normal(0.0, z_spread, int(n)).astype(np.float32)
    u = np.clip(px / float(W), 0.0, 1.0).astype(np.float32)
    pos = np.stack([x, y, z], axis=1).astype(np.float32)
    return pos, u, (W * scale, H * scale)


def sample_text_cloud(
    text: str,
    font_path: str,
    font_size: int,
    n: int,
    rng: np.random.Generator,
    world_width: float,
    z_spread: float = 0.12,
    jitter: float = 1.2,
    threshold: int = 70,
):
    """返回 (positions[N,3], u[N] 横向 0..1 渐变参数, (宽,高) 世界尺寸)。"""
    font = ImageFont.truetype(font_path, int(font_size))
    bbox = font.getbbox(text)
    tw = max(1, bbox[2] - bbox[0])
    th = max(1, bbox[3] - bbox[1])
    pad = 8
    W = tw + pad * 2
    H = th + pad * 2
    img = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(img)
    d.text((pad - bbox[0], pad - bbox[1]), text, font=font, fill=255)
    mask = np.asarray(img)
    return _sample_mask(mask, n, rng, world_width, z_spread, jitter, threshold)


def _svg_to_png(svg_path: Path, size: int = 1024) -> Path:
    """把 SVG 转成 PNG：优先 cairosvg，其次用本机 Edge 无头截图，结果缓存在 out/.cache。"""
    _CACHE.mkdir(parents=True, exist_ok=True)
    out_png = _CACHE / f"{svg_path.stem}-{int(svg_path.stat().st_mtime)}.png"
    if out_png.exists():
        return out_png
    try:
        import cairosvg  # type: ignore
        cairosvg.svg2png(url=str(svg_path), write_to=str(out_png), output_width=size, output_height=size)
        return out_png
    except Exception:
        pass
    edge = shutil.which("msedge") or next((p for p in _EDGE_CANDIDATES if Path(p).exists()), None)
    if not edge:
        raise RuntimeError(f"无法转换 SVG（{svg_path}）：未安装 cairosvg 且未找到 Edge，请改用 PNG logo")
    cmd = [
        edge, "--headless=new", "--disable-gpu", "--hide-scrollbars",
        f"--window-size={size},{size}", f"--screenshot={out_png}", svg_path.resolve().as_uri(),
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
    if not out_png.exists():
        raise RuntimeError(f"SVG 转 PNG 失败：{svg_path}")
    return out_png


def sample_image_cloud(
    image_path: str | Path,
    n: int,
    rng: np.random.Generator,
    world_width: float,
    z_spread: float = 0.10,
    jitter: float = 1.2,
    threshold: int = 70,
):
    """把 PNG/JPG/WebP/SVG 图形采样成点云：有透明通道用 alpha，否则用亮度。"""
    p = Path(image_path)
    if not p.is_absolute():
        p = ROOT / p
    if not p.exists():
        raise FileNotFoundError(f"logo 图片不存在：{p}")
    if p.suffix.lower() == ".svg":
        p = _svg_to_png(p)
    img = Image.open(p).convert("RGBA")
    arr = np.asarray(img)
    alpha = arr[..., 3]
    if int(alpha.min()) < 250 and int((alpha > threshold).sum()) > 0:
        mask = alpha
    else:
        rgb = arr[..., :3].astype(np.float32)
        mask = (rgb.max(axis=2) * 0.9 + rgb.mean(axis=2) * 0.1).astype(np.uint8)
    ys, xs = np.nonzero(mask > threshold)
    if len(xs) > 0:
        x0, x1 = int(xs.min()), int(xs.max()) + 1
        y0, y1 = int(ys.min()), int(ys.max()) + 1
        mask = mask[y0:y1, x0:x1]
    return _sample_mask(mask, n, rng, world_width, z_spread, jitter, threshold)


def sample_logo_cloud(logo, deck: dict, font_size: int, n: int, rng: np.random.Generator,
                      world_width: float, z_spread: float = 0.12):
    """统一 logo 规格：字符串按文字处理；dict 支持 {"text"} / {"image"} / {"svg"}。"""
    from .config import font_path
    if isinstance(logo, str):
        logo = {"text": logo}
    logo = logo or {}
    if logo.get("image"):
        return sample_image_cloud(logo["image"], n, rng, world_width, z_spread)
    if logo.get("svg"):
        return sample_image_cloud(logo["svg"], n, rng, world_width, z_spread)
    text = logo.get("text", "LOGO")
    font_key = logo.get("font", "cjk_bold")
    fp = font_path(deck, font_key)
    if not fp:
        raise RuntimeError(f"找不到字体：{font_key}")
    return sample_text_cloud(text, fp, int(logo.get("font_size", font_size)), n, rng, world_width, z_spread=z_spread)
