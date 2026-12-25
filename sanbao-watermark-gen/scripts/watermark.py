"""Local PDF, HTML and image watermarks with preview-gated style approval."""

from __future__ import annotations

import argparse
import getpass
import hashlib
import io
import json
import math
import os
from pathlib import Path
import re
import shutil
import statistics
import sys
import tempfile
from datetime import date, datetime
from uuid import uuid4

try:
    import pymupdf as pdf
except ImportError:
    raise SystemExit("Missing dependency: install PyMuPDF in this Python environment.")


DEFAULTS = {
    "color": "auto", "opacity": 0.22, "angle": 45.0, "mode": "tile",
    "font_size": "auto", "spacing": 1.0, "outline": "auto", "font": None,
    "kind": "text", "image_sha256": None, "image_width": 22.0,
    "position": "center", "margin": 24.0,
}
STYLE_KEYS = frozenset(DEFAULTS)
LEGACY_STYLE_KEYS = STYLE_KEYS - {
    "kind", "image_sha256", "image_width", "position", "margin",
}
STYLE_ARGUMENTS = STYLE_KEYS - {"kind", "image_sha256"}
POSITIONS = (
    "top-left", "top-center", "top-right", "center-left", "center",
    "center-right", "bottom-left", "bottom-center", "bottom-right",
)
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}


def input_format(path):
    suffix = path.suffix.lower()
    return "pdf" if suffix == ".pdf" else "html" if suffix in (".html", ".htm") else "image"


class SkipFile(Exception):
    pass


def dump_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)


def digest(path):
    result = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(block)
    return result.hexdigest()


def config_dir(value=None):
    if value:
        return Path(value).expanduser().resolve()
    base = os.getenv("LOCALAPPDATA") if os.name == "nt" else os.getenv("XDG_CONFIG_HOME")
    return (Path(base) if base else Path.home() / ".config") / "watermark-gen"


def read_config(directory):
    target = directory / "style.json"
    if not target.exists() and directory.name == "watermark-gen":
        legacy = directory.parent / "pdf-watermark" / "style.json"
        if legacy.exists():
            target = legacy
    if not target.exists():
        return None
    data = json.loads(target.read_text(encoding="utf-8"))
    if data.get("version") != 1 or data.get("confirmed") is not True:
        raise ValueError(f"Unrecognized style configuration: {target}")
    return validate_style(data["style"])


def save_config(directory, style):
    directory.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(dir=directory, suffix=".tmp")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump({"version": 1, "confirmed": True, "style": style},
                      stream, ensure_ascii=False, indent=2)
        os.replace(name, directory / "style.json")
    finally:
        Path(name).unlink(missing_ok=True)


def validate_style(style):
    if set(style) == LEGACY_STYLE_KEYS:
        style = {**DEFAULTS, **style}
    if set(style) != STYLE_KEYS:
        raise ValueError("Style has missing or unknown fields.")
    result = dict(style)
    for key in ("opacity", "angle", "spacing", "image_width", "margin"):
        result[key] = float(result[key])
        if not math.isfinite(result[key]):
            raise ValueError(f"{key} must be finite.")
    if not 0 < result["opacity"] <= 1:
        raise ValueError("Opacity must be greater than 0 and at most 1.")
    if not 0.25 <= result["spacing"] <= 5:
        raise ValueError("Spacing must be between 0.25 and 5.")
    if result["kind"] not in ("text", "image"):
        raise ValueError("Watermark kind must be text or image.")
    if not 1 <= result["image_width"] <= 90:
        raise ValueError("Image width must be between 1 and 90 percent of page width.")
    if result["margin"] < 0:
        raise ValueError("Margin must be nonnegative.")
    if result["position"] not in POSITIONS:
        raise ValueError("Unrecognized image position.")
    if result["image_sha256"] is not None and not re.fullmatch(
            r"[0-9a-f]{64}", str(result["image_sha256"])):
        raise ValueError("Invalid image fingerprint.")
    if result["kind"] == "text" and result["image_sha256"] is not None:
        raise ValueError("Text styles cannot contain an image fingerprint.")
    result["angle"] %= 360
    if result["mode"] not in ("tile", "center"):
        raise ValueError("Mode must be tile or center.")
    if result["outline"] not in ("auto", "on", "off"):
        raise ValueError("Outline must be auto, on, or off.")
    result["color"] = str(result["color"]).lower()
    if result["color"] != "auto" and not re.fullmatch(r"#[0-9a-f]{6}", result["color"]):
        raise ValueError("Color must be auto or #RRGGBB.")
    if result["font_size"] != "auto":
        result["font_size"] = float(result["font_size"])
        if not math.isfinite(result["font_size"]) or result["font_size"] <= 0:
            raise ValueError("Font size must be auto or a positive number.")
    if result["font"]:
        result["font"] = str(Path(result["font"]).expanduser().resolve())
        if not Path(result["font"]).is_file():
            raise ValueError(f"Font does not exist: {result['font']}")
    return result


def prepare_image(path, style, expected_hash=None):
    try:
        from PIL import Image, ImageOps
    except ImportError:
        raise ValueError("Image watermarks require Pillow in this Python environment.")
    path = Path(path).expanduser().resolve()
    raw = path.read_bytes()
    fingerprint = hashlib.sha256(raw).hexdigest()
    if expected_hash is not None and fingerprint != expected_hash:
        raise ValueError("Logo image changed since preview; create a new preview.")
    with Image.open(io.BytesIO(raw)) as original:
        if original.format not in ("PNG", "JPEG", "WEBP", "BMP", "TIFF"):
            raise ValueError("Use a static PNG, JPEG, WebP, BMP, or TIFF logo.")
        if getattr(original, "n_frames", 1) != 1:
            raise ValueError("Animated/multipage logo images are not supported.")
        image = ImageOps.exif_transpose(original).convert("RGBA")
    if not image.getchannel("A").getbbox():
        raise ValueError("Logo image is completely transparent.")
    source_width = image.width
    image.putalpha(image.getchannel("A").point(
        [round(value * style["opacity"]) for value in range(256)]))
    if not image.getchannel("A").getbbox():
        raise ValueError("Logo is invisible at this opacity; increase --opacity.")
    image = image.rotate(style["angle"], resample=Image.Resampling.BICUBIC, expand=True)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return {"source": str(path), "sha256": fingerprint, "stream": buffer.getvalue(),
            "width": image.width, "height": image.height, "source_width": source_width}


def image_layout(page, logo, style):
    width, height = page.rect.width, page.rect.height
    margin = style["margin"]
    available_width, available_height = width - 2 * margin, height - 2 * margin
    if min(available_width, available_height) <= 0:
        raise ValueError("Image margin leaves no room on this page.")
    scale = width * style["image_width"] / 100 / logo["source_width"]
    scale = min(scale, available_width / logo["width"], available_height / logo["height"])
    box_width, box_height = logo["width"] * scale, logo["height"] * scale
    if min(box_width, box_height) < 0.5:
        raise ValueError("Logo would be too small to render on this page.")
    if style["mode"] == "tile":
        gap = max(12, width * style["image_width"] / 200) * style["spacing"]
        columns = max(1, int((available_width + gap) / (box_width + gap)))
        rows = max(1, int((available_height + gap) / (box_height + gap)))
        centers = [
            (margin + (column + 0.5) * available_width / columns,
             margin + (row + 0.5) * available_height / rows)
            for row in range(rows) for column in range(columns)
        ]
    else:
        position = style["position"]
        x = margin + box_width / 2 if position.endswith("left") else (
            width - margin - box_width / 2 if position.endswith("right") else width / 2)
        y = margin + box_height / 2 if position.startswith("top") else (
            height - margin - box_height / 2 if position.startswith("bottom") else height / 2)
        centers = [(x, y)]
    return [pdf.Rect(x - box_width / 2, y - box_height / 2,
                     x + box_width / 2, y + box_height / 2) for x, y in centers]


def watermark_image(page, logo, style):
    placements = []
    boxes = image_layout(page, logo, style)
    rotation, derotation = page.rotation, page.derotation_matrix
    # Image insertion uses a different crop transform while page rotation is set.
    page.set_rotation(0)
    try:
        for box in boxes:
            page.insert_image(box * derotation, stream=logo["stream"],
                              rotate=rotation, keep_proportion=True, overlay=True)
            placements.append({"rect": [round(value, 3) for value in box]})
    finally:
        page.set_rotation(rotation)
    return {"kind": "image", "placements": placements}


def select_font(style):
    if style["font"]:
        return pdf.Font(fontfile=style["font"])
    candidates = (
        Path(os.getenv("WINDIR", "C:/Windows")) / "Fonts/simhei.ttf",
        Path(os.getenv("WINDIR", "C:/Windows")) / "Fonts/msyh.ttc",
        Path("/System/Library/Fonts/PingFang.ttc"),
        Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
    )
    for candidate in candidates:
        if candidate.is_file():
            return pdf.Font(fontfile=str(candidate))
    return pdf.Font("cjk")


def discover(source, recursive, document_type="auto"):
    formats = {"pdf": {".pdf"}, "html": {".html", ".htm"}, "image": IMAGE_EXTENSIONS}
    extensions = formats.get(document_type, set().union(*formats.values()))
    if source.is_file():
        if source.suffix.lower() not in extensions:
            raise ValueError("Input extension does not match the requested PDF/HTML/image format.")
        return [source]
    if not source.is_dir():
        raise ValueError(f"Input does not exist: {source}")
    found = []
    for root, directories, names in os.walk(source, followlinks=False):
        directories[:] = sorted(
            name for name in directories
            if name.casefold() != "watermarked" and not (Path(root) / name).is_symlink()
        )
        for name in sorted(names, key=str.casefold):
            path = Path(root) / name
            if path.suffix.lower() in extensions and not path.is_symlink():
                found.append(path.resolve())
        if not recursive:
            break
    return sorted(found, key=lambda path: str(path).casefold())


def select_pages(expression, count, skip_first):
    if expression is None:
        result = set(range(count))
    else:
        result = set()
        for part in expression.split(","):
            match = re.fullmatch(r"\s*(\d+)\s*(?:-\s*(\d+)\s*)?", part)
            if not match:
                raise ValueError("Pages must look like 1,3-6 (1-based, inclusive).")
            start, end = int(match[1]), int(match[2] or match[1])
            if not 1 <= start <= end <= count:
                raise ValueError(f"Page range {part.strip()} is outside 1-{count}.")
            result.update(range(start - 1, end))
    if skip_first:
        result.discard(0)
    if not result:
        raise SkipFile("No pages remain after page selection.")
    return sorted(result)


def has_signatures(document):
    # SigFlags alone is optional; inspect signature dictionaries and certification.
    flags = document.get_sigflags()
    if flags >= 0 and flags & 2:
        return True
    if document.xref_get_key(document.pdf_catalog(), "Perms")[0] != "null":
        return True
    for xref in range(1, document.xref_length()):
        kind = document.xref_get_key(xref, "Type")
        byte_range = document.xref_get_key(xref, "ByteRange")
        if kind == ("name", "/Sig") or byte_range[0] == "array":
            return True
    return False


def open_checked(path, password, allow_signed):
    document = pdf.open(str(path))
    try:
        if not document.is_pdf or document.page_count == 0:
            raise SkipFile("Not a nonempty PDF.")
        authentication = 0
        if document.needs_pass and not password:
            raise SkipFile("Encrypted PDF: provide a password to retry.")
        if password:
            authentication = document.authenticate(password)
            if not authentication:
                raise SkipFile("PDF password was not accepted.")
        if not authentication & 4 and not document.permissions & pdf.PDF_PERM_MODIFY:
            raise SkipFile("Modification permission is restricted; supply an authorized owner password.")
        if document.is_repaired:
            raise SkipFile("Damaged PDF required repair; source was skipped.")
        if has_signatures(document) and not allow_signed:
            raise SkipFile("Signature/certification detected; explicit approval is required.")
        return document
    except Exception:
        document.close()
        raise


def expand_text(template, source, job_date):
    replacements = {
        "{date}": job_date, "{\u65e5\u671f}": job_date,
        "{filename}": source.stem, "{\u6587\u4ef6\u540d}": source.stem,
    }
    # Substitute once so a filename containing a variable is kept literally.
    text = re.sub(r"\{(?:date|filename|\u65e5\u671f|\u6587\u4ef6\u540d)\}",
                  lambda match: replacements[match[0]], template)
    if not text.strip():
        raise ValueError("Watermark text cannot be empty.")
    return text.replace("\r\n", "\n").replace("\r", "\n").expandtabs(4)


def check_glyphs(font, text):
    missing = sorted({character for character in text
                      if not character.isspace() and not font.has_glyph(ord(character))})
    if missing:
        codes = ", ".join(f"U+{ord(character):04X}" for character in missing[:12])
        raise ValueError(f"Font lacks watermark characters ({codes}); provide --font.")


def background(page, longest=720):
    scale = min(1, longest / max(page.rect.width, page.rect.height))
    return page.get_pixmap(matrix=pdf.Matrix(scale, scale),
                           colorspace=pdf.csGRAY, alpha=False)


def region_stats(pixmap, bounds, region):
    x0 = max(0, min(pixmap.width - 1, int(region.x0 / bounds.width * pixmap.width)))
    y0 = max(0, min(pixmap.height - 1, int(region.y0 / bounds.height * pixmap.height)))
    x1 = max(x0 + 1, min(pixmap.width, math.ceil(region.x1 / bounds.width * pixmap.width)))
    y1 = max(y0 + 1, min(pixmap.height, math.ceil(region.y1 / bounds.height * pixmap.height)))
    samples = pixmap.samples
    step = max(1, int(math.sqrt((x1 - x0) * (y1 - y0) / 1600)))
    values = [samples[y * pixmap.stride + x]
              for y in range(y0, y1, step) for x in range(x0, x1, step)]
    dark = sum(value < 100 for value in values) / len(values)
    light = sum(value > 190 for value in values) / len(values)
    return statistics.median(values), dark > 0.18 and light > 0.18


def classify(page):
    median, mixed = region_stats(background(page, 180), page.rect, page.rect)
    return "mixed" if mixed else "dark" if median < 128 else "light"


def text_layout(page, font, text, style):
    lines = text.split("\n")
    width_unit = max(font.text_length(line, fontsize=1) for line in lines)
    height_unit = font.ascender - font.descender + (len(lines) - 1) * 1.3
    angle = math.radians(style["angle"])
    unit_width = abs(math.cos(angle)) * width_unit + abs(math.sin(angle)) * height_unit
    unit_height = abs(math.sin(angle)) * width_unit + abs(math.cos(angle)) * height_unit
    width, height = page.rect.width, page.rect.height
    scale_limit = min(width * 0.88 / max(unit_width, 0.01),
                      height * 0.88 / max(unit_height, 0.01))
    if style["font_size"] == "auto":
        size = min(38, max(14, min(width, height) * 0.047))
        if style["mode"] == "tile":
            scale_limit = min(scale_limit, width * 0.43 / max(unit_width, 0.01),
                              height * 0.30 / max(unit_height, 0.01))
        size = min(size, scale_limit)
    else:
        size = style["font_size"]
        if size > scale_limit:
            raise ValueError("Requested font size clips the page; use auto or a smaller size.")
    if size < 4:
        raise ValueError("Text is too long for this page; split it into more lines.")
    block_width, block_height = unit_width * size, unit_height * size
    gap = size * 2.2 * style["spacing"]
    columns = max(1, int((width - 12 + gap) / (block_width + gap)))
    rows = max(1, int((height - 12 + gap) / (block_height + gap)))
    if style["mode"] == "center":
        columns = rows = 1
    centers = [pdf.Point((column + 0.5) * width / columns, (row + 0.5) * height / rows)
               for row in range(rows) for column in range(columns)]
    return lines, size, block_width, block_height, height_unit * size, centers


def watermark_page(page, text, font, style, snapshot=None):
    check_glyphs(font, text)
    lines, size, block_width, block_height, text_height, centers = text_layout(
        page, font, text, style)
    snapshot = background(page) if snapshot is None else snapshot
    fontname = "watermarkfont"
    page.insert_font(fontname=fontname, fontbuffer=font.buffer)
    angle = style["angle"] + page.rotation
    radians = math.radians(angle)
    cosine, sine = math.cos(radians), math.sin(radians)
    records = []
    for center in centers:
        box = pdf.Rect(center.x - block_width / 2, center.y - block_height / 2,
                       center.x + block_width / 2, center.y + block_height / 2)
        median, mixed = region_stats(snapshot, page.rect, box)
        if style["color"] == "auto":
            fill = (1, 1, 1) if median < 128 else (0.28, 0.28, 0.28)
        else:
            fill = tuple(int(style["color"][offset:offset + 2], 16) / 255
                         for offset in (1, 3, 5))
        outline = style["outline"] == "on" or (style["outline"] == "auto" and mixed)
        stroke = (0, 0, 0) if sum(fill) > 1.5 else (1, 1, 1)
        base_center = center * page.derotation_matrix
        for index, line in enumerate(lines):
            if not line:
                continue
            local_x = -font.text_length(line, fontsize=size) / 2
            local_y = -text_height / 2 + font.ascender * size + index * size * 1.3
            point = base_center + pdf.Point(local_x * cosine + local_y * sine,
                                           -local_x * sine + local_y * cosine)
            inserted = page.insert_text(
                point, line, fontname=fontname, fontsize=size,
                morph=(point, pdf.Matrix(angle)), color=stroke if outline else fill,
                fill=fill, render_mode=2 if outline else 0,
                # PyMuPDF expresses this width as a fraction of the font size.
                border_width=max(0.25 / size, 0.015),
                fill_opacity=style["opacity"], stroke_opacity=style["opacity"],
                overlay=True,
            )
            if not inserted:
                raise ValueError("Watermark text could not be placed on this page.")
        records.append({"center": [round(center.x, 2), round(center.y, 2)],
                        "fill": list(fill), "outline": outline,
                        "background": round(median)})
    return {"font_size": round(size, 3), "placements": records}


def preflight(paths, args, style, password, job_date):
    entries = []
    font = None if args.logo else select_font(style)
    for path in paths:
        entry = {"source": str(path)}
        try:
            before = digest(path)
            if args.document_type == "image":
                from image_watermark import inspect_source
                text = None if args.logo else expand_text(args.template, path, job_date)
                details = inspect_source(path, text, font, style, args.logo)
                if digest(path) != before:
                    raise ValueError("Source changed during inspection; retry.")
                entry.update(status="ready", sha256=before, format="image", **details)
                entries.append(entry)
                continue
            if args.document_type == "html":
                from html_watermark import parse_source, UnsupportedHTML
                try:
                    parse_source(path)
                except UnsupportedHTML as error:
                    raise SkipFile(str(error))
                if not args.logo:
                    check_glyphs(font, expand_text(args.template, path, job_date))
                if digest(path) != before:
                    raise ValueError("Source changed during inspection; retry.")
                entry.update(status="ready", sha256=before, format="html")
                entries.append(entry)
                continue
            with open_checked(path, password, args.allow_signed) as document:
                pages = select_pages(args.pages, document.page_count, args.skip_first)
                text = None if args.logo else expand_text(args.template, path, job_date)
                if not args.logo:
                    check_glyphs(font, text)
                for index in pages:
                    if args.logo:
                        image_layout(document[index], args.logo, style)
                    else:
                        text_layout(document[index], font, text, style)
                entry.update(status="ready", sha256=before, pages=pages,
                             page_count=document.page_count)
            if digest(path) != before:
                raise ValueError("Source changed during inspection; retry.")
        except SkipFile as error:
            entry.update(status="skipped", reason=str(error))
        except Exception as error:
            entry.update(status="failed", reason=f"{type(error).__name__}: {error}")
        entries.append(entry)
    return entries


def preview(args, directory, style, password):
    source = Path(args.input).expanduser().resolve()
    paths = args.paths
    if not paths:
        raise ValueError("No input PDF/HTML/image files found.")
    root = (source if source.is_dir() else source.parent) / "watermarked"
    job_dir = root / ".previews" / (datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid4().hex[:8])
    job_dir.mkdir(parents=True)
    job_date = date.today().isoformat()
    entries = preflight(paths, args, style, password, job_date)
    job = {"version": 1, "source_root": str(source), "date": job_date,
           "template": args.template, "style": style, "entries": entries,
           "allow_signed": args.allow_signed, "previews": [],
           "format": args.document_type}
    if args.logo:
        job["image"] = {key: args.logo[key] for key in ("source", "sha256")}
    first = next((entry for entry in entries if entry["status"] == "ready"), None)
    if first and args.document_type == "image":
        from image_watermark import render
        from PIL import Image
        path = Path(first["source"])
        font = None if args.logo else select_font(style)
        text = None if args.logo else expand_text(args.template, path, job_date)
        content, details = render(path, text, font, style, args.logo)
        with Image.open(io.BytesIO(content)) as image:
            image.thumbnail((1400, 1400), Image.Resampling.LANCZOS)
            name = job_dir / "image-preview.png"
            image.save(name, format="PNG")
        job["previews"].append({"image": str(name), **details})
    elif first and args.document_type == "html":
        from html_watermark import build, render_preview
        path = Path(first["source"])
        output = job_dir / "preview.html"
        font = None if args.logo else select_font(style)
        text = None if args.logo else expand_text(args.template, path, job_date)
        output.write_bytes(build(path, output, text, font, style, args.logo))
        job["previews"], job["print_pdf"] = render_preview(output, job_dir)
        job["preview_html"] = str(output)
        job["preview_network"] = "offline"
    elif first:
        path = Path(first["source"])
        with open_checked(path, password, args.allow_signed) as document:
            selected, seen = [first["pages"][0]], set()
            for index in first["pages"]:
                category = classify(document[index])
                if category not in seen:
                    if index not in selected:
                        selected.append(index)
                    seen.add(category)
                if len(seen) == 3:
                    break
            font = None if args.logo else select_font(style)
            text = None if args.logo else expand_text(args.template, path, job_date)
            for index in selected:
                page = document[index]
                category = classify(page)
                details = (watermark_image(page, args.logo, style) if args.logo
                           else watermark_page(page, text, font, style))
                name = job_dir / f"page-{index + 1}-{category}.png"
                scale = min(1.5, 1400 / max(page.rect.width, page.rect.height))
                page.get_pixmap(matrix=pdf.Matrix(scale, scale), alpha=False).save(str(name))
                job["previews"].append({"image": str(name), "page": index + 1,
                                        "background": category, **details})
    manifest = job_dir / "job.json"
    dump_json(manifest, job)
    result = {"job": str(manifest), "previews": job["previews"],
              "files": entries, "requires_confirmation": bool(first)}
    for key in ("print_pdf", "preview_html", "preview_network"):
        if key in job:
            result[key] = job[key]
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if first else 2


def publish(document, source, password, expected_count):
    directory = source.parent / "watermarked"
    directory.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=".watermark-", suffix=".pdf", dir=directory)
    os.close(descriptor)
    temporary = Path(temporary)
    try:
        document.save(str(temporary), garbage=3, deflate=True,
                      encryption=pdf.PDF_ENCRYPT_KEEP)
        with pdf.open(str(temporary)) as check:
            if check.needs_pass and not check.authenticate(password):
                raise ValueError("Output encryption verification failed.")
            if check.page_count != expected_count:
                raise ValueError("Output page count verification failed.")
        number = 1
        while True:
            suffix = "" if number == 1 else f"_{number}"
            output = directory / f"{source.stem}_watermarked{suffix}.pdf"
            try:
                target = output.open("xb")
            except FileExistsError:
                number += 1
                continue
            try:
                with target, temporary.open("rb") as stream:
                    shutil.copyfileobj(stream, target)
            except BaseException:
                output.unlink(missing_ok=True)
                raise
            return output
    finally:
        temporary.unlink(missing_ok=True)


def publish_html(source, entry, text, font, style, logo):
    from html_watermark import build
    directory = source.parent / "watermarked"
    directory.mkdir(parents=True, exist_ok=True)
    number = 1
    while True:
        suffix = "" if number == 1 else f"_{number}"
        output = directory / f"{source.stem}_watermarked{suffix}{source.suffix.lower()}"
        try:
            target = output.open("xb")
        except FileExistsError:
            number += 1
            continue
        try:
            with target:
                content = build(source, output, text, font, style, logo)
                if digest(source) != entry["sha256"]:
                    raise SkipFile("HTML source changed during processing; create a new preview.")
                target.write(content)
            return output
        except BaseException:
            output.unlink(missing_ok=True)
            raise


def publish_image(source, entry, text, font, style, logo):
    from image_watermark import render
    content, details = render(source, text, font, style, logo)
    if digest(source) != entry["sha256"]:
        raise SkipFile("Image source changed during processing; create a new preview.")
    directory = source.parent / "watermarked"
    directory.mkdir(parents=True, exist_ok=True)
    number = 1
    while True:
        suffix = "" if number == 1 else f"_{number}"
        output = directory / f"{source.stem}_watermarked{suffix}.png"
        try:
            target = output.open("xb")
        except FileExistsError:
            number += 1
            continue
        try:
            with target:
                target.write(content)
            return output, details
        except BaseException:
            output.unlink(missing_ok=True)
            raise


def apply(args, directory, style, saved, password):
    if args.job:
        if args.input or args.template is not None or args.image:
            raise ValueError("--job cannot be combined with input, text, or image.")
        if any(getattr(args, key) is not None for key in STYLE_ARGUMENTS):
            raise ValueError("Do not override a previewed style; generate another preview.")
        if args.pages or args.skip_first or args.recursive or args.allow_signed or args.format != "auto":
            raise ValueError("Do not override a previewed scope; generate another preview.")
        if not args.confirm_preview:
            raise ValueError("Preview approval required: use --confirm-preview after user approval.")
        job = args.job_data
        if job.get("version") != 1 or not job.get("previews"):
            raise ValueError("No valid preview in this job.")
        style = validate_style(job["style"])
        entries, template, job_date = job["entries"], job["template"], job["date"]
        source_root = Path(job["source_root"])
        allow_signed = job["allow_signed"]
        logo = None
        if style["kind"] == "image":
            asset = job["image"]
            if asset["sha256"] != style["image_sha256"]:
                raise ValueError("Logo fingerprint does not match the previewed style.")
            logo = prepare_image(asset["source"], style, asset["sha256"])
    else:
        if args.confirm_preview:
            raise ValueError("--confirm-preview requires --job.")
        if not args.input or (args.template is None and not args.image):
            raise ValueError("Direct apply requires input and --text, --text-file, or --image.")
        if saved != style:
            raise ValueError("Style is new or changed. Run preview and approve its images first.")
        source_root = Path(args.input).expanduser().resolve()
        paths = args.paths
        if not paths:
            raise ValueError("No input PDF/HTML/image files found.")
        template, job_date = args.template, date.today().isoformat()
        entries = preflight(paths, args, style, password, job_date)
        allow_signed = args.allow_signed
        logo = args.logo
    font = None if logo else select_font(style)
    results = []
    for entry in entries:
        if entry["status"] != "ready":
            results.append(dict(entry))
            continue
        source = Path(entry["source"])
        result = {"source": str(source)}
        try:
            if digest(source) != entry["sha256"]:
                raise SkipFile("Source changed since inspection/preview; create a new preview.")
            if args.document_type == "image":
                text = None if logo else expand_text(template, source, job_date)
                output, details = publish_image(source, entry, text, font, style, logo)
                result.update(status="succeeded", output=str(output), format="image", **details)
                results.append(result)
                continue
            if args.document_type == "html":
                text = None if logo else expand_text(template, source, job_date)
                if not logo:
                    check_glyphs(font, text)
                output = publish_html(source, entry, text, font, style, logo)
                result.update(status="succeeded", output=str(output), format="html")
                results.append(result)
                continue
            with open_checked(source, password, allow_signed) as document:
                if document.page_count != entry["page_count"]:
                    raise SkipFile("Source page count changed; create a new preview.")
                text = None if logo else expand_text(template, source, job_date)
                for index in entry["pages"]:
                    if logo:
                        watermark_image(document[index], logo, style)
                    else:
                        watermark_page(document[index], text, font, style)
                if digest(source) != entry["sha256"]:
                    raise SkipFile("Source changed during processing; retry with a new preview.")
                output = publish(document, source, password, entry["page_count"])
                result.update(status="succeeded", output=str(output),
                              pages=[index + 1 for index in entry["pages"]])
        except SkipFile as error:
            result.update(status="skipped", reason=str(error))
        except Exception as error:
            result.update(status="failed", reason=f"{type(error).__name__}: {error}")
        results.append(result)
    counts = {status: sum(item["status"] == status for item in results)
              for status in ("succeeded", "skipped", "failed")}
    if args.job and counts["succeeded"]:
        save_config(directory, style)
    report_dir = (source_root if source_root.is_dir() else source_root.parent) / "watermarked"
    report = report_dir / f"report-{datetime.now():%Y%m%d-%H%M%S}-{uuid4().hex[:8]}.json"
    response = {"counts": counts, "files": results, "report": str(report)}
    dump_json(report, response)
    print(json.dumps(response, ensure_ascii=False, indent=2))
    return 0 if counts["succeeded"] and not counts["failed"] else 2


def parser():
    root = argparse.ArgumentParser(description=__doc__)
    commands = root.add_subparsers(dest="command", required=True)
    for name in ("preview", "apply"):
        command = commands.add_parser(name)
        command.add_argument("input", nargs="?" if name == "apply" else None)
        text = command.add_mutually_exclusive_group()
        text.add_argument("--text")
        text.add_argument("--text-file")
        text.add_argument("--image", help="Static PNG, JPEG, WebP, BMP, or TIFF logo.")
        command.add_argument("--config-dir")
        command.add_argument("--pages")
        command.add_argument("--skip-first", action="store_true")
        command.add_argument("--recursive", action="store_true")
        command.add_argument("--format", choices=("auto", "pdf", "html", "image"), default="auto",
                             help="Filter folder inputs; required for mixed document formats.")
        command.add_argument("--allow-signed", action="store_true",
                             help="Only after explicit user approval of signature invalidation.")
        password = command.add_mutually_exclusive_group()
        password.add_argument("--password-env")
        password.add_argument("--ask-password", action="store_true")
        command.add_argument("--color")
        command.add_argument("--opacity", type=float)
        command.add_argument("--angle", type=float)
        command.add_argument("--mode", choices=("tile", "center"))
        command.add_argument("--font-size")
        command.add_argument("--spacing", type=float)
        command.add_argument("--outline", choices=("auto", "on", "off"))
        command.add_argument("--font")
        command.add_argument("--image-width", type=float,
                             help="Unrotated logo width as percent of page width (1-90).")
        command.add_argument("--position", choices=POSITIONS)
        command.add_argument("--margin", type=float, help="Image edge margin in PDF points.")
        if name == "apply":
            command.add_argument("--job")
            command.add_argument("--confirm-preview", action="store_true")
    return root


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = parser().parse_args(argv)
    try:
        args.template = args.text
        if args.text_file:
            args.template = Path(args.text_file).read_text(encoding="utf-8-sig")
        if args.template is not None and not args.template.strip():
            raise ValueError("Watermark text cannot be empty.")
        if args.command == "preview" and args.template is None and not args.image:
            raise ValueError("Supply --text, --text-file, or --image.")
        if args.image and any(getattr(args, key) is not None
                              for key in ("font", "font_size", "color", "outline")):
            raise ValueError("Font, font-size, color, and outline apply only to text watermarks.")
        if args.template is not None and any(getattr(args, key) is not None
                                             for key in ("image_width", "position", "margin")):
            raise ValueError("Image-width, position, and margin apply only to image watermarks.")
        if args.command == "apply" and args.job:
            args.job_data = json.loads(Path(args.job).read_text(encoding="utf-8"))
            args.document_type = args.job_data.get("format", "pdf")
            args.paths = []
        else:
            if not args.input:
                raise ValueError("Input file or folder is required.")
            args.paths = discover(Path(args.input).expanduser().resolve(), args.recursive, args.format)
            if args.image:
                asset_path = Path(args.image).expanduser().resolve()
                args.paths = [path for path in args.paths if path != asset_path]
            types = {input_format(path) for path in args.paths}
            if len(types) > 1:
                raise ValueError("Mixed PDF/HTML/image folder: choose --format pdf, html, or image.")
            if not types:
                raise ValueError("No input PDF/HTML/image files found.")
            args.document_type = next(iter(types))
        if args.document_type not in ("pdf", "html", "image"):
            raise ValueError("Unrecognized job format.")
        if args.document_type != "pdf" and (
                args.pages or args.skip_first or args.allow_signed or
                args.password_env or args.ask_password):
            raise ValueError("Page ranges, skip-first, signatures, and passwords apply only to PDFs.")
        password = ""
        if args.password_env:
            if args.password_env not in os.environ:
                raise ValueError("The password environment variable is not set.")
            password = os.environ[args.password_env]
        elif args.ask_password:
            password = getpass.getpass("PDF password: ")
        directory = config_dir(args.config_dir)
        if args.document_type != "pdf":
            directory = directory / args.document_type
        saved = read_config(directory)
        kind = "image" if args.image else "text"
        style = dict(saved if saved and saved["kind"] == kind else DEFAULTS)
        if args.image and (not saved or saved["kind"] != "image"):
            style.update(kind="image", mode="center", angle=0.0)
        for key in STYLE_ARGUMENTS:
            if getattr(args, key) is not None:
                style[key] = getattr(args, key)
        style = validate_style(style)
        args.logo = prepare_image(args.image, style) if args.image else None
        if args.logo:
            style["image_sha256"] = args.logo["sha256"]
        if args.command == "preview":
            return preview(args, directory, style, password)
        return apply(args, directory, style, saved, password)
    except Exception as error:
        print(json.dumps({"error": str(error)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
