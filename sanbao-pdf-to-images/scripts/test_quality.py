"""Quality integration tests using generated raster, vector and mixed PDFs."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from PIL import Image, ImageChops, ImageDraw
from pypdf import PdfReader, PdfWriter
from pypdf.generic import (
    ArrayObject, DecodedStreamObject, DictionaryObject, FloatObject, NameObject,
    NumberObject,
)
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas


SCRIPT = Path(__file__).with_name("pdf_to_images.py")


class QualityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="pdf-quality-test-")
        self.root = Path(self.temp.name)
        self.pdf = self.root / "book.pdf"
        self.out = self.root / "out"

    def tearDown(self):
        self.temp.cleanup()

    def run_export(self, *options, expected=0):
        result = subprocess.run(
            [sys.executable, str(SCRIPT), str(self.pdf), "--output", str(self.out),
             *map(str, options)],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
        return result.stdout

    def report(self):
        return json.loads((self.out / "quality-report.json").read_text(encoding="utf-8"))

    def make_image_pdf(self, size=(80, 120)):
        image = Image.new("RGB", size, "#d0e5c0")
        ImageDraw.Draw(image).rectangle((5, 7, 30, 35), fill="#173e7a")
        image.save(self.pdf, format="PDF", resolution=72)

    def rewrite(self, change):
        reader = PdfReader(self.pdf)
        writer = PdfWriter()
        writer.clone_document_from_reader(reader)
        change(writer, writer.pages[0])
        with self.pdf.open("wb") as output:
            writer.write(output)

    def test_native_preserves_decoded_original_pixels(self):
        self.make_image_pdf()
        original_pdf = self.pdf.read_bytes()
        expected = PdfReader(self.pdf).pages[0].images[0].image.convert("RGB")
        self.run_export()
        with Image.open(self.out / "1.png") as result:
            self.assertEqual(result.size, (80, 120))
            self.assertIsNone(ImageChops.difference(result, expected).getbbox())
        page = self.report()["pages"][0]
        self.assertEqual(page["strategy"], "native")
        self.assertIn("low_resolution_source", page["warnings"])
        self.assertEqual(self.pdf.read_bytes(), original_pdf)

    def test_vector_defaults_to_300_dpi(self):
        document = canvas.Canvas(str(self.pdf), pagesize=(72, 108))
        document.setFont("Helvetica", 6)
        document.drawString(4, 50, "Small vector text 012345")
        document.line(2, 20, 65, 20)
        document.save()
        self.run_export()
        with Image.open(self.out / "1.png") as result:
            self.assertEqual(result.size, (300, 450))
            self.assertIsNotNone(ImageChops.difference(
                result.convert("RGB"), Image.new("RGB", result.size, "white"),
            ).getbbox())
        page = self.report()["pages"][0]
        self.assertEqual(page["strategy"], "render")
        self.assertEqual(page["selected_dpi"], 300)

    def test_mixed_document_selects_each_page_independently(self):
        document = canvas.Canvas(str(self.pdf), pagesize=(72, 72))
        image = Image.new("RGB", (600, 600), "#194b7b")
        document.drawImage(ImageReader(image), 0, 0, width=72, height=72)
        document.showPage()
        document.drawString(2, 30, "Vector")
        document.showPage()
        document.drawImage(ImageReader(image), 0, 0, width=72, height=72)
        document.setFillColorRGB(1, 0, 0)
        document.drawString(2, 30, "Overlay")
        document.save()
        self.run_export()
        pages = self.report()["pages"]
        # ReportLab includes harmless text-state setup, so native is conservative.
        self.assertEqual(pages[1]["selected_dpi"], 300)
        self.assertEqual(pages[2]["selected_dpi"], 600)
        self.assertEqual(pages[2]["output_pixels"], [600, 600])
        self.assertGreaterEqual(pages[0]["output_pixels"][0], 600)

    def test_nested_form_transform_preserves_effective_resolution(self):
        document = canvas.Canvas(str(self.pdf), pagesize=(72, 72))
        document.beginForm("picture")
        document.drawImage(
            ImageReader(Image.new("RGB", (600, 600), "#1b8270")),
            0, 0, width=72, height=72,
        )
        document.endForm()
        document.saveState()
        document.scale(0.5, 0.5)
        document.doForm("picture")
        document.restoreState()
        document.save()
        self.run_export()
        page = self.report()["pages"][0]
        self.assertEqual(page["selected_dpi"], 1200)
        self.assertEqual(page["output_pixels"], [1200, 1200])

    def test_explicit_dpi_overrides_native_detection(self):
        self.make_image_pdf()
        self.run_export("--dpi", "150")
        with Image.open(self.out / "1.png") as image:
            self.assertEqual(image.size, (167, 250))
        page = self.report()["pages"][0]
        self.assertEqual(page["strategy"], "render")
        self.assertEqual(page["selected_dpi"], 150)
        self.assertEqual(self.report()["mode"], "manual")

    def test_rotation_falls_back_to_complete_page_rendering(self):
        self.make_image_pdf()
        self.rewrite(lambda writer, page: page.rotate(90))
        self.run_export()
        with Image.open(self.out / "1.png") as image:
            self.assertEqual(image.size, (500, 334))
        self.assertEqual(self.report()["pages"][0]["strategy"], "render")

    def test_user_unit_preserves_physical_size_for_auto_and_manual(self):
        document = canvas.Canvas(str(self.pdf), pagesize=(72, 108))
        document.drawString(4, 50, "Scaled page")
        document.save()
        self.rewrite(lambda writer, page: page.update({
            NameObject("/UserUnit"): NumberObject(2),
        }))
        for rotation in (0, 90, 270):
            self.rewrite(lambda writer, page: page.update({
                NameObject("/Rotate"): NumberObject(rotation),
            }))
            for dpi, size in (("auto", [600, 900]), ("150", [300, 450])):
                with self.subTest(dpi=dpi, rotation=rotation):
                    self.run_export("--dpi", dpi, "--existing", "overwrite")
                    expected = size[::-1] if rotation else size
                    self.assertEqual(self.report()["pages"][0]["output_pixels"], expected)
                    with Image.open(self.out / "1.png") as result:
                        self.assertIsNotNone(ImageChops.difference(
                            result.convert("RGB"), Image.new("RGB", result.size, "white"),
                        ).getbbox())

    def test_crop_is_respected_and_not_replaced_with_entire_image(self):
        self.make_image_pdf(size=(600, 600))

        def crop(writer, page):
            page.mediabox.upper_right = (72, 72)
            page.cropbox.lower_left = (0, 0)
            page.cropbox.upper_right = (36, 72)
            contents = page.get_contents()
            for operands, operator in contents.operations:
                if operator == b"cm":
                    operands[0] = FloatObject(72)
                    operands[3] = FloatObject(72)
            page.replace_contents(contents)

        self.rewrite(crop)
        self.run_export()
        page = self.report()["pages"][0]
        self.assertEqual(page["strategy"], "render")
        self.assertEqual(page["selected_dpi"], 600)
        self.assertEqual(page["output_pixels"], [300, 600])

    def test_soft_mask_is_rendered_with_its_background(self):
        image = Image.new("RGBA", (72, 72), (0, 0, 0, 0))
        ImageDraw.Draw(image).rectangle((20, 20, 50, 50), fill=(255, 0, 0, 128))
        document = canvas.Canvas(str(self.pdf), pagesize=(72, 72))
        document.drawImage(ImageReader(image), 0, 0, width=72, height=72, mask="auto")
        document.save()
        self.run_export()
        self.assertEqual(self.report()["pages"][0]["strategy"], "render")
        with Image.open(self.out / "1.png") as result:
            self.assertEqual(result.convert("RGB").getpixel((1, 1)), (255, 255, 255))

    def test_annotation_prevents_native_shortcut(self):
        self.make_image_pdf()

        def annotate(writer, page):
            annotation = DictionaryObject({
                NameObject("/Type"): NameObject("/Annot"),
                NameObject("/Subtype"): NameObject("/Square"),
                NameObject("/Rect"): ArrayObject([FloatObject(n) for n in (10, 10, 50, 50)]),
                NameObject("/C"): ArrayObject([FloatObject(n) for n in (1, 0, 0)]),
            })
            writer.add_annotation(0, annotation)

        self.rewrite(annotate)
        self.run_export()
        self.assertEqual(self.report()["pages"][0]["strategy"], "render")
        with Image.open(self.out / "1.png") as result:
            reds = sum(r > 200 and g < 80 and b < 80 for r, g, b in result.convert("RGB").getdata())
            self.assertGreater(reds, 50)

    def test_resource_limit_fails_instead_of_downsampling(self):
        self.make_image_pdf(size=(600, 600))
        output = self.run_export("--max-megapixels", "0.1", expected=1)
        self.assertIn("pixel limit", output.lower())
        self.assertFalse((self.out / "1.png").exists())

    def test_higher_resolution_soft_mask_is_not_downsampled(self):
        self.make_image_pdf(size=(72, 72))

        def attach_mask(writer, page):
            mask = DecodedStreamObject()
            mask.update({
                NameObject("/Type"): NameObject("/XObject"),
                NameObject("/Subtype"): NameObject("/Image"),
                NameObject("/Width"): NumberObject(600),
                NameObject("/Height"): NumberObject(600),
                NameObject("/BitsPerComponent"): NumberObject(8),
                NameObject("/ColorSpace"): NameObject("/DeviceGray"),
            })
            mask.set_data(Image.new("L", (600, 600), 128).tobytes())
            image = next(iter(page["/Resources"]["/XObject"].values())).get_object()
            image[NameObject("/SMask")] = writer._add_object(mask)

        self.rewrite(attach_mask)
        self.run_export()
        self.assertEqual(self.report()["pages"][0]["selected_dpi"], 600)
        self.assertEqual(self.report()["pages"][0]["output_pixels"], [600, 600])

    def test_unrelated_quality_report_is_not_overwritten(self):
        self.make_image_pdf()
        self.out.mkdir()
        report = self.out / "quality-report.json"
        report.write_text("my existing document", encoding="utf-8")
        self.run_export(expected=1)
        self.assertEqual(report.read_text(encoding="utf-8"), "my existing document")
        self.assertFalse((self.out / "1.png").exists())

    def test_skip_marks_existing_quality_as_unverified(self):
        self.make_image_pdf()
        self.run_export()
        self.run_export("--existing", "skip")
        self.assertEqual(self.report()["pages"][0]["strategy"], "reused_unverified")


if __name__ == "__main__":
    unittest.main(verbosity=2)
