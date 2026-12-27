# ShowcaseKit

离线 CPU 粒子片头生成器：写一份 `deck.json` 描述你的项目，用纯 Python + NumPy + Pillow 逐帧渲染 3D 字符/点云粒子动画，ffmpeg 编码成 1080p / 4K MP4。

- 无需 GPU、无需联网、不调用任何模型 API —— 渲染 0 积分，只吃 CPU
- 相同 seed 逐像素可复现；4K 自动提升粒子密度（18,000 → 72,000 粒子）
- 模板驱动：终端打字 → 粒子 Logo → 架构图 → 成果卡 → 星域收束，5 类场景 + 4 种粒子形态转场
- 自带 CLI：生成模板、校验、预览、批量渲染，还能把成片装成面板/应用的开机动画

## 示例

**de宝 · 本地 AI 工作台**（`decks/debao-intro.json`）

<img src="assets/debao-intro.gif" width="720" alt="de宝 片头演示">

**星盒 · 太空射击原型**（`decks/starship-graybox.json`，仅改 JSON 生成）

<img src="assets/starship-graybox.gif" width="720" alt="星盒 片头演示">

| de宝 封面 | 星盒 封面 |
| --- | --- |
| <img src="assets/debao-poster.jpg" width="380"> | <img src="assets/starship-poster.jpg" width="380"> |

## 特性

- **纯 CPU 软光栅**：加色 splat + 1/4 分辨率辉光 bloom + 文字 sprite + 暗角/扫描线/色调映射
- **粒子形态迁移**：每个粒子按 x 排序配对、从左到右波次错峰，经历「脱离原物体 → 旋成流云 → 弧线落入新形态」三段旅程，并叠加按速度衰减的拖尾；4 种转场风格（`morph_flow` / `scatter_wave` / `orbit` / `dissolve`）
- **模板化场景**：`terminal`（逐字打字+光标）、`logo`（文字 / PNG / JPG / WebP / SVG 点云）、`graph`（任意节点与连线，标签跟随 3D 投影）、`metrics`（成果卡：Logo+光环+丝带）、`outro`（星域散开）；叠加层声明式配置，时间窗自由控制
- **预设系统**：5 套配色预设（`geek-amber` / `neon-blue` / `cyber-violet` / `ember-red` / `matrix-green`），deck 一行 `"preset"` 继承
- **分辨率自适应**：粒子数、远景星按面积缩放；4K（3840×2160@30fps）15 秒 6 进程约 3 分钟渲染 + 编码
- **开机动画一键安装**：`showcase boot install` 把成片注入 Web 面板首页（支持跳过、兜底自动进入、一键卸载）

## 快速开始

```powershell
pip install -r requirements.txt

# 生成新项目 deck（之后只改 JSON 就能出片）
python -m showcase new starship-graybox --preset neon-blue --logo 星盒 --title "太空射击原型" `
    --tagline "从灰盒原型，到可玩的太空射击" --metrics "110+ C# 脚本,2.4 万行代码,Unity 6 原型" `
    --url "github.com/Cwzsw-all/starship-graybox" --nodes "玩家控制,武器系统,敌机 AI,波次生成,护盾与生命,HUD 与结算"

# 校验 / 渲染 / 批量
python -m showcase validate decks/starship-graybox.json
python -m showcase render --deck decks/starship-graybox.json --mode full
python -m showcase batch decks/*.json --mode full

# 静帧 + 拼图（调参最快）
python -m showcase render --deck decks/debao-intro.json --mode stills --times "1.8,2.6,3.9,5.2,7.2,9.1,10.9,11.9,12.3"

# 预览 960x540@15fps / 1080p 成片 / 4K 成片
python -m showcase render --deck decks/debao-intro.json --mode preview
python -m showcase render --deck decks/debao-intro.json --mode full
python -m showcase render --deck decks/debao-intro.json --mode full --width 3840 --height 2160 --workers 6
```

## CLI 命令

| 命令 | 作用 |
| --- | --- |
| `showcase new <name>` | 用模板生成 15s deck（`--preset/--logo/--title/--sub/--tagline/--metrics/--url/--footer/--brand/--nodes/--edges/--style/--seed`） |
| `showcase validate <deck...>` | 校验字段、时间轴重叠、节点/边引用、颜色、字体文件、转场风格；有错退出码 1 |
| `showcase presets` | 列出内置预设与默认转场 |
| `showcase render --deck ... --mode stills\|preview\|full` | 渲染静帧 / 预览 / 成片（`--width/--height/--fps/--workers/--keep-frames`） |
| `showcase batch <deck/目录/通配符> [--mode preview\|full]` | 批量渲染多个项目，失败继续并汇总 |
| `showcase boot install\|uninstall\|status [--panel <panel_dir>] [--video <mp4>]` | 把成片装成 Web 面板开机动画 / 卸载 / 查看状态（幂等，支持标记块与备份） |

## deck 结构（模板引擎）

```jsonc
{
  "id": "starship-graybox",
  "title": "太空射击原型",
  "engine": "template",
  "preset": "neon-blue",            // 继承配色/字体/转场，可用同名字段覆盖
  "duration": 15.0, "fps": 30, "resolution": [1920, 1080],
  "poster_time": 3.9, "seed": 20261228, "particles": 18000,
  "transition_style": "morph_flow", // morph_flow | scatter_wave | orbit | dissolve
  "transition_sec": 2.0,
  "acts": [
    { "id": "terminal", "type": "terminal", "start": 0.0, "end": 2.5, "index": "01 / INIT",
      "overlays": [{ "kind": "terminal", "x": 0.5, "y": 0.455, "left_shift": 400,
                     "lines": [{ "text": "$ starship-graybox init", "font": "mono_bold", "size": 42,
                                 "color": "secondary", "reveal": "typing",
                                 "typing": { "start": 0.32, "dur": 0.75, "cursor_until": 1.45 },
                                 "t": [0.12, 0.5, 1.58, 1.98] }] }] },
    { "id": "logo", "type": "logo", "start": 2.5, "end": 5.3,
      "logo": { "text": "星盒" },          // 或 { "image": "assets/logo.png" } / { "svg": "assets/logo.svg" }
      "overlays": [{ "kind": "text", "text": "太空射击原型", "font": "cjk_bold", "size": 46,
                     "color": "white", "x": 0.5, "y": 0.70, "anchor": "ct", "t": [3.15, 3.6, 4.15, 4.55] }] },
    { "id": "graph", "type": "graph", "start": 5.3, "end": 9.1,
      "nodes": [{ "id": "n0", "label": "玩家控制", "pos": [0, 0.1, 0], "color": "primary" }],
      "edges": [["n0", "n1"]],
      "overlays": [{ "kind": "node_labels", "size": 30, "start": 5.9, "step": 0.08, "fade": [7.9, 8.25] }] },
    { "id": "outcome", "type": "metrics", "start": 9.1, "end": 12.3,
      "logo": { "text": "星盒" },
      "overlays": [{ "kind": "metrics_row", "items": ["110+ C# 脚本", "2.4 万行代码", "Unity 6 原型"] }] },
    { "id": "outro", "type": "outro", "start": 12.3, "end": 15.0 }
  ]
}
```

完整示例见 [`decks/starship-graybox.json`](decks/starship-graybox.json)；叠加层 `t: [in0, in1, out0, out1]` 控制淡入淡出窗口，`overlays[].kind` 支持 `text` / `terminal` / `node_labels` / `metrics_row`。

## 预设

| 预设 | 配色 | 默认转场 |
| --- | --- | --- |
| `geek-amber` | 深空蓝黑 + 琥珀/薄荷/天青 | morph_flow |
| `neon-blue` | 深蓝黑 + 暖橙/天蓝/紫罗兰 | morph_flow |
| `cyber-violet` | 深紫黑 + 紫罗兰/青/粉 | orbit |
| `ember-red` | 暗红黑 + 珊瑚橙/暖金/玫红 | scatter_wave |
| `matrix-green` | 墨绿黑 + 荧光绿/青柠/青 | dissolve |

## 字体与素材

- 字体解析顺序：绝对路径 → 项目根相对路径 → `showcase/fonts/` → 系统字体目录（Windows `C:\Windows\Fonts`、Linux `/usr/share/fonts`、macOS `/Library/Fonts`）。
- 预设默认引用 Windows 自带字体（`msyhbd.ttc` / `msyh.ttc` / `consola.ttf` / `consolab.ttf`），仓库不分发商业字体。
- 跨平台：把开源字体（如 Noto Sans SC、JetBrains Mono，OFL）放进 `showcase/fonts/`，在预设或 deck 的 `fonts` 中写文件名即可。
- Logo 素材：文字直接采样；PNG/JPG/WebP 有透明通道用 alpha、否则用亮度；SVG 优先 cairosvg，否则用本机 Edge 无头截图转 PNG（缓存于 `out/.cache/`）。

## 目录结构

```
decks/                       示例 deck：debao-intro.json（旧引擎保真）、starship-graybox.json（模板引擎）
assets/                      示例 GIF / 封面 JPG（README 展示用）
showcase/
  config.py                  读取 deck、合并预设、颜色转换、字体解析
  timeline.py                缓动/窗口函数
  camera.py                  透视相机 + 关键帧运镜
  glyphs.py                  文字 / 图片 / SVG → 点云采样
  raster.py                  加色 splat、辉光 bloom、文字 sprite、色调映射
  qa.py                      关键帧拼图
  validate.py                deck 校验
  cli.py / __main__.py       CLI（new/validate/batch/boot/presets/render）
  render.py                  渲染入口（stills/preview/full、多进程、ffmpeg、manifest）
  presets/                   5 套预设
  scenes/debao_intro.py      de宝 专用旧引擎（逐像素保真）
  scenes/template.py         通用模板引擎（5 类场景 + 4 种转场）
out/                         渲染产物（已 gitignore）
```

## 性能（AMD Ryzen 7 8845H / 8 核 16 线程，纯 CPU）

| 模式 | 分辨率 | 帧数 | 耗时 | 产物 |
| --- | --- | --- | --- | --- |
| preview | 960×540 @15fps | 225 | 数秒 | 2–4 MB |
| full 1080p | 1920×1080 @30fps | 450 | 约 40–48s（8 进程） | 约 29 MB |
| full 4K | 3840×2160 @30fps | 450 | 193s 渲染 + 编码（6 进程，72,000 粒子） | 75.3 MB |

## 开机动画安装

`python -m showcase boot install --panel <面板目录> --video out/debao-intro-1080p.mp4` 会：

1. 复制视频到 `<panel>/media/debao-boot.mp4`
2. 在 `<panel>/public/index.html` 的 `<body>` 开头注入带 `<!-- showcase-boot:start/end -->` 标记的全屏启动层（首次安装自动备份 `index.html.bak-YYYYMMDD`）
3. 打开面板即全屏播放片头，结束 / 点击 / ESC / Enter / 空格跳过，0.65s 淡出露出面板；视频缺失或超 16.5s 自动兜底；`?boot=0` 或 `#noboot` 临时跳过
4. `boot uninstall` 一键移除注入块并删除视频；`boot status` 查看状态

## 已验证

- `showcase new` 仅用参数生成星盒 deck，未改任何 `.py` 即渲染出 1080p 成片；两个示例 deck `validate` 均通过
- 同一 seed 新进程重渲关键帧，与成片 poster 逐像素一致（1080p 与 4K）
- PNG 与 SVG logo 采样测试通过（SVG 经 Edge 无头转 PNG）
- `boot` 命令在真实面板验证：安装 / 卸载 / 重装幂等，浏览器实测首屏全屏片头 → 约 15s 自动进入面板 → `?boot=0` 立即显示面板

## License

[MIT](LICENSE)
