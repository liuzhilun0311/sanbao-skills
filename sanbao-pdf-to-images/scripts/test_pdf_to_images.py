"""Integration checks with small generated PDFs; requires Pillow for fixtures."""

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from PIL import Image, ImageChops


SCRIPT = Path(__file__).with_name("pdf_to_images.py")


class ExportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="pdf-images-test-")
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def make_pdf(self, path, pages=1):
        path.parent.mkdir(parents=True, exist_ok=True)
        images = [
            Image.new("RGB", (60, 80), (30 + n * 15, 80, 150))
            for n in range(pages)
        ]
        images[0].save(path, format="PDF", save_all=True, append_images=images[1:])
        for image in images:
            image.close()
        return path

    def invoke(self, *args, expected=0):
        result = subprocess.run(
            [sys.executable, str(SCRIPT), *map(str, args)],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
        return result.stdout

    def test_twelve_pages_have_numeric_names_and_correct_content(self):
        pdf = self.make_pdf(self.root / "\u6559\u6750 \u6d4b\u8bd5.pdf", 12)
        original_pdf = pdf.read_bytes()
        output = self.invoke(pdf)
        self.assertIn(pdf.name, output)
        destination = pdf.with_suffix("")
        self.assertEqual(
            {p.name for p in destination.iterdir()},
            {f"{n}.png" for n in range(1, 13)} | {"quality-report.json"},
        )
        for n in range(1, 13):
            with Image.open(destination / f"{n}.png") as image:
                self.assertEqual(image.size, (60, 80))
                pixel = image.convert("RGB").getpixel((40, 40))
                self.assertLessEqual(abs(pixel[0] - (30 + (n - 1) * 15)), 4)
        self.assertEqual(pdf.read_bytes(), original_pdf)

    def test_custom_directory_jpg_and_resolution(self):
        pdf = self.make_pdf(self.root / "book.pdf", 2)
        destination = self.root / "custom" / "images"
        self.invoke(pdf, "--output", destination, "--format", "jpg", "--dpi", "72")
        self.assertEqual(
            {p.name for p in destination.iterdir()},
            {"1.jpg", "2.jpg", "quality-report.json"},
        )
        with Image.open(destination / "2.jpg") as image:
            self.assertEqual(image.size, (60, 80))

    def test_batch_recursion_and_deduplication(self):
        a = self.make_pdf(self.root / "inputs" / "a.PDF", 2)
        self.make_pdf(self.root / "inputs" / "nested" / "b.pdf")
        destination = self.root / "batch"
        output = self.invoke(
            self.root / "inputs", a, "--recursive", "--output", destination,
        )
        self.assertIn("PDFs=2, succeeded=2", output)
        self.assertTrue((destination / "a" / "2.png").is_file())
        self.assertTrue((destination / "b" / "1.png").is_file())

    def test_conflict_skip_and_overwrite_preserve_unrelated_files(self):
        pdf = self.make_pdf(self.root / "book.pdf", 3)
        self.invoke(pdf)
        destination = pdf.with_suffix("")
        first = destination / "1.png"
        original = first.read_bytes()
        first.write_bytes(b"keep existing")
        self.invoke(pdf, expected=1)
        self.assertEqual(first.read_bytes(), b"keep existing")
        (destination / "2.png").unlink()
        output = self.invoke(pdf, "--existing", "skip")
        self.assertIn("written=1, reused=2", output)
        self.assertEqual(first.read_bytes(), b"keep existing")
        unrelated = destination / "notes.txt"
        unrelated.write_text("keep", encoding="utf-8")
        extra = destination / "9.png"
        extra.write_bytes(b"extra")
        output = self.invoke(pdf, "--existing", "overwrite")
        self.assertEqual(first.read_bytes(), original)
        self.assertEqual(unrelated.read_text(encoding="utf-8"), "keep")
        self.assertEqual(extra.read_bytes(), b"extra")
        self.assertIn("Extra old numbered images preserved", output)

    def test_duplicate_stems_rejected_before_output_is_created(self):
        a = self.make_pdf(self.root / "left" / "same.pdf")
        b = self.make_pdf(self.root / "right" / "same.pdf")
        destination = self.root / "out"
        output = self.invoke(a, b, "--output", destination, expected=2)
        self.assertIn("Output collision", output)
        self.assertFalse(destination.exists())

    def test_corrupt_file_does_not_stop_other_pdf(self):
        source = self.root / "inputs"
        good = self.make_pdf(source / "good.pdf")
        (source / "broken.pdf").write_bytes(b"not a PDF")
        output = self.invoke(source, expected=1)
        self.assertIn("succeeded=1, failed=1", output)
        self.assertTrue((good.with_suffix("") / "1.png").is_file())

    def test_glob_and_nonrecursive_directory(self):
        a = self.make_pdf(self.root / "a.pdf")
        b = self.make_pdf(self.root / "b.pdf")
        nested = self.make_pdf(self.root / "nested" / "c.pdf")
        output = self.invoke(str(self.root / "*.pdf"), "--workers", "2")
        self.assertIn("PDFs=2, succeeded=2", output)
        self.assertTrue((a.with_suffix("") / "1.png").is_file())
        self.assertTrue((b.with_suffix("") / "1.png").is_file())
        self.assertFalse(nested.with_suffix("").exists())

    def test_empty_reuse_and_invalid_input_fail(self):
        pdf = self.make_pdf(self.root / "book.pdf")
        pdf.with_suffix("").mkdir()
        (pdf.with_suffix("") / "1.png").touch()
        output = self.invoke(pdf, "--existing", "skip", expected=1)
        self.assertIn("Cannot reuse empty image", output)
        self.invoke(self.root / "missing.pdf", expected=2)
        self.invoke(pdf, "--dpi", "0", expected=2)

    def test_default_watermark_is_faint_tiling(self):
        pdf = self.make_pdf(self.root / "book.pdf")
        plain = self.root / "plain"
        marked = self.root / "marked"
        self.invoke(pdf, "--output", plain)
        self.invoke(
            pdf, "--output", marked, "--watermark", "\u6c34\u5370\u793a\u4f8b",
        )
        with Image.open(plain / "1.png") as original, Image.open(marked / "1.png") as result:
            self.assertEqual(result.size, original.size)
            self.assertIsNotNone(ImageChops.difference(original, result).getbbox())
        explicit = self.root / "explicit"
        self.invoke(
            pdf, "--output", explicit, "--watermark", "\u6c34\u5370\u793a\u4f8b",
            "--watermark-position", "tile", "--watermark-opacity", "0.12",
        )
        self.assertEqual((marked / "1.png").read_bytes(), (explicit / "1.png").read_bytes())

    def test_overlay_positions_keep_dimensions_and_change_pixels(self):
        pdf = self.make_pdf(self.root / "book.pdf")
        self.invoke(pdf, "--output", self.root / "plain")
        for position in ("bottom-right", "diagonal", "tile"):
            with self.subTest(position=position):
                output = self.root / position
                self.invoke(
                    pdf, "--output", output, "--watermark", "DEMO",
                    "--watermark-position", position, "--watermark-opacity", "0.4",
                )
                with Image.open(self.root / "plain" / "1.png") as original, Image.open(output / "1.png") as marked:
                    self.assertEqual(marked.size, original.size)
                    self.assertIsNotNone(ImageChops.difference(original, marked).getbbox())

    def test_watermark_rejects_skip_and_bad_settings_before_writing(self):
        pdf = self.make_pdf(self.root / "book.pdf")
        destination = self.root / "out"
        for options in (
            ("--existing", "skip"),
            ("--watermark-opacity", "2"),
            ("--watermark-color", "invalid-color"),
            ("--watermark-font", str(self.root / "missing.ttf")),
            ("--watermark-position", "footer"),
            ("--watermark-position", "bottom-center"),
        ):
            with self.subTest(options=options):
                self.invoke(
                    pdf, "--output", destination, "--watermark", "DEMO",
                    *options, expected=2,
                )
                self.assertFalse(destination.exists())

    def test_watermark_jpg_and_overwrite_rerenders_without_accumulation(self):
        pdf = self.make_pdf(self.root / "book.pdf")
        destination = self.root / "out"
        options = (
            pdf, "--output", destination, "--watermark", "DEMO", "--format", "jpg",
        )
        self.invoke(*options)
        first = (destination / "1.jpg").read_bytes()
        self.invoke(*options, "--existing", "overwrite")
        self.assertEqual((destination / "1.jpg").read_bytes(), first)
        with Image.open(destination / "1.jpg") as image:
            image.verify()

    def test_watermark_corner_alignment_and_opacity(self):
        from watermark import TextWatermark

        base = Image.new("RGB", (600, 800), "white")
        marked = TextWatermark(
            "DEMO", position="bottom-right", opacity=0.1, color="#000000",
        ).render(base)
        difference = ImageChops.difference(base, marked)
        bounds = difference.getbbox()
        self.assertIsNotNone(bounds)
        self.assertGreater(bounds[0], 300)
        self.assertGreater(bounds[1], 400)
        self.assertLess(bounds[2], 600)
        self.assertLess(bounds[3], 800)
        self.assertLessEqual(max(channel[1] for channel in difference.getextrema()), 26)

    def test_default_tile_has_three_small_centered_marks(self):
        from watermark import TextWatermark

        base = Image.new("RGB", (900, 1200), "white")
        marked = TextWatermark("\u6c34\u5370\u793a\u4f8b").render(base)
        self.assertEqual(marked.size, base.size)
        difference = ImageChops.difference(base, marked)
        for row in range(3):
            region = difference.crop((0, row * 400, 900, (row + 1) * 400))
            bounds = region.getbbox()
            self.assertIsNotNone(bounds)
            left, top, right, bottom = bounds
            self.assertLess(abs((left + right) / 2 - 450), 15)
            self.assertLess(abs((top + bottom) / 2 - 200), 15)
            self.assertLess(right - left, 130)
            self.assertLess(bottom - top, 100)

    def test_watermark_batch_processes_all_pages(self):
        self.make_pdf(self.root / "inputs" / "a.pdf", 2)
        self.make_pdf(self.root / "inputs" / "b.pdf")
        output = self.invoke(
            self.root / "inputs", "--output", self.root / "out",
            "--watermark", "DEMO",
        )
        self.assertIn("PDFs=2, succeeded=2", output)
        self.assertIn("written=3", output)
        for relative in ("a/1.png", "a/2.png", "b/1.png"):
            with Image.open(self.root / "out" / relative) as image:
                self.assertEqual(image.size, (60, 80))

    def test_preview_is_self_contained_and_preserves_input(self):
        image = self.root / "sample.png"
        Image.new("RGB", (300, 400), "white").save(image)
        original = image.read_bytes()
        destination = self.root / "preview"
        command = [
            sys.executable, str(SCRIPT.with_name("preview_watermarks.py")),
            str(image), "--output", str(destination),
        ]
        result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(image.read_bytes(), original)
        self.assertEqual(
            (destination / "index.html").read_text(encoding="utf-8").count("data:image/png;base64,"),
            3,
        )
        for name in ("bottom-right.png", "diagonal.png", "tile.png", "comparison.png"):
            with Image.open(destination / name) as preview:
                preview.verify()
        result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(result.returncode, 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
