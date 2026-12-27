"""deck JSON 校验：字段、时间轴、节点引用、颜色、字体、转场风格。"""
from __future__ import annotations

import json
from pathlib import Path

from .config import PRESET_DIR, ROOT, load_deck
from .scenes.template import STYLES

ACT_TYPES = {"terminal", "logo", "graph", "metrics", "outro"}


def _collect_colors(acts: list[dict]) -> set[str]:
    cols: set[str] = set()

    def add(v):
        if isinstance(v, str):
            cols.add(v)

    for a in acts:
        for nd in a.get("nodes", []) or []:
            add(nd.get("color"))
        for ov in a.get("overlays", []) or []:
            add(ov.get("color"))
            for ln in ov.get("lines", []) or []:
                add(ln.get("color"))
            for it in ov.get("items", []) or []:
                if isinstance(it, dict):
                    add(it.get("color"))
    return cols


def validate_deck(path: str | Path) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    p = Path(path)
    if not p.is_absolute():
        p = ROOT / p
    if not p.exists():
        return [f"文件不存在：{p}"], warnings
    try:
        raw = json.loads(p.read_text(encoding="utf-8-sig"))
    except Exception as e:
        return [f"JSON 解析失败：{e}"], warnings

    preset = raw.get("preset")
    if preset and not (PRESET_DIR / f"{preset}.json").exists():
        errors.append(f"预设不存在：{preset}（可用：{', '.join(sorted(x.stem for x in PRESET_DIR.glob('*.json'))) }）")
        return errors, warnings
    try:
        deck = load_deck(p)
    except Exception as e:
        return [f"加载失败：{e}"], warnings

    for k in ("id", "title", "duration", "fps", "resolution", "acts"):
        if k not in deck:
            errors.append(f"缺少顶层字段：{k}")
    if errors:
        return errors, warnings

    sid = deck["id"]
    if not isinstance(sid, str) or not sid:
        errors.append("id 必须是非空字符串")
    dur = deck.get("duration")
    if not isinstance(dur, (int, float)) or dur <= 0:
        errors.append("duration 必须为正数")
        dur = 15.0
    fps = deck.get("fps")
    if not isinstance(fps, int) or fps <= 0:
        errors.append("fps 必须为正整数")
    res = deck.get("resolution")
    if not (isinstance(res, list) and len(res) == 2 and all(isinstance(x, int) and x > 0 for x in res)):
        errors.append("resolution 必须是 [宽, 高] 两个正整数")

    acts = deck["acts"]
    if not isinstance(acts, list) or not acts:
        errors.append("acts 不能为空")
        return errors, warnings
    if deck.get("engine") != "debao-legacy" and sid != "debao-intro":
        for k in ("palette", "fonts"):
            if k not in raw and k not in deck:
                errors.append(f"模板 deck 需要 palette 与 fonts（或指定 preset）")
                break
    prev_end = None
    seen_ids = set()
    legacy = deck.get("engine") == "debao-legacy" or sid == "debao-intro"
    for i, a in enumerate(acts):
        tag = f"acts[{i}]({a.get('id', '?')})"
        aid = a.get("id")
        if not aid:
            errors.append(f"{tag} 缺少 id")
        elif aid in seen_ids:
            errors.append(f"{tag} id 重复")
        seen_ids.add(aid)
        at = a.get("type")
        if legacy and at is None:
            at = {"arch": "graph", "outcome": "metrics"}.get(aid, aid)
        if at not in ACT_TYPES:
            errors.append(f"{tag} type 非法：{at!r}（可选：{', '.join(sorted(ACT_TYPES))}）")
        st, en = a.get("start"), a.get("end")
        if not isinstance(st, (int, float)) or not isinstance(en, (int, float)):
            errors.append(f"{tag} start/end 必须为数字")
            continue
        if en <= st:
            errors.append(f"{tag} end 必须大于 start")
        if st < -1e-6 or en > dur + 1e-6:
            errors.append(f"{tag} 时间范围 {st}–{en} 超出总时长 {dur}")
        if prev_end is not None and st < prev_end - 1e-6:
            errors.append(f"{tag} 与上一幕重叠（start={st} < 上一幕 end={prev_end}）")
        if prev_end is not None and abs(st - prev_end) > 1e-6:
            warnings.append(f"{tag} 与上一幕之间有间隙（{prev_end} → {st}）")
        prev_end = en
        if at == "graph":
            nodes = a.get("nodes") or (deck.get("nodes") if legacy else None) or []
            edges = a.get("edges") or (deck.get("edges") if legacy else None) or []
            if not nodes:
                errors.append(f"{tag} graph 需要至少 1 个节点")
            ids = [n.get("id") for n in nodes]
            if len(ids) != len(set(ids)):
                errors.append(f"{tag} 节点 id 重复")
            for n in nodes:
                if not n.get("label"):
                    errors.append(f"{tag} 节点 {n.get('id')} 缺少 label")
                if not (isinstance(n.get("pos"), list) and len(n["pos"]) == 3):
                    errors.append(f"{tag} 节点 {n.get('id')} 的 pos 必须是 [x, y, z]")
            for e in edges:
                if not (isinstance(e, list) and len(e) == 2):
                    errors.append(f"{tag} 边 {e!r} 必须是 [a, b]")
                    continue
                for ref in e:
                    if ref not in ids:
                        errors.append(f"{tag} 边 {e} 引用了不存在的节点 {ref}")
        if at in ("logo", "metrics"):
            logo = a.get("logo")
            if isinstance(logo, dict):
                for key in ("image", "svg"):
                    if logo.get(key):
                        lp = Path(logo[key])
                        if not lp.is_absolute():
                            lp = ROOT / lp
                        if not lp.exists():
                            errors.append(f"{tag} logo 文件不存在：{logo[key]}")
    if prev_end is not None and abs(prev_end - dur) > 0.05:
        warnings.append(f"最后一幕 end={prev_end} 与 duration={dur} 不一致")

    pal = deck.get("palette", {})
    if "bg" not in pal:
        errors.append("palette 缺少 bg")
    for c in sorted(_collect_colors(acts)):
        if c not in pal:
            errors.append(f"颜色 {c!r} 未在 palette 中定义")

    style = deck.get("transition_style", "morph_flow")
    if style not in STYLES:
        errors.append(f"transition_style 非法：{style!r}（可选：{', '.join(STYLES)}）")
    ts = deck.get("transition_sec", 2.0)
    if not isinstance(ts, (int, float)) or ts <= 0:
        errors.append("transition_sec 必须为正数")
    elif isinstance(ts, (int, float)):
        for a in acts:
            if isinstance(a.get("start"), (int, float)) and isinstance(a.get("end"), (int, float)) and ts > (a["end"] - a["start"]):
                warnings.append(f"transition_sec={ts} 大于幕 {a.get('id')} 的时长，转场会跨幕重叠")
                break

    fonts = deck.get("fonts", {})
    for key in ("cjk", "cjk_bold", "mono"):
        fp = fonts.get(key)
        if not fp:
            errors.append(f"fonts 缺少 {key}")
        elif not Path(fp).exists():
            errors.append(f"字体 {key} 文件不存在：{fp}（Windows 可用 msyh.ttc/consola.ttf，其他系统请把 Noto Sans SC / JetBrains Mono 放入 showcase/fonts 并改预设）")

    return errors, warnings
