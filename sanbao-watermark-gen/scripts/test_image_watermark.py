"""Image input integration checks using isolated documents and style approval."""

import argparse
import io
import json
from pathlib import Path
import subprocess
import shutil
import struct
import sys
import tempfile
import unittest
import zlib

from PIL import Image, ImageChops, ImageCms, ImageDraw

import watermark as wm
from image_watermark import render


SCRIPT = Path(__file__).with_name("watermark.py")
TEXT = "\u5185\u90e8\u8d44\u6599\n{filename}"
ARTIFACTS = None


class ImageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="watermark-image-test-")
        self.root = Path(self.temp.name)
        self.config = self.root / "config"
        self.source = self.root / "photo.png"
        Image.new("RGB", (800, 600), "black").save(self.source)

    def tearDown(self):
        self.temp.cleanup()

    def cli(self, command, *arguments, code=0):
        result = subprocess.run(
            [sys.executable, str(SCRIPT), command, *map(str, arguments),
             "--config-dir", str(self.config)],
            capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        return json.loads(result.stdout or result.stderr)

    def approve(self, preview, code=0):
        return self.cli("apply", "--job", preview["job"], "--confirm-preview", code=code)

    def test_text_gate_black_background_collision_and_original(self):
        original = wm.digest(self.source)
        self.cli("apply", self.source, "--text", TEXT, code=2)
        preview = self.cli("preview", self.source, "--text", TEXT)
        self.assertTrue(all(p["fill"] == [1, 1, 1]
                            for p in preview["previews"][0]["placements"]))
        self.cli("apply", "--job", preview["job"], code=2)
        result = self.approve(preview)
        target = Path(result["files"][0]["output"])
        with Image.open(target) as image:
            self.assertEqual(image.size, (800, 600))
            self.assertGreater(image.convert("L").getextrema()[1], 20)
            self.assertIn("icc_profile", image.info)
        if ARTIFACTS:
            shutil.copy2(target, ARTIFACTS / "black-text-watermarked.png")
        self.assertEqual(wm.digest(self.source), original)
        self.assertTrue((self.config / "image/style.json").exists())
        self.assertFalse((self.config / "style.json").exists())
        later = self.cli("apply", self.source, "--text", "NEW")
        self.assertTrue(later["files"][0]["output"].endswith("_watermarked_2.png"))
        self.cli("apply", self.source, "--text", "NEW", "--opacity", "0.5", code=2)

    def test_logo_alpha_position_and_untouched_pixels(self):
        Image.new("RGBA", (800, 600), (10, 20, 30, 128)).save(self.source)
        logo = self.root / "logo.png"
        Image.new("RGBA", (100, 50), (240, 30, 40, 128)).save(logo)
        preview = self.cli("preview", self.source, "--image", logo, "--opacity", "0.5",
                           "--image-width", "25", "--position", "bottom-right", "--margin", "15")
        self.assertEqual(preview["previews"][0]["placements"][0]["rect"],
                         [580.0, 480.0, 780.0, 580.0])
        result = self.approve(preview)
        with Image.open(result["files"][0]["output"]) as actual:
            expected = Image.new("RGBA", (1, 1), (10, 20, 30, 128))
            expected.alpha_composite(Image.new("RGBA", (1, 1), (240, 30, 40, 64)))
            self.assertEqual(actual.getpixel((650, 520)), expected.getpixel((0, 0)))
            self.assertEqual(actual.getpixel((0, 0)), (10, 20, 30, 128))
            self.assertEqual(actual.getpixel((790, 590)), (10, 20, 30, 128))
        if ARTIFACTS:
            shutil.copy2(result["files"][0]["output"], ARTIFACTS / "transparent-logo-watermarked.png")

    def test_text_on_transparent_input_preserves_outside_pixels(self):
        Image.new("RGBA", (801, 603), (20, 40, 60, 0)).save(self.source)
        style = wm.validate_style({**wm.DEFAULTS, "mode": "center"})
        content, _ = render(self.source, "\u5185\u90e8", wm.select_font(style), style, None)
        with Image.open(io.BytesIO(content)) as image:
            self.assertEqual(image.size, (801, 603))
            self.assertEqual(image.getpixel((0, 0)), (20, 40, 60, 0))
            self.assertGreater(image.getchannel("A").getextrema()[1], 0)
            self.assertLess(image.getchannel("A").getextrema()[1], 100)

    def test_exif_orientation_color_profile_and_lossless_output(self):
        source = self.root / "oriented.jpg"
        image = Image.new("RGB", (80, 40), (230, 30, 40))
        ImageDraw.Draw(image).rectangle((40, 0, 79, 39), fill=(30, 50, 230))
        exif = Image.Exif()
        exif[274] = 6
        profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
        image.save(source, exif=exif, icc_profile=profile, quality=95)
        preview = self.cli("preview", source, "--text", "X")
        result = self.approve(preview)
        self.assertTrue(result["files"][0]["output"].endswith(".png"))
        with Image.open(result["files"][0]["output"]) as output:
            self.assertEqual(output.size, (40, 80))
            self.assertEqual(output.format, "PNG")
            self.assertGreater(output.getpixel((0, 0))[0], 200)
            self.assertGreater(output.getpixel((0, 79))[2], 200)
            self.assertNotIn(274, output.getexif())

    def test_batch_formats_filter_logo_exclusion_and_failed_inputs(self):
        for extension in ("jpg", "webp", "bmp", "tiff"):
            Image.new("RGB", (100, 90), "white").save(self.root / f"sample.{extension}")
        (self.root / "broken.png").write_bytes(b"broken")
        (self.root / "page.html").write_text("<p>HTML</p>", encoding="utf-8")
        nested = self.root / "nested"
        nested.mkdir()
        Image.new("RGB", (100, 90), "black").save(nested / "nested.PNG")
        logo = self.root / "logo.png"
        Image.new("RGBA", (20, 10), (255, 0, 0, 255)).save(logo)
        self.cli("preview", self.root, "--image", logo, code=2)
        preview = self.cli("preview", self.root, "--format", "image", "--image", logo,
                           "--recursive", "--mode", "tile", "--angle", "37", "--margin", "2")
        self.assertEqual(len(preview["files"]), 7)
        self.assertFalse(any(Path(e["source"]) == logo for e in preview["files"]))
        self.assertGreater(len(preview["previews"][0]["placements"]), 1)
        result = self.approve(preview, code=2)
        self.assertEqual(result["counts"], {"succeeded": 6, "failed": 1, "skipped": 0})
        later = self.cli("preview", self.root, "--format", "image", "--image", logo,
                         "--recursive", "--margin", "2")
        self.assertEqual(len(later["files"]), 7)

    def test_source_and_logo_changes_and_pdf_flags(self):
        preview = self.cli("preview", self.source, "--text", "LOCAL")
        Image.new("RGB", (800, 600), "white").save(self.source)
        result = self.approve(preview, code=2)
        self.assertEqual(result["counts"]["skipped"], 1)
        self.assertFalse((self.config / "image/style.json").exists())
        for option in ("--skip-first", "--allow-signed"):
            self.cli("preview", self.source, "--text", "LOCAL", option, code=2)
        self.cli("preview", self.source, "--text", "LOCAL", "--pages", "1", code=2)
        logo = self.root / "logo.png"
        Image.new("RGB", (100, 50), "red").save(logo)
        preview = self.cli("preview", self.source, "--image", logo)
        Image.new("RGB", (100, 50), "blue").save(logo)
        self.cli("apply", "--job", preview["job"], "--confirm-preview", code=2)

    def test_animated_high_depth_and_invalid_profile_rejected(self):
        animated = self.root / "animated.webp"
        Image.new("RGB", (40, 40), "red").save(
            animated, save_all=True, append_images=[Image.new("RGB", (40, 40), "blue")])
        result = self.cli("preview", animated, "--text", "X", code=2)
        self.assertIn("Animated", result["files"][0]["reason"])
        deep = self.root / "depth.tiff"
        Image.new("I;16", (40, 40)).save(deep)
        result = self.cli("preview", deep, "--text", "X", code=2)
        self.assertIn("depth", result["files"][0]["reason"])
        # Pillow decodes true-color 16-bit PNG as RGB; guard before that conversion.
        def chunk(kind, data):
            return (struct.pack(">I", len(data)) + kind + data
                    + struct.pack(">I", zlib.crc32(kind + data)))
        rgb16 = self.root / "rgb16.png"
        rgb16.write_bytes(
            b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", 40, 40, 16, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress((b"\x00" + b"\xff\xff" * 40 * 3) * 40))
            + chunk(b"IEND", b""))
        result = self.cli("preview", rgb16, "--text", "X", code=2)
        self.assertIn("16-bit", result["files"][0]["reason"])
        Image.new("RGB", (40, 40)).save(self.source, icc_profile=b"invalid profile")
        result = self.cli("preview", self.source, "--text", "X", code=2)
        self.assertEqual(result["files"][0]["status"], "failed")

    def test_mixed_background_uses_outline(self):
        image = Image.new("RGB", (800, 600), "white")
        draw = ImageDraw.Draw(image)
        for y in range(0, 600, 20):
            for x in range(0, 800, 20):
                if (x // 20 + y // 20) % 2:
                    draw.rectangle((x, y, x + 19, y + 19), fill="black")
        image.save(self.source)
        preview = self.cli("preview", self.source, "--text", TEXT)
        self.assertTrue(any(item["outline"] for item in preview["previews"][0]["placements"]))
        result = self.approve(preview)
        with Image.open(result["files"][0]["output"]) as output:
            self.assertIsNotNone(ImageChops.difference(image, output.convert("RGB")).getbbox())
        if ARTIFACTS:
            shutil.copy2(result["files"][0]["output"], ARTIFACTS / "mixed-text-watermarked.png")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--artifacts", type=Path)
    arguments, remaining = parser.parse_known_args()
    ARTIFACTS = arguments.artifacts.resolve() if arguments.artifacts else None
    if ARTIFACTS:
        ARTIFACTS.mkdir(parents=True, exist_ok=True)
    unittest.main(argv=[__file__, *remaining])
