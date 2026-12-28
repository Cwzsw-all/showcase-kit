"""de宝 15 秒演讲片头：终端 → 粒子 Logo → 架构图 → 成果卡 → 星域收束。"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
from PIL import Image

from ..camera import CameraPath
from ..config import font_path
from ..glyphs import sample_text_cloud
from ..raster import Renderer
from ..timeline import clamp01, ramp, window


class Cloud:
    """一组 N 个粒子：位置、颜色、增益，以及可选的逐帧动画函数。"""

    def __init__(self, pos, col, gain=1.0, anim=None, seed=1234):
        n = pos.shape[0]
        rng = np.random.default_rng(seed)
        self.pos = np.asarray(pos, dtype=np.float32)
        self.col = np.asarray(col, dtype=np.float32)
        self.gain = np.asarray(gain, dtype=np.float32) if np.ndim(gain) > 0 else float(gain)
        self.delay = rng.random(n).astype(np.float32)
        self.theta = rng.uniform(0.0, 2.0 * np.pi, n).astype(np.float32)
        self.radius = rng.uniform(0.25, 1.4, n).astype(np.float32)
        self.spin = rng.uniform(-1.0, 1.0, n).astype(np.float32)
        self.vy = rng.uniform(-1.0, 1.0, n).astype(np.float32)
        self.anim = anim

    def animate(self, t: float) -> np.ndarray:
        return self.anim(t) if self.anim is not None else self.pos


class DebaoIntro:
    TRANS = 2.0  # 幕间粒子形态过渡总时长（跨幕边界各 1.0s）

    def __init__(self, deck: dict, W: int, H: int):
        self.deck = deck
        self.W, self.H = int(W), int(H)
        self.s = self.H / 1080.0
        self.r = Renderer(deck, W, H)
        self.pal = deck["palette"]
        self.N = int(deck.get("particles", 18000))
        self.acts = [dict(a) for a in deck["acts"]]
        self.echo_cfg = deck.get("echo")
        if self.echo_cfg:
            self.acts.append({"id": "land", "type": "echo", "start": float(deck.get("echo_start", 14.0)), "end": float(deck["duration"])})
        self.fade_out = bool(deck.get("fade_out", True))
        self.cap = deck["captions"]
        self.total = float(deck["duration"])
        # 粒子数随分辨率面积缩放：1080p 为基准，4K 自动提升到 4 倍以保持相同密度
        base_n = int(deck.get("particles", 18000))
        self.N = int(round(base_n * (self.H / 1080.0) ** 2))
        self.clouds = self._build_clouds()
        for k, c in self.clouds.items():
            c.name = k
        self._pairs = {}
        self._build_stars()
        self._build_camera()

    # ---------- 云团构建 ----------
    def _make_star(self, n: int, spread: float = 1.0, gain: float = 0.55, seed: int = 1) -> Cloud:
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
        pal = self.pal
        cols = np.empty((n, 3), dtype=np.float32)
        cols[:] = pal["muted"] * 0.55
        pick = rng.random(n)
        cols[pick < 0.25] = pal["white"] * 0.8
        cols[(pick >= 0.25) & (pick < 0.45)] = pal["amber"] * 0.75
        cols[(pick >= 0.45) & (pick < 0.65)] = pal["mint"] * 0.7
        cols[(pick >= 0.65) & (pick < 0.78)] = pal["cyan"] * 0.7
        return Cloud(pos, cols, gain=gain, seed=seed + 100)

    def _logo_points(self, n: int, world_width: float, font_size: int = 420, seed: int = 7, z_spread: float = 0.12):
        rng = np.random.default_rng(seed)
        pos, u, _ = sample_text_cloud(
            "de宝", font_path(self.deck, "cjk_bold"), font_size, n, rng, world_width, z_spread=z_spread
        )
        amber = self.pal["amber"]
        mint = self.pal["mint"]
        white = self.pal["white"]
        col = amber[None, :] * (1.0 - u[:, None]) + mint[None, :] * u[:, None]
        m = rng.random(n) < 0.10
        col[m] = col[m] * 0.45 + white[None, :] * 0.55
        col *= rng.uniform(0.75, 1.15, (n, 1)).astype(np.float32)
        return pos.astype(np.float32), col.astype(np.float32)

    def _make_logo(self, seed: int = 7) -> Cloud:
        pos, col = self._logo_points(self.N, world_width=5.6, font_size=420, seed=seed, z_spread=0.12)
        base = pos.copy()
        base[:, 1] += 0.35

        def anim(t: float) -> np.ndarray:
            p = base.copy()
            p[:, 2] += 0.07 * np.sin(base[:, 0] * 1.6 + t * 1.4)
            p[:, 1] += 0.015 * np.sin(base[:, 0] * 0.9 - t * 1.1)
            return p

        return Cloud(pos, col, gain=0.95, anim=anim, seed=seed + 200)

    def _make_arch(self, seed: int = 11) -> Cloud:
        rng = np.random.default_rng(seed)
        nodes = self.deck["nodes"]
        edges = self.deck["edges"]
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
            colors[nd["id"]] = self.pal[nd["color"]]

        per = max(1, n_nodes // len(nodes))
        idx = 0
        for nd in nodes:
            cnt = per if idx + per <= n_nodes else n_nodes - idx
            if cnt <= 0:
                break
            c = centers[nd["id"]]
            g = rng.normal(0.0, 0.16, (cnt, 3)).astype(np.float32)
            g[:, 2] *= 0.7
            rr = np.abs(rng.normal(0.0, 0.22, cnt)).astype(np.float32)
            th = rng.uniform(0.0, 2.0 * np.pi, cnt).astype(np.float32)
            halo = np.stack([np.cos(th) * rr, np.sin(th) * rr * 0.8, rng.normal(0.0, 0.08, cnt)], axis=1).astype(np.float32)
            pos[idx:idx + cnt] = c[None, :] + g + halo
            col[idx:idx + cnt] = colors[nd["id"]][None, :] * rng.uniform(0.7, 1.15, (cnt, 1)).astype(np.float32)
            idx += cnt
        while idx < n_nodes:
            nd = nodes[idx % len(nodes)]
            pos[idx] = centers[nd["id"]] + rng.normal(0.0, 0.2, 3).astype(np.float32)
            col[idx] = colors[nd["id"]] * 0.9
            idx += 1

        e_idx = n_nodes
        e_end = n_nodes + n_edges
        per_e = max(1, n_edges // len(edges))
        edge_parts = []
        for k, (a, b) in enumerate(edges):
            cnt = per_e if e_idx + per_e <= e_end else e_end - e_idx
            if cnt <= 0:
                break
            pa = centers[a]
            pb = centers[b]
            u0 = rng.random(cnt).astype(np.float32)
            base = pa[None, :] * (1.0 - u0[:, None]) + pb[None, :] * u0[:, None]
            jit = rng.normal(0.0, 0.045, (cnt, 3)).astype(np.float32)
            pos[e_idx:e_idx + cnt] = base + jit
            cc = colors[a][None, :] * (1.0 - u0[:, None]) + colors[b][None, :] * u0[:, None]
            cc = cc * 0.85 + self.pal["white"][None, :] * 0.15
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
        col[e_end:] = self.pal["muted"][None, :] * 0.5

        base_pos = pos.copy()

        def anim(t: float) -> np.ndarray:
            p = base_pos.copy()
            p[:, 0] += 0.018 * np.sin(t * 1.3 + base_pos[:, 1] * 1.1)
            p[:, 1] += 0.018 * np.sin(t * 1.1 + base_pos[:, 0] * 1.3)
            for (s0, s1, pa, pb, u0, spd, jit) in edge_parts:
                u = (u0 + spd * t) % 1.0
                p[s0:s1] = pa[None, :] * (1.0 - u[:, None]) + pb[None, :] * u[:, None] + jit
            return p

        return Cloud(pos, col, gain=0.82, anim=anim, seed=seed + 300)

    def _make_outcome(self, seed: int = 23) -> Cloud:
        rng = np.random.default_rng(seed)
        N = self.N
        n_logo = int(N * 0.62)
        n_ring = int(N * 0.13)
        n_rib = int(N * 0.13)
        n_dust = N - n_logo - n_ring - n_rib
        pos = np.zeros((N, 3), dtype=np.float32)
        col = np.zeros((N, 3), dtype=np.float32)

        lp, lc = self._logo_points(n_logo, world_width=3.7, font_size=420, seed=seed + 1, z_spread=0.08)
        pos[:n_logo] = lp
        pos[:n_logo, 1] += 1.02
        col[:n_logo] = lc

        a = rng.uniform(0.0, 2.0 * np.pi, n_ring).astype(np.float32)
        rr = rng.uniform(0.96, 1.04, n_ring).astype(np.float32)
        x = np.cos(a) * 3.05 * rr
        y = 1.02 + np.sin(a) * 0.62 * rr
        z = -0.5 + rng.normal(0.0, 0.05, n_ring).astype(np.float32)
        pos[n_logo:n_logo + n_ring] = np.stack([x, y, z], axis=1)
        w = (np.cos(a) + 1.0) * 0.5
        col[n_logo:n_logo + n_ring] = (
            self.pal["amber"][None, :] * (1.0 - w[:, None]) + self.pal["mint"][None, :] * w[:, None]
        ) * rng.uniform(0.5, 0.9, (n_ring, 1)).astype(np.float32)

        s0 = n_logo + n_ring
        rx = rng.uniform(-3.3, 3.3, n_rib).astype(np.float32)
        ry = -0.30 + 0.10 * np.sin(rx * 2.0) + rng.normal(0.0, 0.035, n_rib).astype(np.float32)
        rz = rng.normal(0.0, 0.25, n_rib).astype(np.float32)
        pos[s0:s0 + n_rib] = np.stack([rx, ry, rz], axis=1)
        u = np.clip((rx + 3.3) / 6.6, 0.0, 1.0)
        col[s0:s0 + n_rib] = (
            self.pal["mint"][None, :] * (1.0 - u[:, None]) + self.pal["amber"][None, :] * u[:, None]
        ) * 0.9

        d0 = s0 + n_rib
        pos[d0:] = np.stack(
            [rng.normal(0.0, 5.0, n_dust), rng.normal(0.0, 2.8, n_dust), rng.uniform(-5.0, 3.0, n_dust)], axis=1
        ).astype(np.float32)
        col[d0:] = self.pal["muted"][None, :] * 0.45

        base = pos.copy()

        def anim(t: float) -> np.ndarray:
            p = base.copy()
            p[:n_logo, 2] += 0.05 * np.sin(base[:n_logo, 0] * 1.8 + t * 1.5)
            p[:n_logo, 1] += 0.012 * np.sin(t * 1.2 + base[:n_logo, 0])
            p[s0:s0 + n_rib, 1] += 0.05 * np.sin(base[s0:s0 + n_rib, 0] * 2.2 + t * 2.0)
            return p

        return Cloud(pos, col, gain=0.95, anim=anim, seed=seed + 400)

    def _build_clouds(self) -> dict:
        clouds = {
            "terminal": self._make_star(self.N, spread=1.0, gain=0.30, seed=1),
            "logo": self._make_logo(seed=7),
            "arch": self._make_arch(seed=11),
            "outcome": self._make_outcome(seed=23),
            "outro": self._make_star(self.N, spread=1.15, gain=0.30, seed=31),
        }
        if self.echo_cfg:
            clouds["land"] = self._make_echo(self.echo_cfg)
        return clouds

    def _make_echo(self, cfg: dict) -> Cloud:
        """把目标界面截图的内容采样成彩色粒子，落位后与真实界面像素对齐。"""
        seed = int(cfg.get("seed", 41))
        rng = np.random.default_rng(seed)
        root = Path(__file__).resolve().parent.parent.parent
        img_path = Path(cfg["image"])
        if not img_path.is_absolute():
            img_path = root / img_path
        rects_path = Path(cfg["rects"])
        if not rects_path.is_absolute():
            rects_path = root / rects_path
        arr = np.asarray(Image.open(img_path).convert("RGB"), dtype=np.float32) / 255.0
        H0, W0 = arr.shape[:2]
        rects = json.loads(rects_path.read_text(encoding="utf-8")).get("rects", [])
        lum = arr.max(axis=2) * 0.9 + arr.mean(axis=2) * 0.1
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
            border_col = self.pal.get("secondary", self.pal["mint"]) * 0.62
            c_arr = np.where((pk == 5)[:, None], border_col[None, :], c_arr)
            col[:n_echo] = c_arr.astype(np.float32)
            gain[:n_echo] = g_lut[pk]
        else:
            pos[:n_echo] = np.stack(
                [rng.normal(0.0, 5.0, n_echo), rng.normal(0.0, 2.8, n_echo), rng.uniform(-4.0, 2.0, n_echo)], axis=1
            ).astype(np.float32)
            col[:n_echo] = self.pal["white"][None, :] * 0.6

        if n_dust > 0:
            pos[n_echo:] = np.stack(
                [rng.normal(0.0, 5.5, n_dust), rng.normal(0.0, 3.1, n_dust), rng.uniform(-5.0, 2.0, n_dust)], axis=1
            ).astype(np.float32)
            col[n_echo:] = self.pal["muted"][None, :] * 0.45

        base_pos = pos.copy()

        def anim(t: float) -> np.ndarray:
            p = base_pos.copy()
            p[:n_echo, 2] += 0.012 * np.sin(base_pos[:n_echo, 0] * 1.3 + t * 1.8)
            return p

        return Cloud(pos, col, gain=gain, anim=anim, seed=seed + 500)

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
            self.pal["white"][None, :] * 0.7,
            self.pal["muted"][None, :] * 0.6,
        ).astype(np.float32)
        self.star_gain = 0.55

    def _build_camera(self):
        keys = [
            (0.0, (0.0, 0.15, 12.8), (0.0, 0.0, 0.0), 42.0),
            (2.5, (0.0, 0.10, 10.8), (0.0, 0.0, 0.0), 42.0),
            (5.3, (0.10, 0.10, 9.6), (0.0, 0.0, 0.0), 42.0),
            (9.1, (1.35, 0.28, 10.4), (0.05, 0.0, 0.0), 42.0),
            (12.3, (0.0, 0.08, 9.8), (0.0, 0.0, 0.0), 42.0),
        ]
        if self.echo_cfg:
            # 落位幕相机停在 (0,0,10)，与 echo 像素→世界映射一致
            keys += [
                (14.4, (0.0, 0.0, 10.0), (0.0, 0.0, 0.0), 42.0),
                (self.total, (0.0, 0.0, 10.0), (0.0, 0.0, 0.0), 42.0),
            ]
        else:
            keys.append((15.0, (0.0, 0.0, 11.4), (0.0, 0.0, 0.0), 42.0))
        self.cam_path = CameraPath(keys)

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
        """预计算 A→B 的粒子配对：按 x 排序对齐，形成从左到右的形态波浪。"""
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
        rng = np.random.default_rng(5000 + 37 * seq.index(a_id) + 7 * seq.index(b_id))
        data = {
            "idx_b": idx_b,
            "wave": wave,
            "r_out": rng.uniform(0.30, 0.95, n).astype(np.float32),
            "j1": rng.normal(0.0, 1.0, (n, 3)).astype(np.float32),
            "j2": rng.normal(0.0, 1.0, (n, 3)).astype(np.float32),
            "ang": rng.uniform(0.80, 1.70, n).astype(np.float32),
            "lift": rng.uniform(-0.25, 0.95, n).astype(np.float32),
            "shrink": rng.uniform(1.45, 2.35, n).astype(np.float32),
            "arc": rng.uniform(-1.0, 1.0, n).astype(np.float32),
        }
        self._pairs[key] = data
        return data

    def _morph(self, A: Cloud, B: Cloud, t: float, s: float):
        """三段式形态迁移：脱离原物体 → 旋成流云 → 弧线落入新形态。"""
        d = self._pair(A.name, B.name)
        n = self.N
        posA = A.animate(t)
        posB = B.animate(t)[d["idx_b"]]
        colB = B.col[d["idx_b"]]
        wave = d["wave"]

        # 每粒子本地进度：按波次错峰出发，单粒子旅程约占过渡时长的 64%
        stagger = 0.36
        p = np.clip((s - wave * stagger) / (1.0 - stagger), 0.0, 1.0).astype(np.float32)
        s1 = np.clip(p / 0.45, 0.0, 1.0)
        e1 = (s1 * s1 * (3.0 - 2.0 * s1))[:, None]          # 脱离段缓入缓出
        s2 = np.clip((p - 0.45) / 0.55, 0.0, 1.0)
        e2 = (1.0 - (1.0 - s2) ** 3)[:, None]               # 落位段快进慢停

        # 脱离缓冲点 P1：沿径向从原物体表面剥离 + 抖动
        rl = np.sqrt(posA[:, 0] ** 2 + posA[:, 2] ** 2) + 1e-4
        out = np.stack([posA[:, 0] / rl, np.zeros(n, np.float32), posA[:, 2] / rl], axis=1)
        P1 = posA + out * d["r_out"][:, None] + d["j1"] * 0.22

        # 流云中间点 P2：绕 Y 轴旋出、外扩、抬升（上下层不同角速度，形成螺旋层次）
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

        # 落位控制点 C2：切向弧线，让粒子被"吸入"新形态而不是直线冲撞
        dvec = posB - P2
        tl = np.sqrt(dvec[:, 0] ** 2 + dvec[:, 2] ** 2) + 1e-4
        arc = d["arc"][:, None]
        C2 = 0.5 * (P2 + posB)
        C2[:, 0] += (-dvec[:, 2] / tl) * arc[:, 0] * 0.55
        C2[:, 2] += (dvec[:, 0] / tl) * arc[:, 0] * 0.55
        C2[:, 1] += 0.28 * arc[:, 0]
        q2 = P2 * (1.0 - e2) ** 2 + C2 * (2.0 * (1.0 - e2) * e2) + posB * (e2 ** 2)

        first = (p < 0.45)[:, None]
        pos = np.where(first, q1, q2).astype(np.float32)

        # 颜色与亮度：A 色 → 混合中间色 → B 色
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

    # ---------- 文字叠加 ----------
    def _txt(self, canvas, text, font, size, color_key, x, y, opacity, anchor="ct", tracking=0.0, glow=10, backdrop=0.0):
        if opacity <= 0.002 or not text:
            return
        spr = self.r.sprite(
            text,
            font=font,
            size=int(round(size * self.s)),
            color=self.pal[color_key],
            tracking=tracking * self.s,
            glow=int(round(glow * self.s)),
            glow_gain=0.8,
        )
        self.r.draw(canvas, spr, x, y, opacity, anchor, backdrop=backdrop)

    def _overlay(self, canvas: np.ndarray, t: float, cam):
        W, H, s = self.W, self.H, self.s
        acts = {a["id"]: a for a in self.acts}
        cap = self.cap
        L = W * 0.06  # 左边距
        T = H * 0.075  # 上边距

        # ---------- 01 终端 ----------
        a = acts["terminal"]
        if t < 2.15:
            op = ramp(t, 0.12, 0.5) * (1.0 - ramp(t, 1.58, 1.98))
            self._txt(canvas, cap["brand_tag"], "mono", 20, "muted", L, T, 0.55 * op, anchor="lt", tracking=2.5, glow=6)
            lines = cap["terminal"]
            x0 = W * 0.5 - 400 * s
            y0 = H * 0.455
            l1 = lines[0]
            n = int(round(clamp01((t - 0.32) / 0.75) * len(l1)))
            self._txt(canvas, l1[:n], "mono_bold", 42, "mint", x0, y0, op, anchor="lt", glow=8)
            # 光标
            if t < 1.45 and (int(t * 4.0) % 2 == 0) and n > 0:
                cw = 18 * s
                cx = x0 + self.r.font("mono_bold", int(round(42 * s))).getlength(l1[:n]) + 8 * s
                self.r.rect(canvas, cx, y0 + 4 * s, cw, 40 * s, self.pal["mint"], 0.85 * op)
            self._txt(canvas, lines[1], "cjk", 34, "white", x0, y0 + 86 * s, op * ramp(t, 0.95, 1.3), anchor="lt", glow=8)
            self._txt(canvas, lines[2], "mono", 26, "mint", x0, y0 + 152 * s, op * ramp(t, 1.3, 1.62), anchor="lt", glow=6)
            self._txt(canvas, "v1.0 · local-first", "mono", 20, "muted", x0, y0 + 200 * s, op * ramp(t, 1.5, 1.8) * 0.7, anchor="lt", tracking=1.0, glow=4)

        # ---------- 02 Logo ----------
        a = acts["logo"]
        if a["start"] <= t < a["end"] + 0.3:
            op = window(t, 2.8, 3.15, 4.2, 4.55)
            self._txt(canvas, a["index"], "mono", 20, "muted", L, T, 0.55 * op, anchor="lt", tracking=2.5, glow=6)
            self._txt(canvas, cap["logo_title"], "cjk_bold", 46, "white", W * 0.5, H * 0.70, op * window(t, 3.15, 3.6, 4.15, 4.55), anchor="ct", tracking=6, glow=12)
            self._txt(canvas, cap["logo_sub"], "mono", 22, "muted", W * 0.5, H * 0.80, op * window(t, 3.3, 3.75, 4.1, 4.5), anchor="ct", tracking=3.2, glow=6)

        # ---------- 03 架构 ----------
        a = acts["arch"]
        if a["start"] <= t < a["end"] + 0.3:
            op = window(t, 5.55, 5.9, 7.9, 8.3)
            self._txt(canvas, a["index"], "mono", 20, "muted", L, T, 0.55 * op, anchor="lt", tracking=2.5, glow=6)
            self._txt(canvas, cap["arch_title"], "cjk_bold", 46, "white", W * 0.5, H * 0.865, op * window(t, 5.85, 6.3, 7.85, 8.25), anchor="ct", glow=12)
            self._txt(canvas, cap["arch_sub"], "cjk", 26, "muted", W * 0.5, H * 0.925, op * window(t, 6.05, 6.5, 7.8, 8.2), anchor="ct", glow=6)
            # 节点标签跟随 3D 节点投影，按节点方位向外侧排布
            side = {"gateway": -1, "panel": -1, "qq": 1, "orchestrator": -1, "research": 1, "knowledge": 1}
            for i, nd in enumerate(self.deck["nodes"]):
                sx, sy, depth = cam.to_screen(nd["pos"], W, H)
                if depth <= 0.2:
                    continue
                la = ramp(t, 5.9 + i * 0.08, 6.25 + i * 0.08) * (1.0 - ramp(t, 7.9, 8.25))
                if la <= 0.002:
                    continue
                if nd["id"] == "gateway":
                    self._txt(canvas, nd["label"], "cjk_bold", 30, nd["color"], sx, sy - 92 * s, la, anchor="ct", glow=8, backdrop=0.55)
                elif side.get(nd["id"], 1) < 0:
                    self._txt(canvas, nd["label"], "cjk_bold", 30, nd["color"], sx - 62 * s, sy - 16 * s, la, anchor="rt", glow=8, backdrop=0.62)
                else:
                    self._txt(canvas, nd["label"], "cjk_bold", 30, nd["color"], sx + 62 * s, sy - 16 * s, la, anchor="lt", glow=8, backdrop=0.62)

        # ---------- 04 成果卡（含 05 收束淡出） ----------
        a = acts["outcome"]
        if t >= a["start"]:
            op = window(t, 9.35, 9.7, 11.4, 11.8)
            if t < 11.9:
                self._txt(canvas, a["index"], "mono", 20, "muted", L, T, 0.55 * op, anchor="lt", tracking=2.5, glow=6)
                self._txt(canvas, cap["outcome_tagline"], "cjk_bold", 54, "white", W * 0.5, H * 0.575, op * window(t, 9.65, 10.1, 11.2, 11.6), anchor="ct", glow=14)
                metrics = cap["outcome_metrics"]
                xs = [W * 0.24, W * 0.5, W * 0.76]
                keys = ["amber", "mint", "cyan"]
                for i, (m, mx) in enumerate(zip(metrics, xs)):
                    ma = op * window(t, 9.8 + i * 0.1, 10.15 + i * 0.1, 11.15, 11.55)
                    self._txt(canvas, m, "cjk_bold", 30, keys[i % len(keys)], mx, H * 0.665, ma, anchor="ct", glow=10)
                self._txt(canvas, cap["outcome_url"], "mono_bold", 30, "mint", W * 0.5, H * 0.775, op * window(t, 10.0, 10.45, 11.2, 11.6), anchor="ct", glow=12)
                self._txt(canvas, cap["outcome_footer"], "mono", 20, "muted", W * 0.5, H * 0.845, op * window(t, 10.15, 10.6, 11.25, 11.65), anchor="ct", tracking=3.0, glow=6)

    # ---------- 单帧渲染 ----------
    def frame(self, t: float, idx: int = 0) -> np.ndarray:
        r = self.r
        W, H = self.W, self.H
        cam = self.cam_path.at(t)
        canvas = r.new_canvas()
        glow = r.new_glow()

        # 远景星空
        xs, ys, z = cam.project(self.star_pos, W, H)
        tw = 0.6 + 0.4 * np.sin(t * 1.4 + self.star_phase)
        sw = self.star_gain * tw * np.clip(12.0 / np.clip(z, 4.0, 80.0), 0.35, 1.2)
        sw = np.where(z > 0.3, sw, 0.0)
        r.splat(canvas, xs, ys, self.star_col, sw, glow, glow_boost=0.8)

        # 主粒子云
        pos, col, gain, active = self._state(t)
        xs, ys, z = cam.project(pos, W, H)
        pw = gain * np.clip(9.4 / np.clip(z, 1.0, 40.0), 0.35, 1.35) ** 0.7
        pw = np.where(z > 0.25, pw, 0.0)
        amax = float(active.max())
        r.splat(canvas, xs, ys, col, pw, glow, glow_boost=0.85 - 0.40 * amax)

        # 过渡拖尾：按运动速度叠加两层渐隐残影，快速飞行段形成丝状粒子流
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
                    tw = gm * wk * np.clip(9.4 / np.clip(tz, 1.0, 40.0), 0.35, 1.35) ** 0.7
                    tw = np.where(tz > 0.25, tw, 0.0)
                    r.splat(canvas, txs, tys, cm, tw, glow, glow_boost=0.45)

        canvas += r.bloom(glow)

        self._overlay(canvas, t, cam)

        fade = ramp(t, 0.0, 0.55)
        if self.fade_out:
            fade *= 1.0 - ramp(t, 14.35, 14.95)
        return r.finish(canvas, idx, exposure=1.24 * fade)
