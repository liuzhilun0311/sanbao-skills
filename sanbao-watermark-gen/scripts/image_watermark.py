"""Composite watermarks onto static raster inputs; publish lossless PNG copies."""

from __future__ import annotations

import io
from types import SimpleNamespace

from PIL import Image, ImageCms, ImageOps
import pymupdf as pdf

import watermark as wm


POINTS_PER_PIXEL = 0.75


def load_source(source):
    with Image.open(source) as original:
        if original.format not in ("PNG", "JPEG", "WEBP", "BMP", "TIFF"):
            raise ValueError("Use a static PNG, JPEG, WebP, BMP, or TIFF input image.")
        if getattr(original, "n_frames", 1) != 1:
            raise ValueError("Animated/multipage input images are not supported.")
        if original.mode not in ("1", "L", "LA", "P", "RGB", "RGBA", "CMYK"):
            raise ValueError("Unsupported image depth/mode; export an 8-bit RGB/RGBA image.")
        if original.format == "PNG" and any("16" in str(tile[3]) for tile in original.tile):
            raise ValueError("Unsupported 16-bit PNG; export an 8-bit RGB/RGBA image.")
        if original.format == "TIFF" and max(original.tag_v2.get(258, (8,))) > 8:
            raise ValueError("Unsupported TIFF depth; export an 8-bit RGB/RGBA image.")
        image = ImageOps.exif_transpose(original)
        profile = original.info.get("icc_profile")
        if profile:
            alpha = image.convert("RGBA").getchannel("A")
            profile_source = image if image.mode in ("RGB", "CMYK", "L") else image.convert("RGB")
            # Convert the pixels, rather than attach a CMYK profile to RGB output.
            image = ImageCms.profileToProfile(
                profile_source, ImageCms.ImageCmsProfile(io.BytesIO(profile)),
                ImageCms.createProfile("sRGB"), outputMode="RGB",
            ).convert("RGBA")
            image.putalpha(alpha)
        else:
            image = image.convert("RGBA")
        image.load()
        return image


def page_for(image):
    return SimpleNamespace(rect=pdf.Rect(
        0, 0, image.width * POINTS_PER_PIXEL, image.height * POINTS_PER_PIXEL))


def inspect_source(source, text, font, style, logo):
    image = load_source(source)
    page = page_for(image)
    if logo:
        wm.image_layout(page, logo, style)
    else:
        wm.check_glyphs(font, text)
        wm.text_layout(page, font, text, style)
    return {"width": image.width, "height": image.height}


def render(source, text, font, style, logo):
    image = load_source(source)
    bounds = page_for(image).rect
    if logo:
        overlay = Image.open(io.BytesIO(logo["stream"])).convert("RGBA")
        boxes = wm.image_layout(page_for(image), logo, style)
        for box in boxes:
            x0, y0, x1, y1 = [round(value / POINTS_PER_PIXEL) for value in box]
            stamp = overlay.resize((max(1, x1 - x0), max(1, y1 - y0)),
                                   Image.Resampling.LANCZOS)
            image.alpha_composite(stamp, (x0, y0))
        details = {"kind": "image", "placements": [
            {"rect": [round(value / POINTS_PER_PIXEL, 2) for value in box]} for box in boxes]}
    else:
        # Sample the source over white, but rasterize only the new glyph layer.
        # Original image pixels and alpha outside that layer stay untouched.
        sample = Image.new("RGBA", image.size, "white")
        sample.alpha_composite(image)
        sample = sample.convert("L")
        sample.thumbnail((720, 720), Image.Resampling.LANCZOS)
        buffer = io.BytesIO()
        sample.save(buffer, format="PNG")
        snapshot = pdf.Pixmap(buffer.getvalue())
        with pdf.open() as document:
            page = document.new_page(width=bounds.width, height=bounds.height)
            details = wm.watermark_page(page, text, font, style, snapshot=snapshot)
            pixmap = page.get_pixmap(
                matrix=pdf.Matrix(1 / POINTS_PER_PIXEL, 1 / POINTS_PER_PIXEL), alpha=True)
            layer = Image.open(io.BytesIO(pixmap.tobytes("png"))).convert("RGBA")
            if layer.size != image.size:
                layer = layer.resize(image.size, Image.Resampling.LANCZOS)
            image = Image.alpha_composite(image, layer)
    details.update(width=image.width, height=image.height)
    if image.getchannel("A").getextrema() == (255, 255):
        image = image.convert("RGB")
    buffer = io.BytesIO()
    profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    image.save(buffer, format="PNG", icc_profile=profile)
    data = buffer.getvalue()
    with Image.open(io.BytesIO(data)) as check:
        check.load()
        if check.size != image.size or check.format != "PNG":
            raise ValueError("Output image verification failed.")
    return data, details
