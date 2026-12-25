---
name: sanbao-watermark-gen
description: "Use to add text or logo watermarks to local PDF, HTML, and static images, with preview and batch processing. Not for watermark removal, PDF rasterization, or AI image generation."
metadata:
  author: sanbao
  tags: [watermarks, pdf, images]
---

# sanbao-watermark-gen(水印生成)

Use `scripts/watermark.py` for local PDF, HTML, and image processing. Do not upload documents. Keep originals intact. Preserve PDF page content and HTML layout, links, and scripts.

## 脚本入口

脚本路径相对本技能目录；从其他工作区调用时使用绝对路径，具体参数遵循下文流程。

| 脚本 | 用途 |
| --- | --- |
| `scripts/watermark.py` | 预览并添加 PDF、HTML 或静态图片水印 |

## Invocation

Find a Python interpreter with `pymupdf` installed; image watermarks require `Pillow`. HTML additionally requires `beautifulsoup4`, `Pillow`, and `playwright` plus a local Chromium/Edge/Chrome browser. On this machine, use Python 3.11 at `D:/Program Files/Python/Python311/python.exe`. Run the helper's `--help` for arguments. Install only missing dependencies into a suitable local environment. `WATERMARK_BROWSER` can select a browser executable.

Resolve a local PDF, HTML/HTM, static image file, or folder and the watermark content. Image targets require `Pillow`. Choose one content type per job: `--text`, UTF-8 `--text-file`, or `--image PATH` (the Logo asset, not the target). If content is absent, ask for text or a local image; never silently reuse content from a previous job. A folder mixing PDF, HTML, and image targets requires `--format pdf|html|image`; do not silently omit a format. `--recursive` includes subfolders only when requested. The exact Logo asset path is excluded from batch targets.

Text supports multiple lines and the exact variables `{日期}` / `{date}` (local `YYYY-MM-DD`) and `{文件名}` / `{filename}` (source basename without extension). For shell-sensitive or multiline text, use a UTF-8 text file with `--text-file`; never interpolate untrusted text into shell code. Do not place passwords in commands, job files, or saved styles. Use `--password-env` with an environment variable or interactive `--ask-password`.

Examples, relative to this skill directory:

```powershell
python scripts/watermark.py preview "C:/docs/input.pdf" --text "内部资料 {日期}"
python scripts/watermark.py preview "C:/docs" --text "内部资料" --pages "2-5,8" --skip-first
python scripts/watermark.py preview "C:/docs/input.pdf" --image "C:/brand/logo.png"
python scripts/watermark.py preview "C:/docs" --image "C:/brand/logo.png" --position bottom-right --image-width 18 --opacity 0.35
python scripts/watermark.py preview "C:/docs/input.pdf" --image "C:/brand/logo.png" --mode tile --angle 45
python scripts/watermark.py preview "C:/docs/report.html" --text "内部资料 {日期}"
python scripts/watermark.py preview "C:/docs/report.html" --image "C:/brand/logo.png" --position bottom-right
python scripts/watermark.py preview "C:/docs" --format html --text "内部资料"
python scripts/watermark.py preview "C:/photos/photo.jpg" --text "内部资料 {日期}"
python scripts/watermark.py preview "C:/photos/photo.png" --image "C:/brand/logo.png" --position bottom-right
python scripts/watermark.py preview "C:/photos" --format image --text "仅供审阅"
python scripts/watermark.py apply --job "C:/docs/watermarked/.previews/JOB/job.json" --confirm-preview
python scripts/watermark.py apply "C:/docs/input.pdf" --text "仅供审阅"
```

## Preview And Confirmation

- Use `preview` on first use and whenever style or watermark type changes. The script merges the last saved style with explicitly supplied flags when the content type matches. Text defaults: automatic color, 22% opacity, 45 degree tiled text, automatic font size and outline. Image defaults: one centered logo, 22% opacity, zero rotation, width 22% of the page, and 24-point page margins.
- Show the emitted PNGs inline. PDF samples include actual selected light/dark/mixed pages when available. HTML previews include desktop/mobile top and bottom views, and first/last printed-page images with a preview PDF. Image previews show the first ready input, scaled down to at most 1400 pixels per side. Explain that a batch preview samples one file. Do not claim all files were visually inspected.
- Wait for the user's approval of those images. Only then run `apply --job ... --confirm-preview`. This saves the approved style, without text, passwords, source PDF/Logo paths, or page-selection settings. Image styles include the approved asset's SHA-256 fingerprint, not its contents.
- Later requests with exactly the saved style can use direct `apply`. A style change or first use is rejected by direct apply and must go through preview. A previous preview approval does not approve a newly generated preview.
- If the user changes content, page selection, source files, or style after preview, create a new preview; do not edit its job JSON. Source PDF and Logo hashes are checked at apply time. If a text style was already confirmed, ordinary later jobs may use new text without another preview unless requested. A different or edited Logo requires a new preview even when its filename stays the same; identical image bytes at another path may reuse the confirmed image style.
- A preview can contain sensitive PDF content: leave it in the local output directory, and do not send it to other services.
- HTML previews run in an offline browser context: local CSS, images, and scripts remain available; network resources and network-dependent applications may be absent. Do not claim offline previews validate an online application. Review the actual screenshots and print preview before seeking confirmation. PDF, HTML, and image targets maintain separate style approvals.

## Style And Scope

Both content types support `--opacity`, `--angle`, `--mode tile|center`, and `--spacing` (tile spacing). Lower opacity means fainter.

For text, translate natural language adjustments to `--color auto|#RRGGBB`, `--font-size auto|POINTS`, and `--outline auto|on|off`. The automatic color samples each watermark's region: white on dark regions, dark gray on light regions, and a thin opposite-color outline on mixed regions. This improves visibility but cannot guarantee visibility on every photograph; inspect complex backgrounds.

The script embeds a local font with glyph-coverage checks, lays out multiline text without truncating it, and adapts to each page's visible size and rotation. Pass `--font` when a particular typeface is requested or the default lacks glyphs.

For images, accept static PNG, JPEG, WebP, BMP, or TIFF. Preserve original colors, aspect ratio, and transparency, including partially transparent pixels; apply requested opacity on top of existing alpha. Animated/multipage images and SVG are not accepted directly. Ask for a static raster export if needed.

Use `--image-width PERCENT` (1-90; width before rotation as a percentage of each visible page's width), `--margin POINTS`, and `--position center|top-left|top-center|top-right|center-left|center-right|bottom-left|bottom-center|bottom-right`. `--mode center` means a single image at that position; `--mode tile` fills the page and ignores position. Fit oversized/rotated logos inside the margins without cropping. Text-only color, outline, and font arguments are rejected for image input. Image sizing and positioning arguments are rejected for text input.

Logo colors do not automatically adapt to dark backgrounds. Show dark-page previews; use the user's light-color/transparent Logo version or adjust opacity as requested. Do not recolor a brand mark without instruction. Only the watermark image is processed as pixels; original PDF pages remain PDF content.

For PDFs, default scope is every page, with optional 1-based `--pages "1,3-6"` and `--skip-first`. Use one text template or image and style for a batch. Recipient tables, one-to-many personalization, simultaneous text-plus-image jobs, and watermark removal are outside this version.

## Image Behavior

Accept static PNG, JPEG/JPG, WebP, BMP, and TIFF/TIF targets. Reject animated/multipage files and unsupported high-bit-depth modes rather than silently using one frame or reducing depth. Support Chinese/multiline text, adaptive text color, rotation, tiling, and positioned Logos. Text remains centered or tiled; nine-position anchors apply to Logos.

Apply EXIF orientation before placement, keep the displayed pixel dimensions, and preserve transparency outside the watermark. Treat image pixels as 96 DPI for sizing: numeric font sizes and Logo margins are points (1 point = 4/3 pixels). Defaults match the other formats. Embedded ICC profiles are converted to sRGB; malformed/unsupported profiles fail rather than silently mislabeling colors. Untagged images use their decoded RGB values.

Always write a lossless `NAME_watermarked.png` copy, including for JPEG inputs. Do not claim the original format, EXIF/GPS metadata, DPI metadata, or high bit depth is preserved. Output embeds an sRGB profile but does not copy EXIF/GPS metadata. The watermark is composited into the pixels, so it is no longer a separate editable object; this does not guarantee that editing or AI removal is impossible. PDF page ranges, skip-first, passwords, and signature options are rejected for image targets.

## HTML Behavior

Inject a fixed, pointer-transparent decorative `html::before` overlay with embedded PNG artwork; no extra watermark JavaScript or external image dependency is added. Avoid inserting body children or a trailing generated box, which can change structural selectors or activate a final print page break. Text is rendered with the selected local font. Automatic text color uses a glyph mask and local backdrop inversion in supporting screen browsers; printing and older browsers use dark-gray artwork with a thin light outline. Image logos retain their colors. Support text/image tiling, rotation, opacity, and single-logo positioning. Numeric font sizing is used to build the text artwork; image width tracks the viewport, preserving aspect ratio. PDF image margins in points are converted to CSS pixels.

Add print styles with exact color adjustment so Chromium/Edge printing repeats the fixed overlay on each page, including when background printing is disabled. Other print engines may differ: validate their actual output when requested. A page's transforms, clipping, stacking contexts, top-layer dialogs, or custom print rules can affect the overlay, so inspect complex documents rather than promising universal coverage.

Write a UTF-8 HTML copy under `watermarked/`. Add or adjust a relative `base` so neighboring CSS, images, and scripts continue to resolve from their original location; preserve same-document fragment links when adding that base. Existing local assets should stay in place. The output embeds its watermark but does not bundle a whole website. Keep original scripts and links; do not add anti-debugging, deletion recovery, selection restrictions, or claims of unremovability.

Skip HTML with a meta Content-Security-Policy instead of weakening its security policy. PDF page ranges, skip-first, passwords, and signature options are rejected for HTML. HTML page contents are not converted into screenshots or a PDF as the final output; preview PDFs are only for print verification.

## Output And Exceptions

Outputs go beside each source under `watermarked/`, named `NAME_watermarked.pdf`, `NAME_watermarked.html`, `NAME_watermarked.htm`, or `NAME_watermarked.png` for image targets. Existing files are never overwritten; a numeric suffix is added on collision. Folder discovery excludes `watermarked` directories, including preview files, and does not follow directory symlinks.

Encrypted PDFs are skipped until a password is supplied; output encryption is retained. Damaged/repaired PDFs and files with signatures or certification markers are skipped. Only use `--allow-signed` after the user explicitly agrees that the output may invalidate the digital signature. Do not remove signatures or encryption as a workaround. Permission-restricted files require an authorized password with modification permission.

Continue the batch after an individual failure. Read the JSON result and report succeeded, skipped, and failed inputs, with output links and concise reasons. Do not call a batch successful when files failed. A report is emitted to the input's `watermarked/` directory; job manifests and preview images live under its `.previews/` subdirectory.

After applying, render and inspect a representative output when the layout is new or complex, especially Chinese text, rotated/cropped pages, and mixed backgrounds. The script reopens outputs for structural verification but that alone does not replace visual review.

Styles are stored in `%LOCALAPPDATA%/watermark-gen/style.json` on Windows or `$XDG_CONFIG_HOME/watermark-gen/style.json` (falling back to `~/.config`) elsewhere. HTML uses the `html/style.json` subpath; image targets use `image/style.json`. Previously saved PDF styles in the sibling `pdf-watermark` directory remain readable when no new PDF style exists. `--config-dir` isolates configuration for tests or portable use.
