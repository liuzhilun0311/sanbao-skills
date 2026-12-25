"""Optional text watermarks; Pillow is imported only when watermarking is enabled."""

import math
import os
from pathlib import Path

from PIL import Image, ImageColor, ImageDraw, ImageFont


POSITIONS = ("bottom-right", "diagonal", "tile")
DEFAULT_OPACITY = {
    "bottom-right": 0.35,
    "diagonal": 0.15, "tile": 0.12,
}


def find_font(explicit, text):
    if explicit:
        path = Path(explicit).expanduser()
        if not path.is_file():
            raise ValueError(f"Watermark font does not exist: {path}")
        candidates = [str(path)]
    else:
        windows_fonts = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
        candidates = [
            str(windows_fonts / "msyh.ttc"),
            str(windows_fonts / "simhei.ttf"),
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
            "/System/Library/Fonts/PingFang.ttc",
        ]
        if all(ord(character) < 256 for character in text):
            candidates.append("DejaVuSans.ttf")
    for candidate in candidates:
        try:
            ImageFont.truetype(candidate, 12)
            return candidate
        except OSError:
            continue
    raise ValueError(
        "No suitable watermark font found. Use --watermark-font with a font "
        "supporting the watermark text."
    )


class TextWatermark:
    def __init__(
        self, text, position="tile", opacity=None, color="#666666",
        font=None, font_size=None, angle=30,
    ):
        if not text or not text.strip():
            raise ValueError("Watermark text cannot be empty.")
        if position not in POSITIONS:
            raise ValueError(f"Unknown watermark position: {position}")
        opacity = DEFAULT_OPACITY[position] if opacity is None else opacity
        if not math.isfinite(opacity) or not 0 < opacity <= 1:
            raise ValueError("Watermark opacity must be greater than 0 and at most 1.")
        if not math.isfinite(angle) or not -90 <= angle <= 90:
            raise ValueError("Watermark angle must be between -90 and 90 degrees.")
        if font_size is not None and font_size < 1:
            raise ValueError("Watermark font size must be a positive integer.")
        self.text = text.strip()
        self.position = position
        self.opacity = opacity
        self.color = ImageColor.getrgb(color)
        if len(self.color) != 3:
            raise ValueError("Use an RGB watermark color, e.g. #666666.")
        self.font = find_font(font, text)
        self.font_size = font_size
        self.angle = angle

    def stamp(self, short_side, max_width, max_height):
        ratio = 0.065 if self.position == "diagonal" else 0.028
        size = self.font_size or max(10, round(short_side * ratio))
        probe = ImageDraw.Draw(Image.new("L", (1, 1)))
        while True:
            font = ImageFont.truetype(self.font, size)
            spacing = max(1, size // 4)
            bounds = probe.multiline_textbbox(
                (0, 0), self.text, font=font, spacing=spacing, align="center",
            )
            width = max(1, math.ceil(bounds[2] - bounds[0]))
            height = max(1, math.ceil(bounds[3] - bounds[1]))
            padding = max(1, size // 8)
            stamp = Image.new("RGBA", (width + padding * 2, height + padding * 2))
            ImageDraw.Draw(stamp).multiline_text(
                (padding - bounds[0], padding - bounds[1]), self.text, font=font,
                fill=(*self.color, round(255 * self.opacity)),
                spacing=spacing, align="center",
            )
            if self.position in ("diagonal", "tile"):
                stamp = stamp.rotate(
                    self.angle, resample=Image.Resampling.BICUBIC, expand=True,
                )
            factor = min(max_width / stamp.width, max_height / stamp.height)
            if factor >= 1:
                return stamp
            if size <= 4:
                raise ValueError("Watermark text is too long for this page; shorten it.")
            size = max(4, min(size - 1, int(size * factor)))

    def render(self, source):
        base = source.convert("RGB")
        width, height = base.size
        short_side = min(width, height)
        margin = max(3, round(short_side * 0.025))
        max_width = max(1, width - margin * 2)
        max_height = max(1, height - margin * 2)
        if self.position == "tile":
            max_width = max(1, width * 0.40)
            max_height = max(1, height * 0.24)
        stamp = self.stamp(short_side, max_width, max_height)
        if self.position == "tile":
            x = (width - stamp.width) // 2
            for row in range(3):
                y = round(height * (row + 0.5) / 3 - stamp.height / 2)
                base.paste(stamp, (x, y), stamp)
            return base
        y = height - margin - stamp.height
        if self.position == "bottom-right":
            x = width - margin - stamp.width
        else:
            x = (width - stamp.width) // 2
        if self.position == "diagonal":
            y = (height - stamp.height) // 2
        base.paste(stamp, (x, y), stamp)
        return base

    def apply(self, path):
        with Image.open(path) as source:
            result = self.render(source)
            dpi = source.info.get("dpi")
        options = {"dpi": dpi} if dpi else {}
        if Path(path).suffix.lower() in (".jpg", ".jpeg"):
            options.update(quality=92, subsampling=0)
        result.save(path, **options)
        result.close()
