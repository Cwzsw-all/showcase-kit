"""时间轴缓动与窗口函数。"""
from __future__ import annotations


def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def smooth(x: float) -> float:
    x = clamp01(x)
    return x * x * (3.0 - 2.0 * x)


def ease_out(x: float) -> float:
    x = clamp01(x)
    return 1.0 - (1.0 - x) ** 3


def lerp(a, b, t):
    return a + (b - a) * t


def ramp(t: float, start: float, end: float) -> float:
    """t 从 start 到 end 平滑地从 0 过渡到 1。"""
    if end <= start:
        return 1.0 if t >= end else 0.0
    return smooth((t - start) / (end - start))


def window(t: float, t_in0: float, t_in1: float, t_out0: float, t_out1: float) -> float:
    """淡入淡出窗口：t_in0→t_in1 淡入，t_out0→t_out1 淡出。"""
    return min(ramp(t, t_in0, t_in1), 1.0 - ramp(t, t_out0, t_out1))
