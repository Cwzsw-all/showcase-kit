"""ShowcaseKit 命令行：new / validate / batch / boot / presets / render。

python -m showcase new starship-graybox --preset neon-blue --logo 星盒 ...
python -m showcase validate decks/starship-graybox.json
python -m showcase render --deck decks/starship-graybox.json --mode full
python -m showcase batch decks/*.json
python -m showcase boot install --panel D:\\debao-local-deploy\\panel
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from datetime import date
from pathlib import Path

from . import __version__
from .config import PRESET_DIR, ROOT, list_presets

DEFAULT_TIMELINE = [(0.0, 2.5), (2.5, 5.3), (5.3, 9.1), (9.1, 12.3), (12.3, 15.0)]

_NODE_LAYOUT = {
    1: [(0, 0.1, 0)],
    2: [(-1.6, 0.3, 0), (1.6, 0.3, 0)],
    3: [(0, 0.1, 0), (-2.65, 0.95, 0.35), (2.65, 0.95, 0.35)],
    4: [(0, 0.1, 0), (-2.65, 0.95, 0.35), (2.65, 0.95, 0.35), (0, -1.85, 0.25)],
    5: [(0, 0.1, 0), (-2.65, 0.95, 0.35), (2.65, 0.95, 0.35), (-2.65, -0.95, -0.25), (2.65, -0.95, -0.25)],
    6: [(0, 0.1, 0), (-2.65, 0.95, 0.35), (2.65, 0.95, 0.35), (-2.65, -0.95, -0.25), (2.65, -0.95, -0.25), (0, -1.85, 0.25)],
    7: [(0, 0.1, 0), (-2.65, 0.95, 0.35), (2.65, 0.95, 0.35), (-2.65, -0.95, -0.25), (2.65, -0.95, -0.25), (0, -1.85, 0.25), (0, 1.95, 0.25)],
}


def _layout(n: int):
    if n in _NODE_LAYOUT:
        return _NODE_LAYOUT[n]
    import math
    pts = [(0.0, 0.1, 0.0)]
    for k in range(1, n):
        ang = math.pi * 0.5 + 2.0 * math.pi * (k - 1) / max(1, n - 1)
        pts.append((round(2.65 * math.cos(ang), 2), round(0.1 + 0.95 * math.sin(ang), 2), 0.2 if k % 2 else -0.2))
    return pts


def _slugify(name: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "-", name.strip().lower()).strip("-")
    return s or "showcase"


def _build_deck(args) -> dict:
    slug = _slugify(args.name)
    name = args.name
    logo = args.logo or name
    title = args.title or name
    sub = args.sub or f"{slug.upper()} · SHOWCASE"
    tagline = args.tagline or f"从想法，到可演示的 {title}"
    metrics = [m.strip() for m in (args.metrics or "核心功能完整,工程化落地,开源可复现").split(",") if m.strip()]
    metrics = (metrics + ["", "", ""])[:3]
    url = args.url or f"github.com/Cwzsw-all/{slug}"
    footer = args.footer or f"{slug.upper()} · SHOWCASE"
    brand = args.brand or f"{slug.upper()} / SHOWCASE"
    nodes_txt = [x.strip() for x in (args.nodes or "入口,模块 A,模块 B,模块 C,模块 D,模块 E").split(",") if x.strip()]
    nodes = []
    colors = ["primary", "secondary", "accent"]
    for i, (lab, pos) in enumerate(zip(nodes_txt, _layout(len(nodes_txt)))):
        nodes.append({"id": f"n{i}", "label": lab, "pos": list(pos), "color": colors[i % 3]})
    if args.edges:
        edges = [[nodes[int(a)]["id"], nodes[int(b)]["id"]] for a, b in
                 (e.split("-") for e in args.edges.split(",") if "-" in e)]
    else:
        edges = [["n0", nd["id"]] for nd in nodes[1:]]
        if len(nodes) >= 4:
            edges.append(["n1", "n3"])
        if len(nodes) >= 5:
            edges.append(["n2", "n4"])

    t1, t2, t3, t4, t5 = DEFAULT_TIMELINE
    deck = {
        "id": slug,
        "title": title,
        "engine": "template",
        "preset": args.preset,
        "duration": 15.0,
        "fps": 30,
        "resolution": [1920, 1080],
        "preview_resolution": [960, 540],
        "poster_time": 3.9,
        "seed": args.seed,
        "particles": 18000,
        "captions": {"brand_tag": brand},
        "acts": [
            {
                "id": "terminal", "type": "terminal", "start": t1[0], "end": t1[1], "index": "01 / INIT",
                "index_t": [0.12, 0.5, 1.58, 1.98],
                "overlays": [{
                    "kind": "terminal", "x": 0.5, "y": 0.455, "left_shift": 400,
                    "lines": [
                        {"text": f"$ {slug} init", "font": "mono_bold", "size": 42, "color": "secondary", "glow": 8,
                         "reveal": "typing", "typing": {"start": 0.32, "dur": 0.75, "cursor_until": 1.45}, "t": [0.12, 0.5, 1.58, 1.98]},
                        {"text": f"初始化{title}...", "font": "cjk", "size": 34, "color": "white", "glow": 8, "dy": 86, "t": [0.95, 1.3, 1.58, 1.98]},
                        {"text": "[ok] ready · local demo", "font": "mono", "size": 26, "color": "secondary", "glow": 6, "dy": 152, "t": [1.3, 1.62, 1.58, 1.98]},
                        {"text": "v1.0 · showcase", "font": "mono", "size": 20, "color": "muted", "glow": 4, "dy": 200, "opacity": 0.7, "tracking": 1.0, "t": [1.5, 1.8, 1.58, 1.98]},
                    ],
                }],
            },
            {
                "id": "logo", "type": "logo", "start": t2[0], "end": t2[1], "index": "02 / IDENTITY",
                "index_t": [2.8, 3.15, 4.2, 4.55],
                "logo": {"text": logo},
                "overlays": [
                    {"kind": "text", "text": title, "font": "cjk_bold", "size": 46, "color": "white", "x": 0.5, "y": 0.70, "anchor": "ct", "tracking": 6, "glow": 12, "t": [3.15, 3.6, 4.15, 4.55]},
                    {"kind": "text", "text": sub, "font": "mono", "size": 22, "color": "muted", "x": 0.5, "y": 0.80, "anchor": "ct", "tracking": 3.2, "glow": 6, "t": [3.3, 3.75, 4.1, 4.5]},
                ],
            },
            {
                "id": "graph", "type": "graph", "start": t3[0], "end": t3[1], "index": "03 / ARCHITECTURE",
                "index_t": [5.55, 5.9, 7.9, 8.3],
                "nodes": nodes, "edges": edges,
                "overlays": [
                    {"kind": "text", "text": f"{len(nodes)} 个模块协同运转", "font": "cjk_bold", "size": 46, "color": "white", "x": 0.5, "y": 0.865, "anchor": "ct", "glow": 12, "t": [5.85, 6.3, 7.85, 8.25]},
                    {"kind": "text", "text": "模块化 · 可扩展 · 可复现", "font": "cjk", "size": 26, "color": "muted", "x": 0.5, "y": 0.925, "anchor": "ct", "glow": 6, "t": [6.05, 6.5, 7.8, 8.2]},
                    {"kind": "node_labels", "size": 30, "glow": 8, "backdrop": 0.62, "offset": 62, "dy": -16, "top_offset": 92, "start": 5.9, "step": 0.08, "dur": 0.35, "fade": [7.9, 8.25]},
                ],
            },
            {
                "id": "outcome", "type": "metrics", "start": t4[0], "end": t4[1], "index": "04 / OUTCOME",
                "index_t": [9.35, 9.7, 11.4, 11.8],
                "logo": {"text": logo},
                "overlays": [
                    {"kind": "text", "text": tagline, "font": "cjk_bold", "size": 54, "color": "white", "x": 0.5, "y": 0.575, "anchor": "ct", "glow": 14, "t": [9.65, 10.1, 11.2, 11.6]},
                    {"kind": "metrics_row", "items": metrics, "y": 0.665, "size": 30, "glow": 10, "start": 9.8, "step": 0.1, "dur": 0.35, "fade": [11.15, 11.55]},
                    {"kind": "text", "text": url, "font": "mono_bold", "size": 30, "color": "secondary", "x": 0.5, "y": 0.775, "anchor": "ct", "glow": 12, "t": [10.0, 10.45, 11.2, 11.6]},
                    {"kind": "text", "text": footer, "font": "mono", "size": 20, "color": "muted", "x": 0.5, "y": 0.845, "anchor": "ct", "tracking": 3.0, "glow": 6, "t": [10.15, 10.6, 11.25, 11.65]},
                ],
            },
            {"id": "outro", "type": "outro", "start": t5[0], "end": t5[1]},
        ],
    }
    if args.style:
        deck["transition_style"] = args.style
    return deck


def cmd_new(args):
    deck = _build_deck(args)
    out = Path(args.out) if args.out else ROOT / "decks" / f"{deck['id']}.json"
    if not out.is_absolute():
        out = ROOT / out
    if out.exists() and not args.force:
        print(f"已存在：{out}（加 --force 覆盖）")
        return 1
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(deck, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"已生成模板 deck -> {out}")
    print("下一步：改 JSON 文案/节点后运行 validate 与 render，例如：")
    print(f"  python -m showcase validate {out.relative_to(ROOT)}")
    print(f"  python -m showcase render --deck {out.relative_to(ROOT)} --mode full")
    return 0


def cmd_validate(args):
    from .validate import validate_deck
    bad = 0
    for p in args.decks:
        errors, warnings = validate_deck(p)
        name = Path(p).name
        if errors:
            bad += 1
            print(f"[FAIL] {name}")
            for e in errors:
                print(f"  - {e}")
        else:
            print(f"[OK]   {name}" + (f"（{len(warnings)} 条提醒）" if warnings else ""))
        for w in warnings:
            print(f"  ! {w}")
    return 1 if bad else 0


def _expand_decks(items: list[str]) -> list[Path]:
    out: list[Path] = []
    for it in items:
        p = Path(it)
        if not p.is_absolute():
            p = ROOT / p
        if p.is_dir():
            out.extend(sorted(p.glob("*.json")))
        elif any(ch in it for ch in "*?["):
            out.extend(sorted(ROOT.glob(it)))
        elif p.exists():
            out.append(p)
        else:
            print(f"跳过不存在的路径：{it}")
    return [x for x in dict.fromkeys(out) if x.parent.name != "presets"]


def cmd_batch(args):
    from . import render as R
    from .validate import validate_deck
    decks = _expand_decks(args.decks)
    if not decks:
        print("没有可渲染的 deck")
        return 1
    ok, fail = [], []
    for p in decks:
        errors, _ = validate_deck(p)
        if errors:
            print(f"[skip] {p.name}: {len(errors)} 个校验错误，先运行 validate 查看")
            fail.append(p.name)
            continue
        print(f"\n=== {p.name} ===")
        argv = ["--deck", str(p), "--mode", args.mode]
        if args.workers:
            argv += ["--workers", str(args.workers)]
        if args.width:
            argv += ["--width", str(args.width)]
        if args.height:
            argv += ["--height", str(args.height)]
        try:
            R.main(argv)
            ok.append(p.name)
        except SystemExit as e:
            if e.code not in (0, None):
                fail.append(p.name)
            else:
                ok.append(p.name)
        except Exception as e:
            print(f"[FAIL] {p.name}: {e}")
            fail.append(p.name)
    print(f"\n批量完成：成功 {len(ok)}，失败 {len(fail)}")
    if fail:
        print("失败：" + ", ".join(fail))
    return 1 if fail else 0


# ---------------- 开机动画安装 ----------------
BOOT_START = "<!-- showcase-boot:start -->"
BOOT_END = "<!-- showcase-boot:end -->"
_LEGACY_RE = re.compile(r"<!-- de宝 开机动画[\s\S]*?</script>\s*(?=<div id=\"app\">)")


def _boot_block(video_name: str) -> str:
    src = f"/media/{video_name}"
    return f"""{BOOT_START}
<div id="debaoBoot" aria-hidden="true">
  <video id="debaoBootVideo" src="{src}" muted playsinline preload="auto"></video>
  <div class="debao-boot-hint">点击任意处或按 ESC 跳过</div>
</div>
<style>
#debaoBoot{{position:fixed;inset:0;z-index:2147483000;background:#04070D;display:flex;align-items:center;justify-content:center;opacity:1;transition:opacity .65s ease;overflow:hidden;}}
#debaoBoot video{{width:100%;height:100%;object-fit:contain;display:block;background:#04070D;}}
#debaoBoot .debao-boot-hint{{position:absolute;right:26px;bottom:22px;font-size:12px;letter-spacing:1px;color:rgba(143,163,191,.72);opacity:0;animation:debaoBootHint 1s ease 1.1s forwards;pointer-events:none;user-select:none;}}
@keyframes debaoBootHint{{to{{opacity:1;}}}}
#debaoBoot.debao-boot-out{{opacity:0;pointer-events:none;}}
</style>
<script>
(function(){{
  var el=document.getElementById('debaoBoot');
  if(!el) return;
  if(/[?&]boot=0(?:&|$)/.test((location.search||'').toLowerCase()) || location.hash==='#noboot'){{ el.remove(); return; }}
  var v=document.getElementById('debaoBootVideo');
  var done=false, t0=Date.now();
  function finish(){{
    if(done) return; done=true;
    window.__debaoBootDone=true;
    try{{ v.pause(); }}catch(e){{}}
    el.classList.add('debao-boot-out');
    setTimeout(function(){{ try{{ el.remove(); }}catch(e){{}} }}, 720);
  }}
  window.__debaoBootSkip=finish;
  el.addEventListener('click',finish);
  window.addEventListener('keydown',function(e){{
    if(done) return;
    e.preventDefault(); e.stopPropagation();
    if(e.key==='Escape'||e.key==='Enter'||e.key===' '||e.key==='Spacebar'){{ finish(); }}
  }},true);
  v.addEventListener('ended',finish);
  v.addEventListener('error',finish);
  try{{ var p=v.play(); if(p&&p.catch){{ p.catch(function(){{ finish(); }}); }} }}catch(e){{ finish(); }}
  var guard=setInterval(function(){{
    if(done){{ clearInterval(guard); return; }}
    var t=Date.now()-t0;
    if((v.readyState<2 && t>6000) || t>16500){{ clearInterval(guard); finish(); }}
  }},300);
}})();
</script>
{BOOT_END}
"""


def _panel_paths(panel: str):
    p = Path(panel)
    if not p.is_absolute():
        p = ROOT / p
    return p, p / "public" / "index.html", p / "media"


def cmd_boot(args):
    panel, index, media = _panel_paths(args.panel)
    if not index.exists():
        print(f"找不到面板首页：{index}")
        return 1
    html = index.read_text(encoding="utf-8")
    video = Path(args.video)
    if not video.is_absolute():
        video = ROOT / video
    video_name = f"{args.name}.mp4"
    media_file = media / video_name
    has_marker = BOOT_START in html
    has_legacy = 'id="debaoBoot"' in html and not has_marker

    if args.action == "status":
        print(f"面板：{panel}")
        print(f"注入块：{'已安装（showcase 标记）' if has_marker else ('已安装（手动块）' if has_legacy else '未安装')}")
        if media_file.exists():
            print(f"视频：{media_file}（{media_file.stat().st_size / 1e6:.2f} MB）")
        else:
            print(f"视频：缺失（{media_file}）")
        print(f"跳过方式：{args.url}?boot=0 或 #noboot")
        return 0

    if args.action == "uninstall":
        if has_marker:
            html2 = re.sub(re.escape(BOOT_START) + r"[\s\S]*?" + re.escape(BOOT_END) + r"\s*", "", html, count=1)
        elif has_legacy:
            html2 = _LEGACY_RE.sub("", html, count=1)
        else:
            html2 = html
        if html2 != html:
            index.write_text(html2, encoding="utf-8")
            print(f"已从 {index.name} 移除开机动画块")
        else:
            print("index.html 中没有开机动画块")
        if media_file.exists():
            media_file.unlink()
            print(f"已删除视频：{media_file}")
        return 0

    # install
    if not video.exists():
        print(f"找不到视频：{video}（先渲染 1080p 成片）")
        return 1
    media.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(video, media_file)
    print(f"视频已就位：{media_file}（{media_file.stat().st_size / 1e6:.2f} MB）")
    block = _boot_block(video_name)
    if has_marker:
        html2 = re.sub(re.escape(BOOT_START) + r"[\s\S]*?" + re.escape(BOOT_END) + r"\s*", lambda m: block, html, count=1)
        index.write_text(html2, encoding="utf-8")
        print("已更新 index.html 中的开机动画块")
    elif has_legacy:
        html2 = _LEGACY_RE.sub(lambda m: block, html, count=1)
        index.write_text(html2, encoding="utf-8")
        print("已把手动注入块升级为 showcase 标记块（支持一键卸载）")
    else:
        bak = index.with_name(index.name + f".bak-{date.today():%Y%m%d}")
        if not bak.exists():
            shutil.copyfile(index, bak)
            print(f"已备份：{bak.name}")
        m = re.search(r"<body[^>]*>\s*", html)
        if not m:
            print("index.html 中找不到 <body> 标签")
            return 1
        html2 = html[:m.end()] + block + html[m.end():]
        index.write_text(html2, encoding="utf-8")
        print("已注入开机动画块到 index.html")
    print(f"完成。打开 {args.url} 即可看到开机动画（?boot=0 跳过）")
    return 0


def cmd_presets(_args):
    for name in list_presets():
        d = json.loads((PRESET_DIR / f"{name}.json").read_text(encoding="utf-8"))
        print(f"{name:<14} {d.get('description', '')}  转场={d.get('transition_style', 'morph_flow')}")
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] not in {"new", "validate", "batch", "boot", "presets", "version", "render"}:
        from . import render as R
        R.main(argv)
        return
    cmd, rest = argv[0], argv[1:]

    if cmd == "render":
        from . import render as R
        R.main(rest)
        return
    if cmd == "version":
        print(f"showcase-kit {__version__}")
        return
    if cmd == "presets":
        sys.exit(cmd_presets(None))
    if cmd == "validate":
        ap = argparse.ArgumentParser(prog="showcase validate")
        ap.add_argument("decks", nargs="+")
        sys.exit(cmd_validate(ap.parse_args(rest)))
    if cmd == "batch":
        ap = argparse.ArgumentParser(prog="showcase batch")
        ap.add_argument("decks", nargs="+", help="deck 文件、目录或通配符（如 decks/*.json）")
        ap.add_argument("--mode", choices=["preview", "full"], default="full")
        ap.add_argument("--workers", type=int, default=None)
        ap.add_argument("--width", type=int, default=None)
        ap.add_argument("--height", type=int, default=None)
        sys.exit(cmd_batch(ap.parse_args(rest)))
    if cmd == "new":
        ap = argparse.ArgumentParser(prog="showcase new", description="从模板生成一个新的项目片头 deck JSON")
        ap.add_argument("name", help="项目名（同时作为 slug 与默认 logo 文案）")
        ap.add_argument("--preset", default="geek-amber", help=f"预设配色（可用：{', '.join(list_presets())}）")
        ap.add_argument("--logo", default=None, help="粒子 Logo 文案（默认用项目名）")
        ap.add_argument("--title", default=None, help="中文主标题")
        ap.add_argument("--sub", default=None, help="英文副标题")
        ap.add_argument("--tagline", default=None, help="成果卡标语")
        ap.add_argument("--metrics", default=None, help="三项指标，逗号分隔")
        ap.add_argument("--url", default=None, help="成果卡链接")
        ap.add_argument("--footer", default=None, help="成果卡页脚")
        ap.add_argument("--brand", default=None, help="左上角品牌标签")
        ap.add_argument("--nodes", default=None, help="架构图节点，逗号分隔（建议 5–6 个）")
        ap.add_argument("--edges", default=None, help="自定义连线，如 0-1,0-2（默认星型+环形补充）")
        ap.add_argument("--style", default=None, help="转场风格：morph_flow/scatter_wave/orbit/dissolve")
        ap.add_argument("--seed", type=int, default=20261227)
        ap.add_argument("--out", default=None)
        ap.add_argument("--force", action="store_true")
        sys.exit(cmd_new(ap.parse_args(rest)))
    if cmd == "boot":
        ap = argparse.ArgumentParser(prog="showcase boot", description="把成片装成 de宝 面板开机动画")
        ap.add_argument("action", choices=["install", "uninstall", "status"])
        ap.add_argument("--panel", default=r"D:\debao-local-deploy\panel")
        ap.add_argument("--video", default="out/debao-intro-1080p.mp4")
        ap.add_argument("--name", default="debao-boot")
        ap.add_argument("--url", default="http://127.0.0.1:3200/")
        sys.exit(cmd_boot(ap.parse_args(rest)))


if __name__ == "__main__":
    main()
