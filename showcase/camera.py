"""针孔相机与关键帧运镜路径。"""
from __future__ import annotations

import numpy as np


def _norm(v: np.ndarray) -> np.ndarray:
    n = float(np.linalg.norm(v))
    return v / (n if n > 1e-8 else 1.0)


class Camera:
    def __init__(self, pos, target, fov: float = 42.0, up=(0.0, 1.0, 0.0)):
        self.pos = np.asarray(pos, dtype=np.float32)
        self.target = np.asarray(target, dtype=np.float32)
        self.fov = float(fov)
        self.up = np.asarray(up, dtype=np.float32)
        f = _norm(self.target - self.pos)
        r = _norm(np.cross(f, self.up))
        u = np.cross(r, f)
        self.R = np.stack([r, u, -f], axis=0).astype(np.float32)
        self.t = (-self.R @ self.pos).astype(np.float32)

    def project(self, pts: np.ndarray, W: int, H: int):
        """返回 (xs, ys, depth)。depth>0 表示在相机前方。"""
        v = pts @ self.R.T + self.t
        depth = np.maximum(-v[:, 2], 0.05)
        fpx = (H * 0.5) / np.tan(np.radians(self.fov) * 0.5)
        xs = W * 0.5 + (v[:, 0] / depth) * fpx
        ys = H * 0.5 - (v[:, 1] / depth) * fpx
        return xs, ys, depth

    def to_screen(self, point, W: int, H: int):
        xs, ys, z = self.project(np.asarray([point], dtype=np.float32), W, H)
        return float(xs[0]), float(ys[0]), float(z[0])


class CameraPath:
    """关键帧 (t, pos, target, fov)，相邻关键帧之间平滑插值。"""

    def __init__(self, keys):
        self.keys = sorted(keys, key=lambda k: k[0])

    def at(self, t: float) -> Camera:
        ks = self.keys
        if t <= ks[0][0]:
            k = ks[0]
            return Camera(k[1], k[2], k[3])
        if t >= ks[-1][0]:
            k = ks[-1]
            return Camera(k[1], k[2], k[3])
        for a, b in zip(ks, ks[1:]):
            if a[0] <= t <= b[0]:
                u = (t - a[0]) / max(1e-6, b[0] - a[0])
                u = u * u * (3.0 - 2.0 * u)
                pos = np.asarray(a[1], np.float32) * (1.0 - u) + np.asarray(b[1], np.float32) * u
                tgt = np.asarray(a[2], np.float32) * (1.0 - u) + np.asarray(b[2], np.float32) * u
                fov = a[3] * (1.0 - u) + b[3] * u
                return Camera(pos, tgt, fov)
        k = ks[-1]
        return Camera(k[1], k[2], k[3])
