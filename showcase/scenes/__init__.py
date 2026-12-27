"""场景注册表：de宝 走旧引擎（逐像素保真），其他项目走通用模板引擎。"""
from __future__ import annotations


def build_scene(deck: dict, W: int, H: int):
    sid = deck.get("id", "")
    engine = deck.get("engine")
    if engine == "debao-legacy" or (engine is None and sid == "debao-intro"):
        from .debao_intro import DebaoIntro
        return DebaoIntro(deck, W, H)
    from .template import TemplateIntro
    return TemplateIntro(deck, W, H)
