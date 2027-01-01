---
name: sanbao-pdf-to-images
description: "将 PDF 按页批量转为编号图片，默认自动识别原图像素与页面内容、选择保留原图或合适 DPI，生成逐页质量报告，可选文字水印及指定目录。适用于 PDF 转图片、保真导出、批量拆图和加水印，不用于单独提取全部内嵌插图或拆成多个 PDF。"
metadata:
  author: sanbao
  tags: [pdf, images, export]
---

# sanbao-pdf-to-images(PDF转图片)

执行 [scripts/pdf_to_images.py](scripts/pdf_to_images.py)，不要临时重写转换逻辑。输出完整可见页面，保留文字、插图、批注和页面方向，原 PDF 不变。默认自动判断清晰度，不能承诺恢复原文件中已经模糊或缺失的细节。

## 脚本入口

脚本路径相对本技能目录；从其他工作区调用时使用绝对路径，具体参数遵循下文流程。

| 脚本 | 用途 |
| --- | --- |
| `scripts/pdf_to_images.py` | 识别清晰度并将 PDF 按页导出 |
| `scripts/preview_watermarks.py` | 预览文字水印的位置与效果 |

## 默认行为

- `教材.pdf` → 同级 `教材/1.png`、`教材/2.png`、`教材/3.png`……；编号从 1 开始，不补零，对应原 PDF 页码。
- 输出目录不存在时自动创建。默认 PNG 无损保存、`--dpi auto` 自动清晰度；手动指定 `--dpi 300` 时优先遵从。只有用户需要较小文件时才选 `--format jpg`，并说明 JPG 有损，不能称为无损保真。
- 接受多个 PDF、通配符和文件夹；文件夹默认只处理直属 PDF，用户要求包含子目录时加 `--recursive`。
- 批量时默认最多同时转换 4 个 PDF，可用 `--workers` 调整。同一 PDF 中连续且 DPI 相同的页面合并渲染；水印和原图导出逐张处理，不将整本 PDF 的图像同时载入内存。高分辨率大文件批量时可降低并发。
- 已有目标编号图片时，默认该 PDF 报错且不写入。用户明确要求覆盖时用 `--existing overwrite`；用户要求接着补图时用 `--existing skip`，只复用非空同名文件，不校验其来源或清晰度。
- 不删除旧目录中的其他文件或超出当前 PDF 页数的图片。覆盖后若有旧的多余编号图，报告用户，不当作本次输出。

## 调用

以下命令中的 `<skill>` 为本技能的绝对路径，路径含空格时始终加引号。

```powershell
python "<skill>/scripts/pdf_to_images.py" "./input/教材.pdf"
python "<skill>/scripts/pdf_to_images.py" "./input/教材.pdf" --output "./output/教材图片"
python "<skill>/scripts/pdf_to_images.py" "./input/a.pdf" "./input/b.pdf"
python "<skill>/scripts/pdf_to_images.py" "./input" --recursive --workers 4
python "<skill>/scripts/pdf_to_images.py" "./input/*.pdf" --output "./output" --format jpg
```

指定 `--output` 时：仅发现一个 PDF，直接写入该目录；发现多个 PDF，则分别写入 `输出目录/PDF文件名/`。若不同 PDF 会写入同一目录，程序在转换前报错；应按来源分组调用并指定不同目录，不擅自改名。

## 自动清晰度与品质

默认直接执行即可，无需先询问用户 DPI。每页独立分析，逻辑在 [scripts/quality.py](scripts/quality.py)：

| 页面情况 | 自动处理 |
| --- | --- |
| 已确认单张不透明图片完整铺满页面 | 保留内嵌图片原始像素，PNG 不重新缩放；原图较小时不因凑 DPI 而放大 |
| 矢量文字、表格、线条 | 完整渲染，默认至少 300 DPI |
| 混合内容或无法安全直接导出的图片页 | 完整渲染，采用至少 300 DPI，并结合图片实际显示尺寸、旋转、缩放计算有效 DPI；有需要时高于 300 DPI |
| 用户明确给定 DPI | 按指定 DPI 完整渲染；可能低于源图细节时写入报告，不声称自动保真 |

原图保留仅用于经过严格检查的简单整页图，不是发现图片就提取。额外文字、批注、裁剪、旋转、透明蒙版、特殊颜色或复杂图形状态等均不走原图捷径，避免遗漏页面内容。原图解码失败时改为完整页面渲染；自动分析无法可靠完成时明确报错，允许用户选择手动 DPI，不静默退到低分辨率。

每个输出目录会额外生成 `quality-report.json`，记录各页原图像素、有效 DPI、输出像素、原图/渲染策略及原因，低分辨率源图和 JPG 有损等情况写入警告。`--existing skip` 复用的旧图标为 `reused_unverified`，不可把它们当作已通过自动品质校验。已有非本工具或来源不同的同名报告不覆盖。

默认单页最多 80 百万像素，超过时停止该 PDF 并提示，不悄悄降低分辨率。确需超大图片且资源充足时可用 `--max-megapixels` 调高，或由用户明确选择较低 DPI。所有新图片在临时目录内检查页码、数量、尺寸和文件可读性后发布。此检查不等同于识别每个字是否正确，不能承诺所有 PDF 在任何放大倍率下都无细节损失。

```powershell
python "<skill>/scripts/pdf_to_images.py" "./input/教材.pdf"
python "<skill>/scripts/pdf_to_images.py" "./input/教材.pdf" --dpi 300
python "<skill>/scripts/pdf_to_images.py" "./input/教材.pdf" --dpi auto --max-megapixels 120
```

## 可选文字水印

不传 `--watermark` 时不添加水印。用户要求加水印但未给文字时，先问具体文字；可先用“水印示例”生成位置预览，不把占位文字当作正式水印，不推断品牌或署名。

只提供 B、C、D 三种水印样式，添加水印时默认使用 D：淡色平铺（`tile`），每页固定 3 处，分别在页面上、中、下方居中（垂直中心约为页高的 1/6、1/2、5/6）。灰色、不透明度 0.12、倾斜 30 度，字号维持原来的短边约 2.8%，不因数量减少而放大。三种样式均保持图片尺寸。用户只给水印文字时直接采用默认样式，不必重复询问位置。不能保证角落有留白，不宣称自动避开正文。

| `--watermark-position` | 效果 | 默认不透明度 |
| --- | --- | --- |
| B：`bottom-right` | 原图右下角叠加 | 0.35 |
| C：`diagonal` | 中央斜向大字 | 0.15 |
| D：`tile`（默认） | 上、中、下方居中各 1 处，共 3 处淡色斜向水印 | 0.12 |

用户需要比较位置时，用已有的一张导出图片先生成 B、C、D 三种真实效果，展示 `comparison.png` 或打开 `index.html`：

```powershell
python "<skill>/scripts/preview_watermarks.py" "./input/教材/1.png" --output "./preview/水印位置"
```

预览目录需避免已有同名预览文件；可用 `--text "指定文字"` 替换占位文字。预览只写入指定目录，不改输入图片。没有导出图片时，先单独渲染一页用于预览，不为试位置转换整批资料。

```powershell
python "<skill>/scripts/pdf_to_images.py" "./input/教材.pdf" --watermark "你的资料名称"
python "<skill>/scripts/pdf_to_images.py" "./input/教材.pdf" --output "./output/带水印" --watermark "你的资料名称" --watermark-position tile --watermark-opacity 0.12
```

可选 `--watermark-color "#666666"`、`--watermark-font "<实际字体文件路径>"`、`--watermark-font-size 32`（像素）、`--watermark-angle 30`（只作用于斜向和平铺）。字号默认随页面尺寸调整，长文字会缩小以适应页面；过长而无法适配时报错。Windows 默认优先使用微软雅黑，其他系统若缺少中文字体需指定支持水印文字的字体。

水印在临时目录内逐张处理，所有页面处理成功后发布，不把整本图片同时放进内存。重新导出从原 PDF 渲染，不会叠加旧水印。`--watermark` 禁止与 `--existing skip` 同用，以免混用无水印或旧水印图片；需要已有图片加水印时，从原 PDF 重新导出至新目录，只有用户明确要求覆盖才用 `--existing overwrite`。添加功能本身不代表可以覆盖此前导出的图片。

## 依赖与执行

转换依赖 Python 的 `pypdf`、`Pillow` 以及 Poppler 的 `pdfinfo`、`pdftoppm`。Python 包缺少时用 `python -m pip install pypdf Pillow` 安装；不因缺少分析依赖而跳过自动清晰度。先检查 PATH 中的 `pdfinfo`、`pdftoppm`（macOS/Linux 可用 `command -v`，Windows 可用 `Get-Command`）；宿主提供依赖管理能力时也可使用。工具未在 PATH 时传 `--poppler-bin "包含两个程序的目录"`，或设置 `PDF_TO_IMAGES_POPPLER`。不要把带版本号的运行时绝对路径写入技能。

按用户给出的输入范围执行，不默认扫描整个工作区。文件夹批量处理时，一个 PDF 失败后继续处理其他 PDF，最终以非零退出码报告失败。每本先在输出目录的临时子目录渲染，核对页码和数量后发布为最终编号图片。

执行后根据脚本汇总报告成功/失败 PDF 数、生成/复用图片数、实际输出路径和主要清晰度策略。用户关注品质时查看 `quality-report.json`，有低分辨率源图或手动降低 DPI 时如实说明。失败不可描述为全部完成。数字文件名按数值对应页面；某些软件按字符串排序会显示成 `1、10、11、2`，不要因此擅自补零改名。
