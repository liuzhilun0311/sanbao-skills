"""Integration checks; all documents and configuration stay in a test directory."""

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

import pymupdf as pdf

SCRIPT = Path(__file__).with_name("watermark.py")
SPEC = importlib.util.spec_from_file_location("watermark", SCRIPT)
wm = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(wm)
ARTIFACTS = None
TEXT = "\u5185\u90e8\u8d44\u6599\n{date}"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def make_sample(path):
    with pdf.open() as document:
        for index in range(6):
            page = document.new_page(width=842 if index == 3 else 595,
                                     height=595 if index == 3 else 842)
            if index == 1:
                page.draw_rect(page.rect, color=None, fill=(0, 0, 0))
            elif index in (2, 4, 5):
                for row in range(0, 900, 90):
                    for column in range(0, 900, 90):
                        if (row // 90 + column // 90) % 2 == 0:
                            page.draw_rect(pdf.Rect(column, row, column + 90, row + 90),
                                           color=None, fill=(0, 0, 0))
            page.insert_text((60, 110 if index == 5 else 50), f"ORIGINAL PAGE {index + 1}",
                             fontsize=16, color=(1, 0, 0))
            if index == 4:
                page.set_rotation(90)
            if index == 5:
                page.set_cropbox(pdf.Rect(40, 60, 555, 780))
                page.set_rotation(270)
        document[0].insert_link({"kind": pdf.LINK_URI, "from": pdf.Rect(35, 30, 225, 55),
                                 "uri": "https://example.com/"})
        document.set_metadata({"title": "Watermark validation", "author": "Test"})
        document.set_toc([[1, "Original bookmark", 1]])
        document.save(str(path))


def make_logo(path, jpeg=False):
    from PIL import Image, ImageDraw
    image = Image.new("RGBA", (400, 160), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rectangle((30, 40, 150, 120), fill=(235, 40, 55, 255))
    draw.rectangle((230, 40, 350, 120), fill=(30, 105, 230, 255))
    draw.polygon([(200, 5), (180, 35), (220, 35)], fill=(30, 180, 80, 255))
    draw.text((170, 70), "LOGO", fill=(120, 120, 120, 255))
    draw.rectangle((180, 125, 220, 150), fill=(200, 100, 50, 128))
    if jpeg:
        image = image.convert("RGB")
    image.save(path)


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="pdf-watermark-test-")
        self.root = Path(self.temporary.name)
        self.config = self.root / "config"
        self.source = self.root / "sample.pdf"
        make_sample(self.source)

    def tearDown(self):
        self.temporary.cleanup()

    def run_cli(self, command, *arguments, code=0, env=None):
        result = subprocess.run(
            [sys.executable, str(SCRIPT), command, *map(str, arguments),
             "--config-dir", str(self.config)],
            capture_output=True, text=True, encoding="utf-8", env=env,
        )
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        return json.loads(result.stdout if result.stdout.strip() else result.stderr)

    def preview(self, *extra):
        return self.run_cli("preview", self.source, "--text", TEXT, *extra)

    def apply_preview(self, result):
        return self.run_cli("apply", "--job", result["job"], "--confirm-preview")

    def test_preview_gate_pixels_preservation_and_collision(self):
        original = sha(self.source)
        denied = self.run_cli("apply", self.source, "--text", TEXT, code=2)
        self.assertIn("preview", denied["error"])
        preview = self.preview()
        self.assertFalse((self.config / "style.json").exists())
        self.assertEqual({item["background"] for item in preview["previews"]},
                         {"light", "dark", "mixed"})
        placements = {item["background"]: item["placements"] for item in preview["previews"]}
        self.assertTrue(all(item["fill"] == [1, 1, 1] for item in placements["dark"]))
        self.assertTrue(any(item["outline"] for item in placements["mixed"]))
        denied = self.run_cli("apply", "--job", preview["job"], code=2)
        self.assertIn("approval", denied["error"])
        output = self.apply_preview(preview)
        self.assertEqual(output["counts"], {"succeeded": 1, "skipped": 0, "failed": 0})
        target = Path(output["files"][0]["output"])
        self.assertEqual(sha(self.source), original)
        with pdf.open(str(self.source)) as source, pdf.open(str(target)) as result:
            self.assertEqual(len(source), len(result))
            self.assertEqual(result.metadata["title"], source.metadata["title"])
            self.assertEqual(result.get_toc(), source.get_toc())
            self.assertEqual(result[0].get_links()[0]["uri"], "https://example.com/")
            widths = re.findall(rb"2 Tr\s+([\d.]+) w", result[2].read_contents())
            self.assertTrue(widths)
            self.assertLess(max(float(width) for width in widths), 1)
            for index in range(len(source)):
                self.assertEqual(source[index].cropbox, result[index].cropbox)
                self.assertEqual(source[index].rotation, result[index].rotation)
                self.assertIn(f"ORIGINAL PAGE {index + 1}", result[index].get_text())
                self.assertIn("\u5185\u90e8\u8d44\u6599", result[index].get_text())
                before = source[index].get_pixmap(matrix=pdf.Matrix(0.5, 0.5))
                after = result[index].get_pixmap(matrix=pdf.Matrix(0.5, 0.5))
                self.assertNotEqual(before.samples, after.samples)
            if ARTIFACTS:
                ARTIFACTS.mkdir(parents=True, exist_ok=True)
                import shutil
                shutil.copy2(target, ARTIFACTS / "watermarked-demo.pdf")
                for index in range(len(result)):
                    result[index].get_pixmap(matrix=pdf.Matrix(0.8, 0.8)).save(
                        str(ARTIFACTS / f"page-{index + 1}.png"))
        cached = json.loads((self.config / "style.json").read_text(encoding="utf-8"))
        self.assertEqual(set(cached), {"version", "confirmed", "style"})
        self.assertNotIn(TEXT, json.dumps(cached))
        later = self.run_cli("apply", self.source, "--text", "REVIEW")
        self.assertTrue(later["files"][0]["output"].endswith("_watermarked_2.pdf"))
        self.assertTrue(target.exists())
        self.run_cli("apply", self.source, "--text", TEXT, "--opacity", "0.1", code=2)

    def test_pages_are_untouched_outside_selection(self):
        preview = self.preview("--pages", "1-3", "--skip-first", "--mode", "center")
        result = self.apply_preview(preview)
        with pdf.open(str(self.source)) as source, pdf.open(result["files"][0]["output"]) as target:
            for index in range(6):
                a = source[index].get_pixmap(matrix=pdf.Matrix(0.3, 0.3)).samples
                b = target[index].get_pixmap(matrix=pdf.Matrix(0.3, 0.3)).samples
                self.assertEqual(a == b, index not in (1, 2))
        self.assertEqual(result["files"][0]["pages"], [2, 3])

    def test_source_changes_and_scope_overrides_are_rejected(self):
        preview = self.preview()
        self.run_cli("apply", "--job", preview["job"], "--confirm-preview",
                     "--color", "#FFFFFF", code=2)
        with self.source.open("ab") as stream:
            stream.write(b"\n% source changed\n")
        result = self.run_cli("apply", "--job", preview["job"], "--confirm-preview", code=2)
        self.assertEqual(result["counts"]["skipped"], 1)
        self.assertIn("changed", result["files"][0]["reason"])
        self.assertFalse((self.config / "style.json").exists())

    def test_batch_discovery_and_failure_isolation(self):
        nested = self.root / "nested"
        nested.mkdir()
        make_sample(nested / "nested.PDF")
        generated = self.root / "watermarked"
        generated.mkdir()
        make_sample(generated / "already.pdf")
        (self.root / "broken.pdf").write_bytes(b"not a pdf")
        shallow = self.run_cli("preview", self.root, "--text", "LOCAL")
        self.assertEqual(len(shallow["files"]), 2)
        deep = self.run_cli("preview", self.root, "--text", "LOCAL", "--recursive")
        self.assertEqual(len(deep["files"]), 3)
        self.assertFalse(any("already.pdf" in item["source"] for item in deep["files"]))
        applied = self.run_cli("apply", "--job", deep["job"], "--confirm-preview", code=2)
        self.assertEqual(applied["counts"], {"succeeded": 2, "skipped": 0, "failed": 1})
        self.assertTrue(Path(applied["report"]).is_file())

    def test_encryption_and_signed_file_skip(self):
        encrypted = self.root / "encrypted.pdf"
        with pdf.open(str(self.source)) as source:
            source.save(str(encrypted), encryption=pdf.PDF_ENCRYPT_AES_256,
                        owner_pw="owner-secret", user_pw="reader-secret",
                        permissions=pdf.PDF_PERM_MODIFY | pdf.PDF_PERM_PRINT)
        denied = self.run_cli("preview", encrypted, "--text", TEXT, code=2)
        self.assertEqual(denied["files"][0]["status"], "skipped")
        environment = dict(os.environ, PDF_WATERMARK_TEST_PASSWORD="reader-secret")
        preview = self.run_cli("preview", encrypted, "--text", TEXT, "--password-env",
                               "PDF_WATERMARK_TEST_PASSWORD", env=environment)
        result = self.run_cli("apply", "--job", preview["job"], "--confirm-preview",
                              "--password-env", "PDF_WATERMARK_TEST_PASSWORD", env=environment)
        with pdf.open(result["files"][0]["output"]) as output:
            self.assertTrue(output.needs_pass)
            self.assertTrue(output.authenticate("reader-secret"))
            self.assertIn("\u5185\u90e8\u8d44\u6599", output[0].get_text())
        self.assertNotIn("reader-secret", Path(preview["job"]).read_text(encoding="utf-8"))
        signed = self.root / "signed.pdf"
        with pdf.open(str(self.source)) as source:
            signature = source.get_new_xref()
            source.update_object(signature,
                                 "<< /Type /Sig /ByteRange [0 1 2 3] /Contents <00> >>")
            source.xref_set_key(source.pdf_catalog(), "Perms", f"<< /DocMDP {signature} 0 R >>")
            source.save(str(signed))
        denied = self.run_cli("preview", signed, "--text", TEXT, code=2)
        self.assertEqual(denied["files"][0]["status"], "skipped")
        self.assertIn("Signature", denied["files"][0]["reason"])

    def test_validation_and_literal_variable_replacement(self):
        self.assertEqual(wm.select_pages("1,3-5", 5, True), [2, 3, 4])
        with self.assertRaises(ValueError):
            wm.select_pages("0-2", 5, False)
        text = wm.expand_text("{filename} {date}", Path("{date}.pdf"), "2026-12-17")
        self.assertEqual(text, "{date} 2026-12-17")
        self.run_cli("preview", self.source, "--text", TEXT, "--opacity", "nan", code=2)
        self.run_cli("preview", self.source, "--text", " ", code=2)
        self.run_cli("preview", self.source, "--text", TEXT, "--pages", "99", code=2)

    def test_renamed_skill_reads_legacy_pdf_preferences(self):
        legacy = self.root / "pdf-watermark"
        legacy.mkdir()
        original = {key: wm.DEFAULTS[key] for key in wm.LEGACY_STYLE_KEYS}
        (legacy / "style.json").write_text(json.dumps({
            "version": 1, "confirmed": True, "style": original,
        }), encoding="utf-8")
        self.assertEqual(wm.read_config(self.root / "watermark-gen"),
                         wm.validate_style(original))

    def test_restricted_pdf_needs_owner_authorization(self):
        restricted = self.root / "restricted.pdf"
        with pdf.open(str(self.source)) as source:
            source.save(str(restricted), encryption=pdf.PDF_ENCRYPT_AES_256,
                        owner_pw="owner-secret", user_pw="",
                        permissions=pdf.PDF_PERM_PRINT)
        denied = self.run_cli("preview", restricted, "--text", TEXT, code=2)
        self.assertEqual(denied["files"][0]["status"], "skipped")
        environment = dict(os.environ, PDF_WATERMARK_TEST_PASSWORD="owner-secret")
        approved = self.run_cli("preview", restricted, "--text", TEXT, "--password-env",
                                "PDF_WATERMARK_TEST_PASSWORD", env=environment)
        self.assertTrue(approved["previews"])

    def test_logo_alpha_orientation_and_source_preservation(self):
        logo = self.root / "logo.png"
        make_logo(logo)
        original = sha(self.source)
        preview = self.run_cli("preview", self.source, "--image", logo, "--opacity", "0.5")
        self.assertEqual(len(preview["previews"][0]["placements"]), 1)
        result = self.apply_preview(preview)
        target = Path(result["files"][0]["output"])
        self.assertEqual(original, sha(self.source))
        with pdf.open(str(self.source)) as source, pdf.open(str(target)) as output:
            for index in range(6):
                self.assertEqual(source[index].cropbox, output[index].cropbox)
                self.assertEqual(source[index].rotation, output[index].rotation)
                self.assertIn(f"ORIGINAL PAGE {index + 1}", output[index].get_text())
                self.assertTrue(output[index].get_images())
            for index in (0, 1, 4, 5):
                before = source[index].get_pixmap(alpha=False)
                after = output[index].get_pixmap(alpha=False)
                width = output[index].rect.width * 0.22
                left = (output[index].rect.width - width) / 2
                top = output[index].rect.height / 2 - width * 0.2
                # Red remains on the displayed left, even with rotated/cropped pages.
                x, y = round(left + width * 0.2), round(top + width * 0.5 * 0.4)
                a, b = before.pixel(x, y), after.pixel(x, y)
                self.assertAlmostEqual(b[0], round(a[0] * 0.5 + 235 * 0.5), delta=3,
                                       msg=f"Page {index + 1}: {a} -> {b}")
                self.assertAlmostEqual(b[2], round(a[2] * 0.5 + 55 * 0.5), delta=3,
                                       msg=f"Page {index + 1}: {a} -> {b}")
                # Transparent padding does not introduce a white rectangle.
                x, y = round(left + width * 0.02), round(top + width * 0.2)
                self.assertEqual(before.pixel(x, y), after.pixel(x, y))
                x, y = round(left + width * 0.5), round(top + width * 0.345)
                a, b = before.pixel(x, y), after.pixel(x, y)
                self.assertAlmostEqual(b[0], round(a[0] * 0.75 + 200 * 0.25), delta=3)
            if ARTIFACTS:
                import shutil
                ARTIFACTS.mkdir(parents=True, exist_ok=True)
                shutil.copy2(target, ARTIFACTS / "logo-watermarked-demo.pdf")
                shutil.copy2(logo, ARTIFACTS / "logo.png")
                for index in (0, 1, 4, 5):
                    output[index].get_pixmap(matrix=pdf.Matrix(0.8, 0.8)).save(
                        str(ARTIFACTS / f"logo-page-{index + 1}.png"))
        cached = json.loads((self.config / "style.json").read_text(encoding="utf-8"))
        self.assertEqual(cached["style"]["image_sha256"], sha(logo))
        self.assertNotIn(str(logo), json.dumps(cached))
        self.run_cli("apply", self.source, "--image", logo)
        other = self.root / "other-logo.png"
        from PIL import Image
        Image.new("RGB", (100, 100), (20, 220, 60)).save(other)
        self.run_cli("apply", self.source, "--image", other, code=2)
        self.run_cli("apply", self.source, "--text", TEXT, code=2)

    def test_logo_change_is_preview_gated(self):
        logo = self.root / "logo.png"
        make_logo(logo)
        self.run_cli("apply", self.source, "--image", logo, code=2)
        preview = self.run_cli("preview", self.source, "--image", logo)
        self.run_cli("apply", "--job", preview["job"], "--confirm-preview",
                     "--image", logo, code=2)
        from PIL import Image
        Image.new("RGB", (400, 160), (60, 200, 20)).save(logo)
        denied = self.run_cli("apply", "--job", preview["job"],
                              "--confirm-preview", code=2)
        self.assertIn("changed", denied["error"])
        self.assertFalse((self.config / "style.json").exists())

    def test_logo_tiling_rotation_corner_and_jpeg(self):
        logo = self.root / "logo.jpg"
        make_logo(logo, jpeg=True)
        preview = self.run_cli("preview", self.source, "--image", logo, "--mode", "tile",
                               "--angle", "37", "--image-width", "18", "--pages", "2,5-6")
        self.assertGreater(len(preview["previews"][0]["placements"]), 1)
        result = self.apply_preview(preview)
        self.assertEqual(result["files"][0]["pages"], [2, 5, 6])
        with pdf.open(result["files"][0]["output"]) as output:
            self.assertFalse(output[0].get_images())
            for index in (1, 4, 5):
                self.assertTrue(output[index].get_images())
                bounds = output[index].rect
                for box in output[index].get_image_rects(output[index].get_images()[0][0]):
                    visible = box * output[index].rotation_matrix
                    self.assertGreaterEqual(visible.x0, 23.9)
                    self.assertGreaterEqual(visible.y0, 23.9)
                    self.assertLessEqual(visible.x1, bounds.width - 23.9)
                    self.assertLessEqual(visible.y1, bounds.height - 23.9)
            if ARTIFACTS:
                output[4].get_pixmap(matrix=pdf.Matrix(0.8, 0.8)).save(
                    str(ARTIFACTS / "logo-tiled-rotated.png"))
        corner = self.run_cli("preview", self.source, "--image", logo, "--mode", "center",
                              "--angle", "0", "--position", "bottom-right", "--margin", "30")
        box = corner["previews"][0]["placements"][0]["rect"]
        self.assertAlmostEqual(box[2], 595 - 30, delta=0.01)
        self.assertAlmostEqual(box[3], 842 - 30, delta=0.01)

    def test_logo_input_validation_and_old_style_migration(self):
        from PIL import Image
        invisible = self.root / "invisible.png"
        Image.new("RGBA", (100, 100)).save(invisible)
        denied = self.run_cli("preview", self.source, "--image", invisible, code=2)
        self.assertIn("transparent", denied["error"])
        logo = self.root / "logo.png"
        make_logo(logo)
        self.run_cli("preview", self.source, "--image", logo, "--color", "#ffffff", code=2)
        self.run_cli("preview", self.source, "--image", logo, "--image-width", "nan", code=2)
        self.run_cli("preview", self.source, "--text", TEXT, "--position", "center", code=2)
        animated = self.root / "multipage.tiff"
        Image.new("RGB", (20, 20)).save(
            animated, save_all=True, append_images=[Image.new("RGB", (20, 20), "red")])
        self.run_cli("preview", self.source, "--image", animated, code=2)
        self.config.mkdir()
        legacy = {key: wm.DEFAULTS[key] for key in wm.LEGACY_STYLE_KEYS}
        (self.config / "style.json").write_text(
            json.dumps({"version": 1, "confirmed": True, "style": legacy}), encoding="utf-8")
        self.run_cli("apply", self.source, "--text", TEXT)


if __name__ == "__main__":
    options = argparse.ArgumentParser()
    options.add_argument("--artifacts", type=Path)
    parsed, remaining = options.parse_known_args()
    ARTIFACTS = parsed.artifacts.resolve() if parsed.artifacts else None
    unittest.main(argv=[sys.argv[0], *remaining])
