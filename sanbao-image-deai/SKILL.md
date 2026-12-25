---
name: sanbao-image-deai
description: "Use to adjust existing images with grain, color, resampling, and recompression, or clean metadata in batches. Not for generating images, detecting AI origin, or removing watermarks."
metadata:
  author: sanbao
  tags: [images, post-processing, local]
---

# sanbao-image-deai(图片去AI化)

A portable Python implementation based on humanize-image / deai-image, not an awesome-genmedia API adaptation. Requires Python 3.10+, Pillow, and NumPy; no API key, model service, ImageMagick, ExifTool, or Bash. Once dependencies are installed, processing is offline.

## 脚本入口

脚本路径相对本技能目录；从其他工作区调用时使用绝对路径，具体参数遵循下文流程。

| 脚本 | 用途 |
| --- | --- |
| `scripts/check_deps.py` | 检查所需本地依赖 |
| `scripts/humanize.py` | 按强度处理已有图片，支持批量与报告 |

## Setup

Replace `<skill-dir>` with this skill's absolute directory. Use an available Python 3.10+ interpreter (`python`, `python3`, or Windows `py -3` as appropriate).

```bash
python "<skill-dir>/scripts/check_deps.py"
python -m pip install -r "<skill-dir>/requirements.txt"
python "<skill-dir>/scripts/check_deps.py"
```

Run the dependency check first; install only when requested or already authorized, using the same interpreter's pip. Otherwise report missing dependencies. The skill bundles neither Python nor packages. For isolation, follow [references/usage.md](references/usage.md) rather than silently modifying a global environment.

## Process

Input must be an existing image or directory. Default to `medium`; use `light` to retain more detail or `heavy` for pronounced grain. The pipeline applies EXIF orientation, grain, color changes, blur/sharpening, down/up resampling, JPEG recompression where applicable, and a fresh pixel container.

```bash
python "<skill-dir>/scripts/humanize.py" "input.png" --strength light -o "output.png"
python "<skill-dir>/scripts/humanize.py" "input.jpg" --strength medium --seed 42
python "<skill-dir>/scripts/humanize.py" "images" --batch --recursive -o "results"
python "<skill-dir>/scripts/humanize.py" "input.png" --metadata-only -o "clean.png"
```

Default output is `<stem>_humanized.png` or `.jpg`. Batch output defaults to `humanized_output` inside the input directory; filenames include original extensions to avoid same-stem collisions. Transparent input defaults to PNG. Explicit JPEG output composites on white or `--background "#RRGGBB"`. Read [references/usage.md](references/usage.md) for detailed options.

## Constraints

- Never overwrite the source, including through links or `--overwrite`. Existing outputs are protected unless replacement is requested.
- `--metadata-only` (legacy alias `--no-metadata`) skips texture changes but still decodes/re-encodes. JPEG is not lossless. Orientation is retained visually; EXIF/XMP/ICC are not copied. This does not guarantee removal of pixel-embedded watermarks, and is unsuitable when the original ICC must survive.
- Do not call the output an authentic camera photograph or invent AI detection pass rates; this skill has no detector.
- Animated, multipage, or unreadable inputs fail without silently discarding frames. Batch processing continues and reports each failure; any failure produces a nonzero exit code.
- Verify exit status, images, and any JSON report. Inspect grain, color, edges, and transparency. Report the actual profile, output paths, and failures.

## Report

```bash
python "<skill-dir>/scripts/humanize.py" "images" --batch -o "results" --report "results/report.json"
```

Reports include per-image input/output SHA-256, dimensions, format, parameters, and success/failure lists, without AI detection conclusions. Deliver relevant output links and a brief result.

See `LICENSE` for upstream attribution and licensing.
