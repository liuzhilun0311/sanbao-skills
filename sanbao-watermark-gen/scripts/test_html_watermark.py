"""HTML integration checks, including real browser interaction and printed PDFs."""

import argparse
import base64
import io
import json
from pathlib import Path
import re
import shutil
import tempfile
import unittest

import pymupdf as pdf
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright

import html_watermark as html
import test_watermark as fixtures

ARTIFACTS = None


def make_html(directory, name="report.html"):
    source = directory / name
    (directory / "site.css").write_text("""
body { margin: 0; font: 16px Arial, sans-serif; color: #202020; }
section { box-sizing: border-box; min-height: 800px; padding: 40px; break-after: page; }
section:last-child { break-after: auto; background: #080808; color: white; }
h1, h2 { font-size: 28px; }
button, a, input { font-size: 16px; padding: 8px; }
#asset { width: 70px; height: 30px; background: rgb(20, 170, 100); }
@page { size: A4; margin: 18mm; }
@media (max-width: 500px) { section { padding: 20px; } }
""", encoding="utf-8")
    source.write_text("""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>Original report</title>
<link rel="stylesheet" href="site.css"><script>window.fixtureReady = true;</script></head><body>
<section><h1>Original HTML report</h1><p>Local CSS, links and buttons.</p>
<div id="asset"></div>
<svg id="original-svg" width="100" height="40"><defs>
<linearGradient id="paint"><stop stop-color="red"/><stop offset="1" stop-color="blue"/></linearGradient>
</defs><rect width="100" height="40" fill="url(#paint)"/></svg>
<p><a id="jump" href="#target">Jump to last section</a></p>
<button id="clicker" onclick="document.getElementById('count').textContent='Clicked'">Test button</button>
<span id="count">Ready</span><input id="entry" aria-label="Test input">
</section><section><h2>Middle page</h2><p>Searchable original content.</p></section>
<section><h2 id="target">Dark last page</h2><p>Watermark remains visible while scrolling.</p></section>
</body></html>""", encoding="utf-8")
    return source


class HTMLTests(unittest.TestCase):
    run_cli = fixtures.IntegrationTests.run_cli
    apply_preview = fixtures.IntegrationTests.apply_preview

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="watermark-gen-html-")
        self.root = Path(self.temporary.name)
        self.config = self.root / "config"
        self.source = make_html(self.root)

    def tearDown(self):
        self.temporary.cleanup()

    def preview(self, *extra):
        return self.run_cli("preview", self.source, "--text", fixtures.TEXT, *extra)

    def test_screen_preview_links_assets_interaction_and_mobile(self):
        original = fixtures.sha(self.source)
        self.run_cli("apply", self.source, "--text", fixtures.TEXT, code=2)
        preview = self.preview()
        self.assertEqual(preview["preview_network"], "offline")
        self.assertEqual({item["viewport"] for item in preview["previews"]},
                         {"desktop", "mobile", "print"})
        self.assertTrue(Path(preview["print_pdf"]).exists())
        self.assertFalse((self.config / "html/style.json").exists())
        result = self.apply_preview(preview)
        output = Path(result["files"][0]["output"])
        self.assertEqual(fixtures.sha(self.source), original)
        self.assertTrue(output.name.endswith("_watermarked.html"))
        document = BeautifulSoup(output.read_bytes(), "html.parser")
        self.assertEqual(document.title.string, "Original report")
        self.assertEqual(len(document.select(html.OVERLAY_SELECTOR)), 1)
        self.assertEqual(len(document.find_all("script")), 1)
        with sync_playwright() as runtime:
            browser = runtime.chromium.launch(headless=True, executable_path=html.browser_executable())
            try:
                page = browser.new_page(offline=True, viewport={"width": 1366, "height": 900})
                page.goto(output.as_uri())
                self.assertTrue(page.evaluate("window.fixtureReady"))
                self.assertEqual(page.locator("#asset").evaluate(
                    "e => getComputedStyle(e).backgroundColor"), "rgb(20, 170, 100)")
                self.assertEqual(page.locator("section").last.evaluate(
                    "e => getComputedStyle(e).backgroundColor"), "rgb(8, 8, 8)")
                self.assertEqual(page.locator(html.OVERLAY_SELECTOR).evaluate(
                    "e => getComputedStyle(e, '::before').pointerEvents"), "none")
                from PIL import Image, ImageChops
                shown = Image.open(io.BytesIO(page.screenshot()))
                page.locator(html.OVERLAY_SELECTOR).evaluate(
                    "e => e.style.setProperty('--watermark-gen-display', 'none', 'important')")
                hidden = Image.open(io.BytesIO(page.screenshot()))
                blank_region = ImageChops.difference(shown, hidden).crop((600, 100, 1300, 700))
                self.assertIsNotNone(blank_region.getbbox(), "No watermark on blank white background")
                page.locator(html.OVERLAY_SELECTOR).evaluate(
                    "e => e.style.removeProperty('--watermark-gen-display')")
                page.locator("#clicker").click()
                self.assertEqual(page.locator("#count").inner_text(), "Clicked")
                page.locator("#entry").fill("Editable")
                self.assertEqual(page.locator("#entry").input_value(), "Editable")
                page.locator("#jump").click()
                self.assertEqual(page.url, output.as_uri() + "#target")
                self.assertEqual(page.locator(html.OVERLAY_SELECTOR).evaluate(
                    "e => getComputedStyle(e, '::before').position"), "fixed")
                page.set_viewport_size({"width": 390, "height": 844})
                self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 390)
                page.goto(output.as_uri())
                page.locator(html.OVERLAY_SELECTOR).evaluate(
                    "e => e.style.setProperty('--watermark-gen-display', 'none', 'important')")
                after = page.locator("#original-svg").screenshot()
                page.goto(self.source.as_uri())
                before = page.locator("#original-svg").screenshot()
                self.assertEqual(before, after, "Original SVG paint references changed.")
            finally:
                browser.close()
        self.assertTrue((self.config / "html/style.json").exists())
        self.assertFalse((self.config / "style.json").exists())
        self.run_cli("apply", self.source, "--text", "NEW CONTENT")
        if ARTIFACTS:
            demo = ARTIFACTS / "html"
            demo.mkdir(parents=True, exist_ok=True)
            for item in preview["previews"]:
                shutil.copy2(item["image"], demo / Path(item["image"]).name)
            shutil.copy2(preview["print_pdf"], demo / "print-preview.pdf")
            shutil.copy2(self.root / "site.css", ARTIFACTS / "site.css")
            demo_source = ARTIFACTS / "report.html"
            shutil.copy2(self.source, demo_source)
            job = json.loads(Path(preview["job"]).read_text(encoding="utf-8"))
            text = fixtures.wm.expand_text(fixtures.TEXT, demo_source, job["date"])
            (demo / output.name).write_bytes(html.build(
                demo_source, demo / output.name, text, fixtures.wm.select_font(job["style"]),
                job["style"], None))

    def test_print_repeats_on_every_page_without_background_option(self):
        document = BeautifulSoup(self.source.read_bytes(), "html.parser")
        tail = document.new_tag("script")
        tail.string = "void 0;"
        document.body.append(tail)
        self.source.write_bytes(document.encode("utf-8"))
        preview = self.preview()
        with sync_playwright() as runtime:
            browser = runtime.chromium.launch(headless=True, executable_path=html.browser_executable())
            try:
                page = browser.new_page(offline=True, viewport={"width": 1366, "height": 900})
                page.goto(Path(preview["preview_html"]).as_uri())
                page.emulate_media(media="print")
                enabled = page.pdf(format="A4", print_background=False, prefer_css_page_size=True)
                page.locator(html.OVERLAY_SELECTOR).evaluate(
                    "e => e.style.setProperty('--watermark-gen-display', 'none', 'important')")
                disabled = page.pdf(format="A4", print_background=False, prefer_css_page_size=True)
            finally:
                browser.close()
        with pdf.open(stream=enabled, filetype="pdf") as watermarked, pdf.open(
                stream=disabled, filetype="pdf") as original:
            self.assertEqual(len(watermarked), len(original))
            self.assertGreaterEqual(len(watermarked), 3)
            for index in range(len(original)):
                self.assertIn("Original HTML report" if index == 0 else (
                    "Middle page" if index == 1 else "Dark last page"), watermarked[index].get_text())
                before = original[index].get_pixmap(colorspace=pdf.csGRAY).samples
                after = watermarked[index].get_pixmap(colorspace=pdf.csGRAY).samples
                changed = sum(abs(a - b) > 4 for a, b in zip(before, after))
                self.assertGreater(changed, 500, f"No printed watermark on page {index + 1}")

    def test_image_logo_is_embedded_and_keeps_transparency(self):
        logo = self.root / "logo.png"
        fixtures.make_logo(logo)
        preview = self.run_cli("preview", self.source, "--image", logo,
                               "--position", "bottom-right", "--opacity", "0.5")
        result = self.apply_preview(preview)
        output = Path(result["files"][0]["output"])
        document = BeautifulSoup(output.read_bytes(), "html.parser")
        css = document.select_one("style[data-watermark-gen]").string
        encoded = re.search(r"data:image/png;base64,([A-Za-z0-9+/=]+)", css)[1]
        from PIL import Image
        graphic = Image.open(io.BytesIO(base64.b64decode(encoded)))
        self.assertEqual(graphic.getchannel("A").getextrema(), (0, 128))
        self.assertIn("right 32.0px bottom 32.0px", css)
        self.assertIn("mix-blend-mode: normal", css)
        logo.unlink()
        with sync_playwright() as runtime:
            browser = runtime.chromium.launch(headless=True, executable_path=html.browser_executable())
            try:
                page = browser.new_page(offline=True, viewport={"width": 390, "height": 844})
                page.goto(output.as_uri())
                self.assertIn("data:image/png;base64,", page.locator(
                    html.OVERLAY_SELECTOR).evaluate(
                        "e => getComputedStyle(e, '::before').backgroundImage"))
                if ARTIFACTS:
                    page.screenshot(path=str(ARTIFACTS / "html-logo-mobile.png"))
            finally:
                browser.close()

    def test_text_is_not_html_and_csp_is_skipped(self):
        payload = '<script>alert("watermark")</script>'
        preview = self.run_cli("preview", self.source, "--text", payload)
        document = BeautifulSoup(Path(preview["preview_html"]).read_bytes(), "html.parser")
        self.assertEqual(len(document.find_all("script")), 1)
        self.assertNotIn(payload, str(document))
        restricted = self.root / "restricted.html"
        restricted.write_text('<meta http-equiv="Content-Security-Policy" '
                              'content="default-src \'self\'"><p>Restricted</p>', encoding="utf-8")
        result = self.run_cli("preview", restricted, "--text", "TEST", code=2)
        self.assertEqual(result["files"][0]["status"], "skipped")
        self.assertIn("Content-Security-Policy", result["files"][0]["reason"])

    def test_changed_source_scope_and_mixed_folder(self):
        preview = self.preview()
        with self.source.open("a", encoding="utf-8") as stream:
            stream.write("<!-- changed -->")
        result = self.run_cli("apply", "--job", preview["job"], "--confirm-preview", code=2)
        self.assertEqual(result["counts"]["skipped"], 1)
        self.run_cli("preview", self.source, "--text", "TEST", "--pages", "1", code=2)
        fixtures.make_sample(self.root / "report.pdf")
        self.run_cli("preview", self.root, "--text", "TEST", code=2)
        nested = self.root / "nested"
        nested.mkdir()
        make_html(nested, "nested.HTM")
        batch = self.run_cli("preview", self.root, "--text", "TEST", "--format", "html",
                             "--recursive")
        self.assertEqual(len(batch["files"]), 2)
        result = self.apply_preview(batch)
        self.assertEqual(result["counts"]["succeeded"], 2)
        self.assertTrue(any(item["output"].endswith(".htm") for item in result["files"]))

    def test_existing_base_and_non_utf8_source(self):
        assets = self.root / "assets"
        assets.mkdir()
        (assets / "style.css").write_text("#sample { color: rgb(10, 120, 40); }",
                                         encoding="utf-8")
        source = self.root / "legacy.htm"
        source.write_bytes((
            '<!doctype html><html><head><meta charset="gbk">'
            '<base href="assets/"><link rel="stylesheet" href="style.css"></head>'
            '<body><p id="sample">\u539f\u59cb\u4e2d\u6587</p></body></html>'
        ).encode("gbk"))
        preview = self.run_cli("preview", source, "--text", "TEST")
        result = self.apply_preview(preview)
        output = Path(result["files"][0]["output"])
        document = BeautifulSoup(output.read_bytes(), "html.parser")
        self.assertEqual(document.select_one("#sample").get_text(), "\u539f\u59cb\u4e2d\u6587")
        self.assertEqual(document.find("meta")["charset"], "utf-8")
        with sync_playwright() as runtime:
            browser = runtime.chromium.launch(headless=True, executable_path=html.browser_executable())
            try:
                page = browser.new_page(offline=True)
                page.goto(output.as_uri())
                self.assertEqual(page.locator("#sample").evaluate(
                    "e => getComputedStyle(e).color"), "rgb(10, 120, 40)")
            finally:
                browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--artifacts", type=Path)
    arguments, remaining = parser.parse_known_args()
    ARTIFACTS = arguments.artifacts.resolve() if arguments.artifacts else None
    if ARTIFACTS:
        ARTIFACTS.mkdir(parents=True, exist_ok=True)
    unittest.main(argv=[__file__, *remaining])
