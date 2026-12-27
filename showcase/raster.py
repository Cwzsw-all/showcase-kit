"""纯 CPU 粒子软光栅：加色 splat、低分辨率辉光、文字叠加、色调映射。"""
from __future__ import annotations

import os

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont


def box_blur(img: np.ndarray, r: int) -> np.ndarray:
    if r <= 0:
        return img
    out = img.astype(np.float32, copy=False)
    for axis in (0, 1):
        pad = [(0, 0)] * out.ndim
        pad[axis] = (r, r)
        p = np.pad(out, pad, mode="edge")
        cs = np.cumsum(p, axis=axis, dtype=np.float32)
        n = out.shape[axis]
        zero_shape = list(cs.shape)
        zero_shape[axis] = 1
        cs = np.concatenate([np.zeros(zero_shape, dtype=np.float32), cs], axis=axis)
        hi = [slice(None)] * out.ndim
        lo = [slice(None)] * out.ndim
        hi[axis] = slice(2 * r + 1, 2 * r + 1 + n)
        lo[axis] = slice(0, n)
        out = (cs[tuple(hi)] - cs[tuple(lo)]) / float(2 * r + 1)
    return out


def upsample(arr: np.ndarray, W: int, H: int) -> np.ndarray:
    h, w, c = arr.shape
    if (w, h) == (W, H):
        return arr
    out = np.empty((H, W, c), dtype=np.float32)
    for k in range(c):
        im = Image.fromarray(np.ascontiguousarray(arr[..., k], dtype=np.float32), mode="F")
        out[..., k] = np.asarray(im.resize((W, H), Image.BILINEAR), dtype=np.float32)
    return out


class Renderer:
    def __init__(self, deck: dict, W: int, H: int):
        self.deck = deck
        self.W, self.H = int(W), int(H)
        self.pal = deck["palette"]
        # 辉光缓冲保持与 1080p 相同的相对模糊尺度：4K 时降采样 8 倍
        self.glow_scale = 4 * max(1, int(round(self.H / 1080.0)))
        self._fonts = {}
        for k, p in deck.get("fonts", {}).items():
            if p and os.path.exists(p):
                self._fonts[k] = p
        self._font_cache = {}
        self._sprites = {}

        yy = np.linspace(0.0, 1.0, self.H, dtype=np.float32)[:, None]
        xx = np.linspace(-1.0, 1.0, self.W, dtype=np.float32)[None, :]
        halo = np.exp(-(((xx * 0.85) ** 2 + ((yy - 0.42) * 1.55) ** 2)) * 1.7).astype(np.float32)
        bg = self.pal["bg"]
        deep = self.pal.get("deep", bg)
        base = bg[None, None, :] * (0.85 + 0.30 * yy[..., None]) + deep[None, None, :] * (0.55 * halo[..., None])
        self.bg_base = base.astype(np.float32)

        r2 = xx ** 2 + ((yy * 2.0 - 1.0) * 0.82) ** 2
        self.vignette = np.clip(1.0 - 0.45 * (r2 ** 1.1), 0.22, 1.0).astype(np.float32)[..., None]
        self.scan = np.where((np.arange(self.H) % 2) == 0, 1.0, 0.97).astype(np.float32)[:, None, None]

    # ---------- 文字 ----------
    def font(self, key: str, size: int):
        k = (key, int(size))
        if k not in self._font_cache:
            path = self._fonts.get(key) or next(iter(self._fonts.values()))
            self._font_cache[k] = ImageFont.truetype(path, int(size))
        return self._font_cache[k]

    def sprite(self, text: str, font: str = "cjk_bold", size: int = 48, color=(1, 1, 1),
               tracking: float = 0.0, glow: int = 10, glow_gain: float = 0.8):
        color = np.asarray(color, dtype=np.float32)
        key = (text, font, int(size), tuple(np.round(color, 4)), round(float(tracking), 2), int(glow), round(float(glow_gain), 2))
        if key in self._sprites:
            return self._sprites[key]
        f = self.font(font, int(size))
        pad = int(max(8, glow * 3))
        if tracking:
            widths = [f.getlength(ch) for ch in text] or [0.0]
            total = sum(widths) + tracking * max(0, len(text) - 1)
            asc, desc = f.getmetrics()
            w = max(1, int(np.ceil(total)) + pad * 2)
            h = max(1, asc + desc + pad * 2)
            img = Image.new("L", (w, h), 0)
            d = ImageDraw.Draw(img)
            x = float(pad)
            for ch, cw in zip(text, widths):
                d.text((x, pad), ch, font=f, fill=255)
                x += cw + tracking
        else:
            bbox = f.getbbox(text)
            if bbox is None:
                bbox = (0, 0, max(1, int(f.getlength(text) or 1)), int(size))
            tw = max(1, bbox[2] - bbox[0])
            th = max(1, bbox[3] - bbox[1])
            img = Image.new("L", (tw + pad * 2, th + pad * 2), 0)
            d = ImageDraw.Draw(img)
            d.text((pad - bbox[0], pad - bbox[1]), text, font=f, fill=255)
        core = np.asarray(img, dtype=np.float32) / 255.0
        if glow > 0:
            blurred = img.filter(ImageFilter.GaussianBlur(radius=float(glow)))
            gl = np.asarray(blurred, dtype=np.float32) / 255.0
        else:
            gl = np.zeros_like(core)
        spr = {"rgb": color, "core": core, "glow": gl, "glow_gain": float(glow_gain)}
        self._sprites[key] = spr
        return spr

    def draw(self, canvas: np.ndarray, spr: dict, x: float, y: float, opacity: float = 1.0, anchor: str = "ct",
             backdrop: float = 0.0):
        if opacity <= 0.002:
            return
        h, w = spr["core"].shape
        if anchor == "ct":
            x -= w * 0.5
        elif anchor == "cc":
            x -= w * 0.5
            y -= h * 0.5
        elif anchor == "cb":
            x -= w * 0.5
            y -= h
        elif anchor == "rt":
            x -= w
        elif anchor == "rm":
            x -= w
            y -= h * 0.5
        x = int(round(x))
        y = int(round(y))
        x0 = max(0, x)
        y0 = max(0, y)
        x1 = min(self.W, x + w)
        y1 = min(self.H, y + h)
        if x1 <= x0 or y1 <= y0:
            return
        sx0 = x0 - x
        sy0 = y0 - y
        core = spr["core"][sy0:sy0 + (y1 - y0), sx0:sx0 + (x1 - x0)]
        gl = spr["glow"][sy0:sy0 + (y1 - y0), sx0:sx0 + (x1 - x0)]
        if backdrop > 0.0:
            fw = max(1.0, h * 0.45)
            fh = max(1.0, h * 0.28)
            fx = np.clip(np.minimum(np.arange(w), w - 1 - np.arange(w)) / fw, 0.0, 1.0)
            fy = np.clip(np.minimum(np.arange(h), h - 1 - np.arange(h)) / fh, 0.0, 1.0)
            mask = np.outer(fy, fx)[sy0:sy0 + (y1 - y0), sx0:sx0 + (x1 - x0)]
            canvas[y0:y1, x0:x1] *= (1.0 - backdrop * mask)[..., None]
        a = core + gl * spr["glow_gain"]
        canvas[y0:y1, x0:x1] += (a * opacity)[..., None] * spr["rgb"][None, None, :]

    def rect(self, canvas: np.ndarray, x: float, y: float, w: float, h: float, color, opacity: float = 1.0):
        if opacity <= 0.002:
            return
        x0 = max(0, int(round(x)))
        y0 = max(0, int(round(y)))
        x1 = min(self.W, int(round(x + w)))
        y1 = min(self.H, int(round(y + h)))
        if x1 <= x0 or y1 <= y0:
            return
        canvas[y0:y1, x0:x1] += np.asarray(color, dtype=np.float32)[None, None, :] * opacity

    # ---------- 粒子 ----------
    def new_canvas(self) -> np.ndarray:
        return self.bg_base.copy()

    def new_glow(self) -> np.ndarray:
        gs = self.glow_scale
        return np.zeros((self.H // gs, self.W // gs, 3), dtype=np.float32)

    def splat(self, canvas: np.ndarray, xs: np.ndarray, ys: np.ndarray, cols: np.ndarray,
              weights: np.ndarray, glow_buf: np.ndarray | None = None, glow_boost: float = 1.0):
        W, H = self.W, self.H
        m = (xs >= 0) & (xs < W) & (ys >= 0) & (ys < H) & (weights > 0)
        if not np.any(m):
            return
        x = xs[m].astype(np.int32)
        y = ys[m].astype(np.int32)
        c = (cols[m] * weights[m][:, None]).astype(np.float32)
        np.add.at(canvas.reshape(-1, 3), y * W + x, c)
        if glow_buf is not None:
            gs = self.glow_scale
            gw = W // gs
            gh = H // gs
            gx = np.clip(x // gs, 0, gw - 1)
            gy = np.clip(y // gs, 0, gh - 1)
            np.add.at(glow_buf.reshape(-1, 3), gy * gw + gx, c * glow_boost)

    def bloom(self, glow_buf: np.ndarray, passes: int = 2, radius: int = 1) -> np.ndarray:
        g = glow_buf
        for _ in range(passes):
            g = box_blur(g, radius)
        return upsample(g, self.W, self.H)

    # ---------- 输出 ----------
    def finish(self, canvas: np.ndarray, frame_idx: int = 0, exposure: float = 1.42, grain: float = 0.016) -> np.ndarray:
        c = canvas * self.vignette
        c *= self.scan
        out = 1.0 - np.exp(-c * max(0.0, exposure))
        out = np.power(np.clip(out, 0.0, 1.0), 1.0 / 1.08, dtype=np.float32)
        if grain > 0 and exposure > 0.01:
            rng = np.random.default_rng(7717 + int(frame_idx))
            out += (rng.random((self.H, self.W, 1), dtype=np.float32) - 0.5) * grain
        return (np.clip(out, 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)
