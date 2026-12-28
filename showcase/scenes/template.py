"""通用模板引擎：由 deck JSON 驱动 terminal / logo / graph / metrics / outro 五类场景 + 四种转场。

与 debao_intro.py 的旧引擎并存：旧引擎保持 de宝 成片逐像素一致，新项目一律走本模板引擎。
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
from PIL import Image

from ..camera import CameraPath
from ..glyphs import sample_logo_cloud
from ..raster import Renderer
from ..timeline import clamp01, ramp, window
from .debao_intro import Cloud

STYLES = {
    "morph_flow":   dict(ang=(0.80, 1.70), shrink=(1.45, 2.35), stagger=0.36, arc=0.55, lift=(-0.25, 0.95), r_out=(0.30, 0.95)),
    "scatter_wave": dict(ang=(0.15, 0.55), shrink=(1.80, 2.80), stagger=0.50, arc=0.95, lift=(-0.70, 1.00), r_out=(0.40, 1.20)),
    "orbit":        dict(ang=(1.50, 2.60), shrink=(0.90, 1.35), stagger=0.30, arc=0.25, lift=(-0.10, 0.45), r_out=(0.20, 0.70)),
    "dissolve":     dict(ang=(0.05, 0.25), shrink=(1.10, 1.55), stagger=0.45, arc=0.35, lift=(0.25, 1.30), r_out=(0.35, 1.00)),
}


class TemplateIntro:
    def __init__(self, deck: dict, W: int, H: int):
        self.deck = deck
        self.W, self.H = int(W), int(H)
        self.s = self.H / 1080.0
        self.r = Renderer(deck, W, H)
        self.pal = deck["palette"]
        self.acts = deck["acts"]
        self.total = float(deck["duration"])
        self.TRANS = float(deck.get("transition_sec", 2.0))
        self.fade_out = bool(deck.get("fade_out", True))
        style_name = deck.get("transition_style", "morph_flow")
        if style_name not in STYLES:
            raise ValueError(f"未知转场风格：{style_name}（可选：{', '.join(STYLES)}）")
        self.style_name = style_name
        self.style = STYLES[style_name]
        base_n = int(deck.get("particles", 18000))
        self.N = int(round(base_n * (self.H / 1080.0) ** 2))
        self.clouds = {}
        for i, a in enumerate(self.acts):
            self.clouds[a["id"]] = self._build_cloud(a, i)
        for k, c in self.clouds.items():
            c.name = k
        self._pairs = {}
        self._build_stars()
        self._build_camera()

    # ---------- 颜色 ----------
    def _c(self, name):
        return self.pal[name]

    # ---------- 云团构建 ----------
    def _make_star(self, n, spread, gain, seed):
        rng = np.random.default_rng(seed)
        x = rng.normal(0.0, 8.5 * spread, n)
        y = rng.normal(0.0, 4.8 * spread, n)
        z = rng.uniform(-16.0, 4.0, n)
        m = rng.random(n) < 0.32
        r = 2.2 + np.abs(rng.normal(0.0, 3.6 * spread, n))
        th = rng.uniform(0.0, 2.0 * np.pi, n)
        x = np.where(m, np.cos(th) * r, x)
        y = np.where(m, np.sin(th) * r * 0.62, y)
        z = np.where(m, rng.uniform(-4.0, 1.0, n), z)
        pos = np.stack([x, y, z], axis=1).astype(np.float32)
        cols = np.empty((n, 3), dtype=np.float32)
        cols[:] = self._c("muted") * 0.55
        pick = rng.random(n)
        cols[pick < 0.25] = self._c("white") * 0.8
        cols[(pick >= 0.25) & (pick < 0.45)] = self._c("primary") * 0.75
        cols[(pick >= 0.45) & (pick < 0.65)] = self._c("secondary") * 0.7
        cols[(pick >= 0.65) & (pick < 0.78)] = self._c("accent") * 0.7
        return Cloud(pos, cols, gain=gain, seed=seed + 100)

    def _logo_points(self, n, logo, world_width, seed, z_spread, c_from="primary", c_to="secondary"):
        rng = np.random.default_rng(seed)
        pos, u, _ = sample_logo_cloud(logo, self.deck, 420, n, rng, world_width, z_spread=z_spread)
        col = self._c(c_from)[None, :] * (1.0 - u[:, None]) + self._c(c_to)[None, :] * u[:, None]
        m = rng.random(n) < 0.10
        col[m] = col[m] * 0.45 + self._c("white")[None, :] * 0.55
        col = col * rng.uniform(0.75, 1.15, (n, 1)).astype(np.float32)
        return pos.astype(np.float32), col.astype(np.float32)

    def _make_logo(self, act: dict, idx: int) -> Cloud:
        logo = act.get("logo", {"text": act.get("text", "LOGO")})
        seed = int(act.get("seed", 7 + idx * 97))
        pos, col = self._logo_points(
            self.N, logo, float(act.get("world_width", 5.6)), seed, 0.12,
            act.get("color_from", "primary"), act.get("color_to", "secondary"),
        )
        base = pos.copy()
        base[:, 1] += float(act.get("shift_y", 0.35))

        def anim(t: float) -> np.ndarray:
            p = base.copy()
            p[:, 2] += 0.07 * np.sin(base[:, 0] * 1.6 + t * 1.4)
            p[:, 1] += 0.015 * np.sin(base[:, 0] * 0.9 - t * 1.1)
            return p

        return Cloud(pos, col, gain=float(act.get("gain", 0.95)), anim=anim, seed=seed + 200)

    def _make_graph(self, act: dict, idx: int) -> Cloud:
        rng = np.random.default_rng(int(act.get("seed", 11 + idx * 97)))
        nodes = act["nodes"]
        edges = act["edges"]
        N = self.N
        n_nodes = int(N * 0.40)
        n_edges = int(N * 0.50)
        n_dust = N - n_nodes - n_edges
        pos = np.zeros((N, 3), dtype=np.float32)
        col = np.zeros((N, 3), dtype=np.float32)
        centers = {}
        colors = {}
        for nd in nodes:
            centers[nd["id"]] = np.asarray(nd["pos"], dtype=np.float32)
            colors[nd["id"]] = self._c(nd.get("color", "primary"))

        per = max(1, n_nodes // len(nodes))
        i = 0
        for nd in nodes:
            cnt = per if i + per <= n_nodes else n_nodes - i
            if cnt <= 0:
                break
            c = centers[nd["id"]]
            g = rng.normal(0.0, 0.16, (cnt, 3)).astype(np.float32)
            g[:, 2] *= 0.7
            rr = np.abs(rng.normal(0.0, 0.22, cnt)).astype(np.float32)
            th = rng.uniform(0.0, 2.0 * np.pi, cnt).astype(np.float32)
            halo = np.stack([np.cos(th) * rr, np.sin(th) * rr * 0.8, rng.normal(0.0, 0.08, cnt)], axis=1).astype(np.float32)
            pos[i:i + cnt] = c[None, :] + g + halo
            col[i:i + cnt] = colors[nd["id"]][None, :] * rng.uniform(0.7, 1.15, (cnt, 1)).astype(np.float32)
            i += cnt
        while i < n_nodes:
            nd = nodes[i % len(nodes)]
            pos[i] = centers[nd["id"]] + rng.normal(0.0, 0.2, 3).astype(np.float32)
            col[i] = colors[nd["id"]] * 0.9
            i += 1

        e_idx = n_nodes
        e_end = n_nodes + n_edges
        per_e = max(1, n_edges // max(1, len(edges)))
        edge_parts = []
        for (a, b) in edges:
            cnt = per_e if e_idx + per_e <= e_end else e_end - e_idx
            if cnt <= 0:
                break
            pa, pb = centers[a], centers[b]
            u0 = rng.random(cnt).astype(np.float32)
            base = pa[None, :] * (1.0 - u0[:, None]) + pb[None, :] * u0[:, None]
            jit = rng.normal(0.0, 0.045, (cnt, 3)).astype(np.float32)
            pos[e_idx:e_idx + cnt] = base + jit
            cc = colors[a][None, :] * (1.0 - u0[:, None]) + colors[b][None, :] * u0[:, None]
            cc = cc * 0.85 + self._c("white")[None, :] * 0.15
            col[e_idx:e_idx + cnt] = cc.astype(np.float32)
            spd = rng.uniform(0.10, 0.22, cnt).astype(np.float32)
            edge_parts.append((e_idx, e_idx + cnt, pa, pb, u0, spd, jit))
            e_idx += cnt
        while e_idx < e_end:
            pos[e_idx] = pos[n_nodes]
            col[e_idx] = col[n_nodes]
            e_idx += 1

        pos[e_end:] = np.stack(
            [rng.normal(0.0, 4.2, n_dust), rng.normal(0.0, 2.6, n_dust), rng.uniform(-4.0, 2.0, n_dust)], axis=1
        ).astype(np.float32)
        col[e_end:] = self._c("muted")[None, :] * 0.5

        base_pos = pos.copy()

        def anim(t: float) -> np.ndarray:
            p = base_pos.copy()
            p[:, 0] += 0.018 * np.sin(t * 1.3 + base_pos[:, 1] * 1.1)
            p[:, 1] += 0.018 * np.sin(t * 1.1 + base_pos[:, 0] * 1.3)
            for (s0, s1, pa, pb, u0, spd, jit) in edge_parts:
                u = (u0 + spd * t) % 1.0
                p[s0:s1] = pa[None, :] * (1.0 - u[:, None]) + pb[None, :] * u[:, None] + jit
            return p

        return Cloud(pos, col, gain=float(act.get("gain", 0.82)), anim=anim, seed=int(act.get("seed", 11 + idx * 97)) + 300)

    def _make_metrics(self, act: dict, idx: int) -> Cloud:
        seed = int(act.get("seed", 23 + idx * 97))
        rng = np.random.default_rng(seed)
        N = self.N
        ring = act.get("ring", {"rx": 3.05, "ry": 0.62, "y": 1.02, "z": -0.5})
        ribbon = act.get("ribbon", {"x": 3.3, "y": -0.30, "amp": 0.10, "freq": 2.0, "z": 0.25})
        n_logo = int(N * 0.62)
        n_ring = int(N * 0.13) if ring else 0
        n_rib = int(N * 0.13) if ribbon else 0
        n_dust = N - n_logo - n_ring - n_rib
        pos = np.zeros((N, 3), dtype=np.float32)
        col = np.zeros((N, 3), dtype=np.float32)

        logo = act.get("logo", {"text": act.get("text", "LOGO")})
        logo_y = float(act.get("logo_y", 1.02))
        lp, lc = self._logo_points(
            n_logo, logo, float(act.get("logo_width", 3.7)), seed + 1, 0.08,
            act.get("color_from", "primary"), act.get("color_to", "secondary"),
        )
        pos[:n_logo] = lp
        pos[:n_logo, 1] += logo_y
        col[:n_logo] = lc

        if n_ring:
            a = rng.uniform(0.0, 2.0 * np.pi, n_ring).astype(np.float32)
            rr = rng.uniform(0.96, 1.04, n_ring).astype(np.float32)
            x = np.cos(a) * float(ring["rx"]) * rr
            y = float(ring.get("y", logo_y)) + np.sin(a) * float(ring["ry"]) * rr
            z = float(ring.get("z", -0.5)) + rng.normal(0.0, 0.05, n_ring).astype(np.float32)
            pos[n_logo:n_logo + n_ring] = np.stack([x, y, z], axis=1)
            w = (np.cos(a) + 1.0) * 0.5
            col[n_logo:n_logo + n_ring] = (
                self._c("primary")[None, :] * (1.0 - w[:, None]) + self._c("secondary")[None, :] * w[:, None]
            ) * rng.uniform(0.5, 0.9, (n_ring, 1)).astype(np.float32)

        s0 = n_logo + n_ring
        if n_rib:
            rx_half = float(ribbon.get("x", 3.3))
            rx = rng.uniform(-rx_half, rx_half, n_rib).astype(np.float32)
            ry = float(ribbon.get("y", -0.30)) + float(ribbon.get("amp", 0.10)) * np.sin(rx * float(ribbon.get("freq", 2.0))) \
                + rng.normal(0.0, 0.035, n_rib).astype(np.float32)
            rz = rng.normal(0.0, float(ribbon.get("z", 0.25)), n_rib).astype(np.float32)
            pos[s0:s0 + n_rib] = np.stack([rx, ry, rz], axis=1)
            u = np.clip((rx + rx_half) / (2.0 * rx_half), 0.0, 1.0)
            col[s0:s0 + n_rib] = (
                self._c("secondary")[None, :] * (1.0 - u[:, None]) + self._c("primary")[None, :] * u[:, None]
            ) * 0.9

        d0 = s0 + n_rib
        pos[d0:] = np.stack(
            [rng.normal(0.0, 5.0, n_dust), rng.normal(0.0, 2.8, n_dust), rng.uniform(-5.0, 3.0, n_dust)], axis=1
        ).astype(np.float32)
        col[d0:] = self._c("muted")[None, :] * 0.45

        base = pos.copy()

        def anim(t: float) -> np.ndarray:
            p = base.copy()
            p[:n_logo, 2] += 0.05 * np.sin(base[:n_logo, 0] * 1.8 + t * 1.5)
            p[:n_logo, 1] += 0.012 * np.sin(t * 1.2 + base[:n_logo, 0])
            if n_rib:
                p[s0:s0 + n_rib, 1] += 0.05 * np.sin(base[s0:s0 + n_rib, 0] * 2.2 + t * 2.0)
            return p

        return Cloud(pos, col, gain=float(act.get("gain", 0.95)), anim=anim, seed=seed + 400)

    def _make_echo(self, act: dict, idx: int) -> Cloud:
        """把目标页截图里的标题/图片/卡片区域采样成彩色粒子，落位后与真实页面像素对齐。"""
        seed = int(act.get("seed", 41 + idx * 97))
        rng = np.random.default_rng(seed)
        cfg = act["echo"]
        img_path = Path(cfg["image"])
        if not img_path.is_absolute():
            img_path = Path(__file__).resolve().parent.parent.parent / img_path
        rects_path = Path(cfg["rects"])
        if not rects_path.is_absolute():
            rects_path = Path(__file__).resolve().parent.parent.parent / rects_path
        arr = np.asarray(Image.open(img_path).convert("RGB"), dtype=np.float32) / 255.0
        H0, W0 = arr.shape[:2]
        rects = json.loads(rects_path.read_text(encoding="utf-8")).get("rects", [])
        lum = arr.max(axis=2) * 0.9 + arr.mean(axis=2) * 0.1
        # 区域类型图：1 卡片/正文 2 图片 3 SVG 4 大标题 5 图片/SVG 外框
        kindmap = np.zeros((H0, W0), dtype=np.uint8)
        kind_code = {"card": 1, "image": 2, "svg": 3, "title": 4}
        thr = float(cfg.get("threshold", 0.30))
        mode = cfg.get("mode", "bright")
        lift = float(cfg.get("lift", 0.0))
        bg = np.median(arr.reshape(-1, 3), axis=0).astype(np.float32)
        for r in rects:
            x0 = max(0, int(r["x"]))
            y0 = max(0, int(r["y"]))
            x1 = min(W0, int(r["x"] + r["w"]))
            y1 = min(H0, int(r["y"] + r["h"]))
            if x1 <= x0 or y1 <= y0:
                continue
            kind = r.get("kind", "card")
            km = kind_code.get(kind, 1)
            region = kindmap[y0:y1, x0:x1]
            if mode == "difference":
                diff = np.abs(arr[y0:y1, x0:x1] - bg[None, None, :]).max(axis=2)
                m = diff > thr
            else:
                m = lum[y0:y1, x0:x1] > thr
            region[m & (region < km)] = km
            if kind in ("image", "svg") and r.get("frame", True) and (x1 - x0) > 8 and (y1 - y0) > 8:
                bw = 2
                kindmap[y0:y0 + bw, x0:x1] = 5
                kindmap[y1 - bw:y1, x0:x1] = 5
                kindmap[y0:y1, x0:x0 + bw] = 5
                kindmap[y0:y1, x1 - bw:x1] = 5

        n_echo = int(self.N * 0.82)
        n_dust = self.N - n_echo
        pos = np.zeros((self.N, 3), dtype=np.float32)
        col = np.zeros((self.N, 3), dtype=np.float32)
        gain = np.full(self.N, 0.32, dtype=np.float32)

        ys_all, xs_all = np.nonzero(kindmap > 0)
        if len(xs_all) > 0:
            kinds = kindmap[ys_all, xs_all]
            w_lut = np.array([0.0, 0.55, 2.2, 2.2, 3.0, 1.25], dtype=np.float64)
            g_lut = np.array([0.0, 0.74, 0.98, 0.98, 1.18, 0.78], dtype=np.float32)
            cand_w = w_lut[kinds]
            cand_w = cand_w / cand_w.sum()
            pick = rng.choice(len(xs_all), size=n_echo, p=cand_w)
            px = xs_all[pick].astype(np.float32) + rng.uniform(-0.8, 0.8, n_echo).astype(np.float32)
            py = ys_all[pick].astype(np.float32) + rng.uniform(-0.8, 0.8, n_echo).astype(np.float32)
            # 目标相机 (0,0,10) fov 42 在 z=0 平面上的像素→世界映射
            k = (H0 * 0.5) / math.tan(math.radians(42.0) * 0.5) / 10.0
            pos[:n_echo, 0] = (px - W0 * 0.5) / k
            pos[:n_echo, 1] = (H0 * 0.5 - py) / k
            pos[:n_echo, 2] = rng.normal(0.0, 0.015, n_echo).astype(np.float32)
            base = arr[ys_all[pick], xs_all[pick]]
            if lift > 0.0:
                base = np.power(np.clip(base, 0.0, 1.0), lift)
                c_arr = np.clip(base * 1.18 + 0.03, 0.0, 1.0)
            else:
                c_arr = np.clip(base * 1.22 + 0.04, 0.0, 1.0)
            pk = kinds[pick]
            border_col = self._c("secondary") * 0.62
            c_arr = np.where((pk == 5)[:, None], border_col[None, :], c_arr)
            col[:n_echo] = c_arr.astype(np.float32)
            gain[:n_echo] = g_lut[pk]
        else:
            pos[:n_echo] = np.stack(
                [rng.normal(0.0, 5.0, n_echo), rng.normal(0.0, 2.8, n_echo), rng.uniform(-4.0, 2.0, n_echo)], axis=1
            ).astype(np.float32)
            col[:n_echo] = self._c("white") * 0.6

        if n_dust > 0:
            pos[n_echo:] = np.stack(
                [rng.normal(0.0, 5.5, n_dust), rng.normal(0.0, 3.1, n_dust), rng.uniform(-5.0, 2.0, n_dust)], axis=1
            ).astype(np.float32)
            col[n_echo:] = self._c("muted")[None, :] * 0.45

        base_pos = pos.copy()

        def anim(t: float) -> np.ndarray:
            p = base_pos.copy()
            p[:n_echo, 2] += 0.012 * np.sin(base_pos[:n_echo, 0] * 1.3 + t * 1.8)
            return p

        return Cloud(pos, col, gain=gain, anim=anim, seed=seed + 500)

    def _build_cloud(self, act: dict, idx: int) -> Cloud:
        t = act.get("type")
        if t == "terminal":
            return self._make_star(self.N, float(act.get("spread", 1.0)), float(act.get("gain", 0.30)), int(act.get("seed", 1 + idx * 13)))
        if t == "logo":
            return self._make_logo(act, idx)
        if t == "graph":
            return self._make_graph(act, idx)
        if t == "metrics":
            return self._make_metrics(act, idx)
        if t == "echo":
            return self._make_echo(act, idx)
        if t == "outro":
            return self._make_star(self.N, float(act.get("spread", 1.15)), float(act.get("gain", 0.30)), int(act.get("seed", 31 + idx * 13)))
        raise ValueError(f"未知场景类型：{t}")

    def _build_stars(self):
        rng = np.random.default_rng(404)
        n = max(160, int(round(700 * (self.H / 1080.0) ** 2)))
        th = rng.uniform(0.0, 2.0 * np.pi, n)
        ph = np.arccos(rng.uniform(-0.6, 0.6, n))
        r = rng.uniform(18.0, 42.0, n)
        x = np.sin(ph) * np.cos(th) * r
        y = np.sin(ph) * np.sin(th) * r * 0.6
        z = np.cos(ph) * r
        self.star_pos = np.stack([x, y, z], axis=1).astype(np.float32)
        self.star_phase = rng.uniform(0.0, 2.0 * np.pi, n).astype(np.float32)
        self.star_col = np.where(
            rng.random((n, 1)) < 0.5,
            self._c("white")[None, :] * 0.7,
            self._c("muted")[None, :] * 0.6,
        ).astype(np.float32)
        self.star_gain = 0.55

    def _build_camera(self):
        keys = self.deck.get("camera")
        if keys:
            self.cam_path = CameraPath([(float(k[0]), k[1], k[2], float(k[3]) if len(k) > 3 else 42.0) for k in keys])
            return
        zs = [12.8, 10.8, 9.6, 10.4, 9.8, 11.4]
        xs = [0.0, 0.0, 0.10, 1.35, 0.0, 0.0]
        ys = [0.15, 0.10, 0.10, 0.28, 0.08, 0.0]
        ks = []
        for i, a in enumerate(self.acts):
            j = min(i, len(zs) - 1)
            ks.append((float(a["start"]), (xs[j], ys[j], zs[j]), (0.0, 0.0, 0.0), 42.0))
        j = min(len(self.acts) - 1, len(zs) - 1)
        ks.append((float(self.acts[-1]["end"]), (xs[j], ys[j], zs[j]), (0.0, 0.0, 0.0), 42.0))
        self.cam_path = CameraPath(ks)

    # ---------- 云团选择与形态过渡 ----------
    def _pick(self, t: float):
        acts = self.acts
        half = self.TRANS * 0.5
        idx = len(acts) - 1
        for i, a in enumerate(acts):
            if a["start"] <= t < a["end"]:
                idx = i
                break
        a = acts[idx]
        if idx + 1 < len(acts) and t >= a["end"] - half:
            s = (t - (a["end"] - half)) / self.TRANS
            return self.clouds[a["id"]], self.clouds[acts[idx + 1]["id"]], float(s)
        if idx > 0 and t < a["start"] + half:
            prev = acts[idx - 1]
            s = (t - (prev["end"] - half)) / self.TRANS
            return self.clouds[prev["id"]], self.clouds[a["id"]], float(s)
        return self.clouds[a["id"]], None, 0.0

    def _pair(self, a_id: str, b_id: str) -> dict:
        key = (a_id, b_id)
        if key in self._pairs:
            return self._pairs[key]
        A, B = self.clouds[a_id], self.clouds[b_id]
        n = A.pos.shape[0]
        order_a = np.argsort(A.pos[:, 0], kind="stable")
        order_b = np.argsort(B.pos[:, 0], kind="stable")
        idx_b = np.empty(n, dtype=np.int32)
        idx_b[order_a] = order_b
        rank = np.empty(n, dtype=np.float32)
        rank[order_a] = np.linspace(0.0, 1.0, n, dtype=np.float32)
        wave = np.clip(0.74 * rank + 0.26 * A.delay, 0.0, 1.0).astype(np.float32)
        seq = [a["id"] for a in self.acts]
        style_key = sum(ord(c) for c in self.style_name) * 131
        rng = np.random.default_rng(5000 + style_key + 37 * seq.index(a_id) + 7 * seq.index(b_id))
        st = self.style
        data = {
            "idx_b": idx_b,
            "wave": wave,
            "r_out": rng.uniform(st["r_out"][0], st["r_out"][1], n).astype(np.float32),
            "j1": rng.normal(0.0, 1.0, (n, 3)).astype(np.float32),
            "j2": rng.normal(0.0, 1.0, (n, 3)).astype(np.float32),
            "ang": rng.uniform(st["ang"][0], st["ang"][1], n).astype(np.float32),
            "lift": rng.uniform(st["lift"][0], st["lift"][1], n).astype(np.float32),
            "shrink": rng.uniform(st["shrink"][0], st["shrink"][1], n).astype(np.float32),
            "arc": rng.uniform(-1.0, 1.0, n).astype(np.float32),
        }
        self._pairs[key] = data
        return data

    def _morph(self, A: Cloud, B: Cloud, t: float, s: float):
        d = self._pair(A.name, B.name)
        st = self.style
        n = self.N
        posA = A.animate(t)
        posB = B.animate(t)[d["idx_b"]]
        colB = B.col[d["idx_b"]]
        wave = d["wave"]

        stagger = st["stagger"]
        p = np.clip((s - wave * stagger) / (1.0 - stagger), 0.0, 1.0).astype(np.float32)
        s1 = np.clip(p / 0.45, 0.0, 1.0)
        e1 = (s1 * s1 * (3.0 - 2.0 * s1))[:, None]
        s2 = np.clip((p - 0.45) / 0.55, 0.0, 1.0)
        e2 = (1.0 - (1.0 - s2) ** 3)[:, None]

        rl = np.sqrt(posA[:, 0] ** 2 + posA[:, 2] ** 2) + 1e-4
        out = np.stack([posA[:, 0] / rl, np.zeros(n, np.float32), posA[:, 2] / rl], axis=1)
        P1 = posA + out * d["r_out"][:, None] + d["j1"] * 0.22

        a = d["ang"] * (0.55 + 0.55 * wave) + posA[:, 1] * 0.16
        ca, sa = np.cos(a), np.sin(a)
        sh = d["shrink"]
        P2 = np.empty((n, 3), np.float32)
        P2[:, 0] = (posA[:, 0] * ca - posA[:, 2] * sa) * sh
        P2[:, 2] = (posA[:, 0] * sa + posA[:, 2] * ca) * sh
        P2[:, 1] = posA[:, 1] + d["lift"] * (0.35 + 0.55 * wave)
        P2[:, 2] += d["j2"][:, 2] * 0.80
        P2 += d["j2"] * 0.65

        q1 = posA * (1.0 - e1) ** 2 + P1 * (2.0 * (1.0 - e1) * e1) + P2 * (e1 ** 2)

        dvec = posB - P2
        tl = np.sqrt(dvec[:, 0] ** 2 + dvec[:, 2] ** 2) + 1e-4
        k = st["arc"]
        arc = d["arc"][:, None]
        C2 = 0.5 * (P2 + posB)
        C2[:, 0] += (-dvec[:, 2] / tl) * arc[:, 0] * k
        C2[:, 2] += (dvec[:, 0] / tl) * arc[:, 0] * k
        C2[:, 1] += 0.5 * k * arc[:, 0]
        q2 = P2 * (1.0 - e2) ** 2 + C2 * (2.0 * (1.0 - e2) * e2) + posB * (e2 ** 2)

        first = (p < 0.45)[:, None]
        pos = np.where(first, q1, q2).astype(np.float32)

        mid_col = (A.col + colB) * 0.5 * 1.02
        col = np.where(first, A.col * (1.0 - e1) + mid_col * e1, mid_col * (1.0 - e2) + colB * e2).astype(np.float32)
        g_mid = np.maximum(A.gain, B.gain) * 0.86
        g1 = A.gain + (g_mid - A.gain) * e1[:, 0]
        g2 = g_mid + (B.gain - g_mid) * e2[:, 0]
        gain = np.where(first[:, 0], g1, g2).astype(np.float32)

        active = np.clip(np.sin(np.pi * p) * 1.5, 0.0, 1.0).astype(np.float32)
        return pos, col, gain, active

    def _state(self, t: float):
        A, B, s = self._pick(t)
        if B is None:
            g = A.gain if np.ndim(A.gain) > 0 else np.full(self.N, A.gain, dtype=np.float32)
            return A.animate(t), A.col, g, np.zeros(self.N, dtype=np.float32)
        return self._morph(A, B, t, s)

    # ---------- 声明式叠加层 ----------
    def _txt(self, canvas, text, font, size, color, x, y, opacity, anchor="ct", tracking=0.0, glow=10, backdrop=0.0):
        if opacity <= 0.002 or not text:
            return
        rgb = self._c(color) if isinstance(color, str) else color
        spr = self.r.sprite(
            text,
            font=font,
            size=int(round(size * self.s)),
            color=rgb,
            tracking=tracking * self.s,
            glow=int(round(glow * self.s)),
            glow_gain=0.8,
        )
        self.r.draw(canvas, spr, x, y, opacity, anchor, backdrop=backdrop)

    def _overlay_item(self, canvas, t: float, cam, act: dict, ov: dict):
        W, H, s = self.W, self.H, self.s
        kind = ov.get("kind", "text")

        if kind == "text":
            op = float(ov.get("opacity", 1.0)) * window(t, *ov.get("t", [0.0, 0.0, 999.0, 999.0]))
            self._txt(canvas, ov.get("text", ""), ov.get("font", "cjk"), ov.get("size", 40), ov.get("color", "white"),
                      W * float(ov.get("x", 0.5)), H * float(ov.get("y", 0.5)), op, ov.get("anchor", "ct"),
                      float(ov.get("tracking", 0.0)), ov.get("glow", 10), float(ov.get("backdrop", 0.0)))

        elif kind == "terminal":
            x0 = W * float(ov.get("x", 0.5)) - float(ov.get("left_shift", 400)) * s
            y0 = H * float(ov.get("y", 0.455))
            for ln in ov.get("lines", []):
                op = float(ln.get("opacity", 1.0)) * window(t, *ln.get("t", [0.0, 0.0, 999.0, 999.0]))
                text = ln.get("text", "")
                ly = y0 + float(ln.get("dy", 0.0)) * s
                if ln.get("reveal", "fade") == "typing":
                    ty = ln.get("typing", {})
                    st = float(ty.get("start", 0.3))
                    dur = float(ty.get("dur", 0.75))
                    n = int(round(clamp01((t - st) / max(1e-6, dur)) * len(text)))
                    font = ln.get("font", "mono_bold")
                    size = ln.get("size", 42)
                    color = ln.get("color", "secondary")
                    self._txt(canvas, text[:n], font, size, color, x0, ly, op, "lt", float(ln.get("tracking", 0.0)), ln.get("glow", 8))
                    cu = ty.get("cursor_until")
                    if cu is not None and t < float(cu) and (int(t * 4.0) % 2 == 0) and n > 0:
                        fsize = int(round(size * s))
                        cx = x0 + self.r.font(font, fsize).getlength(text[:n]) + 8 * s
                        self.r.rect(canvas, cx, ly + float(ty.get("cursor_dy", 4)) * s,
                                    float(ty.get("cursor_w", 18)) * s, float(ty.get("cursor_h", 40)) * s,
                                    self._c(color), 0.85 * op)
                else:
                    self._txt(canvas, text, ln.get("font", "cjk"), ln.get("size", 34), ln.get("color", "white"),
                              x0, ly, op, "lt", float(ln.get("tracking", 0.0)), ln.get("glow", 8))

        elif kind == "node_labels":
            st = float(ov.get("start", act["start"] + 0.6))
            step = float(ov.get("step", 0.08))
            dur = float(ov.get("dur", 0.35))
            fo = ov.get("fade", [act["end"] - 1.2, act["end"] - 0.85])
            off = float(ov.get("offset", 62))
            dy = float(ov.get("dy", -16))
            top_off = float(ov.get("top_offset", 92))
            for i, nd in enumerate(act.get("nodes", [])):
                sx, sy, depth = cam.to_screen(nd["pos"], W, H)
                if depth <= 0.2:
                    continue
                la = ramp(t, st + i * step, st + i * step + dur) * (1.0 - ramp(t, fo[0], fo[1]))
                if la <= 0.002:
                    continue
                side = nd.get("label_side")
                if side is None:
                    nx = float(nd["pos"][0])
                    side = "left" if nx < -0.05 else ("right" if nx > 0.05 else "top")
                color = nd.get("color", "primary")
                if side == "top":
                    self._txt(canvas, nd["label"], ov.get("font", "cjk_bold"), ov.get("size", 30), color, sx, sy - top_off * s, la, "ct", 0.0, ov.get("glow", 8), float(ov.get("backdrop", 0.55)))
                elif side == "left":
                    self._txt(canvas, nd["label"], ov.get("font", "cjk_bold"), ov.get("size", 30), color, sx - off * s, sy + dy * s, la, "rt", 0.0, ov.get("glow", 8), float(ov.get("backdrop", 0.62)))
                else:
                    self._txt(canvas, nd["label"], ov.get("font", "cjk_bold"), ov.get("size", 30), color, sx + off * s, sy + dy * s, la, "lt", 0.0, ov.get("glow", 8), float(ov.get("backdrop", 0.62)))

        elif kind == "metrics_row":
            items = ov.get("items", [])
            xs = ov.get("xs") or [0.24, 0.5, 0.76]
            st = float(ov.get("start", act["start"] + 0.7))
            step = float(ov.get("step", 0.1))
            dur = float(ov.get("dur", 0.35))
            fo = ov.get("fade", [act["end"] - 1.15, act["end"] - 0.75])
            for i, it in enumerate(items):
                text = it if isinstance(it, str) else it.get("text", "")
                color = (["primary", "secondary", "accent"][i % 3] if isinstance(it, str) else it.get("color", ["primary", "secondary", "accent"][i % 3]))
                mx = W * float(xs[i % len(xs)])
                ma = window(t, st + i * step, st + i * step + dur, fo[0], fo[1])
                self._txt(canvas, text, ov.get("font", "cjk_bold"), ov.get("size", 30), color, mx, H * float(ov.get("y", 0.665)), ma, "ct", 0.0, ov.get("glow", 10))

    def _overlay(self, canvas: np.ndarray, t: float, cam):
        W, H = self.W, self.H
        for a in self.acts:
            if t < a["start"] - 0.25 or t > a["end"] + 0.9:
                continue
            if a.get("index"):
                it = a.get("index_t", [a["start"] + 0.25, a["start"] + 0.6, a["end"] - 0.9, a["end"] - 0.5])
                self._txt(canvas, a["index"], a.get("index_font", "mono"), a.get("index_size", 20), "muted", W * 0.06, H * 0.075, 0.55 * window(t, *it), anchor="lt", tracking=2.5, glow=6)
            for ov in a.get("overlays", []):
                self._overlay_item(canvas, t, cam, a, ov)

    # ---------- 单帧渲染 ----------
    def frame(self, t: float, idx: int = 0) -> np.ndarray:
        r = self.r
        W, H = self.W, self.H
        cam = self.cam_path.at(t)
        canvas = r.new_canvas()
        glow = r.new_glow()

        xs, ys, z = cam.project(self.star_pos, W, H)
        tw = 0.6 + 0.4 * np.sin(t * 1.4 + self.star_phase)
        sw = self.star_gain * tw * np.clip(12.0 / np.clip(z, 4.0, 80.0), 0.35, 1.2)
        sw = np.where(z > 0.3, sw, 0.0)
        r.splat(canvas, xs, ys, self.star_col, sw, glow, glow_boost=0.8)

        pos, col, gain, active = self._state(t)
        xs, ys, z = cam.project(pos, W, H)
        pw = gain * np.clip(9.4 / np.clip(z, 1.0, 40.0), 0.35, 1.35) ** 0.7
        pw = np.where(z > 0.25, pw, 0.0)
        amax = float(active.max())
        r.splat(canvas, xs, ys, col, pw, glow, glow_boost=0.85 - 0.40 * amax)

        if amax > 0.01:
            pos_p, _, _, active_p = self._state(t - 0.055)
            m = active_p > 0.01
            if m.any():
                dm = (pos_p[m] - pos[m]).astype(np.float32)
                speed = np.sqrt((dm ** 2).sum(axis=1))
                gm = gain[m] * active_p[m] * np.clip(speed / 0.30, 0.0, 1.0)
                cm = col[m]
                for k, wk in ((0.9, 0.30), (1.9, 0.14)):
                    tp = pos[m] + dm * k
                    txs, tys, tz = cam.project(tp, W, H)
                    tw2 = gm * wk * np.clip(9.4 / np.clip(tz, 1.0, 40.0), 0.35, 1.35) ** 0.7
                    tw2 = np.where(tz > 0.25, tw2, 0.0)
                    r.splat(canvas, txs, tys, cm, tw2, glow, glow_boost=0.45)

        canvas += r.bloom(glow)
        self._overlay(canvas, t, cam)

        fade = ramp(t, 0.0, 0.55)
        if self.fade_out:
            fade *= 1.0 - ramp(t, self.total - 0.65, self.total - 0.05)
        return r.finish(canvas, idx, exposure=1.24 * fade)
