"""Generate local HTML overlays and render offline screen / print previews."""

from __future__ import annotations

import base64
import io
import os
from pathlib import Path
import shutil
from urllib.parse import quote
from uuid import uuid4


class UnsupportedHTML(ValueError):
    pass


OVERLAY_SELECTOR = "html[data-watermark-gen-root]"


def parse_source(source):
    try:
        from bs4 import BeautifulSoup, Doctype
    except ImportError:
        raise ValueError("HTML processing requires beautifulsoup4.")
    soup = BeautifulSoup(Path(source).read_bytes(), "html.parser")
    for meta in soup.find_all("meta"):
        if str(meta.get("http-equiv", "")).casefold() == "content-security-policy":
            raise UnsupportedHTML("HTML has a Content-Security-Policy; its policy was not relaxed.")
    if soup.html is None:
        root, body = soup.new_tag("html"), soup.new_tag("body")
        for node in list(soup.contents):
            if not isinstance(node, Doctype):
                body.append(node.extract())
        root.append(body)
        soup.append(root)
    if soup.head is None:
        soup.html.insert(0, soup.new_tag("head"))
    if soup.body is None:
        body = soup.new_tag("body")
        for node in list(soup.html.contents):
            if node is not soup.head:
                body.append(node.extract())
        soup.html.append(body)
    for element in list(soup.select("[data-watermark-gen]")):
        element.decompose()
    soup.html.attrs.pop("data-watermark-gen-root", None)
    return soup


def graphic(text, font, style, logo):
    from PIL import Image
    if logo:
        return Image.open(io.BytesIO(logo["stream"])).convert("RGBA"), logo["source_width"], 1.0
    import pymupdf as pdf
    lines = text.split("\n")
    size = 28 if style["font_size"] == "auto" else style["font_size"]
    unit_width = max(font.text_length(line, fontsize=1) for line in lines)
    unit_height = font.ascender - font.descender + 1.3 * (len(lines) - 1)
    if style["font_size"] == "auto":
        size = min(size, 220 / max(unit_width, unit_height, 1))
    if size < 4:
        raise ValueError("HTML watermark text is too long; add line breaks.")
    width, height = max(1, unit_width * size), max(1, unit_height * size)
    color = (0.28, 0.28, 0.28) if style["color"] == "auto" else tuple(
        int(style["color"][index:index + 2], 16) / 255 for index in (1, 3, 5))
    outlined = style["outline"] == "on" or (
        style["color"] == "auto" and style["outline"] != "off")
    with pdf.open() as document:
        page = document.new_page(width=width + 8, height=height + 8)
        page.insert_font(fontname="wmfont", fontbuffer=font.buffer)
        for index, line in enumerate(lines):
            if line:
                page.insert_text(
                    (4 + (width - font.text_length(line, fontsize=size)) / 2,
                     4 + font.ascender * size + index * size * 1.3),
                    line, fontsize=size, fontname="wmfont",
                    color=(1, 1, 1) if outlined else color, fill=color,
                    render_mode=2 if outlined else 0,
                    border_width=0.015,
                )
        raw = page.get_pixmap(matrix=pdf.Matrix(2, 2), alpha=True).tobytes("png")
    image = Image.open(io.BytesIO(raw)).convert("RGBA")
    image = image.rotate(style["angle"], resample=Image.Resampling.BICUBIC, expand=True)
    return image, 2.0, style["opacity"]


def build(source, output, text, font, style, logo):
    from PIL import Image
    source, output = Path(source), Path(output)
    soup = parse_source(source)
    # A relative base keeps neighboring CSS, images and script imports at their
    # original locations without copying an entire website into the output.
    original_base = soup.head.find("base", href=True)
    prefix = quote(os.path.relpath(source.parent, output.parent).replace("\\", "/"), safe="/:")
    if original_base:
        from urllib.parse import urljoin
        original_base["href"] = urljoin(source.as_uri(), original_base["href"])
    else:
        base = soup.new_tag("base", href=prefix.rstrip("/") + "/")
        soup.head.insert(0, base)
        self_link = quote(os.path.relpath(output, source.parent).replace("\\", "/"), safe="/:")
        for element in soup.find_all(True):
            for attribute in ("href", "xlink:href"):
                value = element.get(attribute)
                if isinstance(value, str) and value.startswith("#"):
                    element[attribute] = self_link + value
    charset = soup.head.find("meta", charset=True)
    if charset:
        charset["charset"] = "utf-8"
    else:
        soup.head.insert(0, soup.new_tag("meta", charset="utf-8"))
    for meta in soup.head.find_all("meta"):
        if str(meta.get("http-equiv", "")).lower() == "content-type":
            meta["content"] = "text/html; charset=utf-8"
    image, scale_reference, opacity = graphic(text, font, style, logo)
    if style["mode"] == "tile":
        padding = max(8, round((scale_reference if logo else 2) * 32 * style["spacing"]))
        if logo:
            padding = max(8, round(scale_reference * 0.2 * style["spacing"]))
        padded = Image.new("RGBA", (image.width + padding * 2, image.height + padding * 2))
        padded.paste(image, (padding, padding))
        image = padded
    data = io.BytesIO()
    image.save(data, format="PNG")
    encoded = base64.b64encode(data.getvalue()).decode("ascii")
    if logo:
        requested_width = style["image_width"] * image.width / scale_reference
        ratio = image.width / image.height
        margin = style["margin"] * 4 / 3
        size = (f"min({requested_width:.5f}vw, calc(100vw - {2 * margin:.5f}px), "
                f"calc({100 * ratio:.5f}vh - {2 * margin * ratio:.5f}px)) auto")
    else:
        width = image.width / 2
        size = f"min({width:.5f}px, 96vw) auto"
        margin = 0
    position = style["position"] if logo else "center"
    positions = {
        "top-left": f"left {margin}px top {margin}px",
        "top-center": f"center top {margin}px",
        "top-right": f"right {margin}px top {margin}px",
        "center-left": f"left {margin}px center", "center": "center",
        "center-right": f"right {margin}px center",
        "bottom-left": f"left {margin}px bottom {margin}px",
        "bottom-center": f"center bottom {margin}px",
        "bottom-right": f"right {margin}px bottom {margin}px",
    }
    repeat = "repeat" if style["mode"] == "tile" else "no-repeat"
    identity = "watermark-gen-" + uuid4().hex
    css = f"""
html[data-watermark-gen-root="{identity}"]::before {{
  all: initial !important;
  content: "" !important;
  display: var(--watermark-gen-display, block) !important;
  position: fixed !important;
  inset: 0 !important;
  width: auto !important;
  height: auto !important;
  margin: 0 !important;
  padding: 0 !important;
  border: 0 !important;
  z-index: 2147483647 !important;
  pointer-events: none !important;
  user-select: none !important;
  background-image: url("data:image/png;base64,{encoded}") !important;
  background-repeat: {repeat} !important;
  background-size: {size} !important;
  background-position: {positions[position]} !important;
  opacity: {opacity} !important;
  mix-blend-mode: normal !important;
  -webkit-print-color-adjust: exact !important;
  print-color-adjust: exact !important;
}}
@media print {{
  html[data-watermark-gen-root="{identity}"]::before {{
    display: var(--watermark-gen-display, block) !important;
    position: fixed !important;
    -webkit-print-color-adjust: exact !important;
    print-color-adjust: exact !important;
  }}
}}
"""
    if not logo and style["color"] == "auto":
        # Print engines omit backdrop filters. Keep ordinary, outlined artwork
        # for print and older browsers; only screen mode uses local inversion.
        css += f"""
@supports (backdrop-filter: invert(1)) and (mask-mode: alpha) {{
  @media screen {{
    html[data-watermark-gen-root="{identity}"]::before {{
      background-image: none !important;
      background-color: rgba(0, 0, 0, 0.001) !important;
      mask-image: url("data:image/png;base64,{encoded}") !important;
      mask-mode: alpha !important;
      mask-repeat: {repeat} !important;
      mask-size: {size} !important;
      mask-position: {positions[position]} !important;
      backdrop-filter: invert(1) !important;
    }}
  }}
}}
"""
    style_tag = soup.new_tag("style", attrs={"data-watermark-gen": "style"})
    style_tag.string = css
    soup.head.append(style_tag)
    # Put the decorative box before content: a trailing box can activate a
    # forced break after the final section and create an empty printed page.
    soup.html["data-watermark-gen-root"] = identity
    return soup.encode("utf-8")


def browser_executable():
    configured = os.getenv("WATERMARK_BROWSER")
    if configured:
        if not Path(configured).is_file():
            raise ValueError("WATERMARK_BROWSER does not point to a browser executable.")
        return configured
    candidates = [
        Path(os.getenv("PROGRAMFILES(X86)", "C:/Program Files (x86)")) / "Microsoft/Edge/Application/msedge.exe",
        Path(os.getenv("PROGRAMFILES", "C:/Program Files")) / "Google/Chrome/Application/chrome.exe",
        Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
        Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"),
    ]
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    for name in ("chromium", "chromium-browser", "google-chrome", "msedge"):
        candidate = shutil.which(name)
        if candidate:
            return candidate
    return None


def render_preview(output, directory):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise ValueError("HTML previews require playwright and a local Chromium/Edge/Chrome browser.")
    import pymupdf as pdf
    previews = []
    printed = directory / "preview-print.pdf"
    with sync_playwright() as runtime:
        browser = runtime.chromium.launch(headless=True, executable_path=browser_executable())
        try:
            context = browser.new_context(offline=True, service_workers="block",
                                          accept_downloads=False)
            page = context.new_page()
            for label, width, height in (("desktop", 1366, 900), ("mobile", 390, 844)):
                page.set_viewport_size({"width": width, "height": height})
                page.goto(output.as_uri(), wait_until="load", timeout=20000)
                page.evaluate("document.fonts.ready")
                for section in ("top", "bottom"):
                    page.evaluate("window.scrollTo(0, 0)" if section == "top"
                                  else "window.scrollTo(0, document.documentElement.scrollHeight)")
                    image = directory / f"{label}-{section}.png"
                    page.screenshot(path=str(image), animations="disabled")
                    previews.append({"image": str(image), "viewport": label, "section": section})
            page.set_viewport_size({"width": 1366, "height": 900})
            page.emulate_media(media="print")
            page.pdf(path=str(printed), format="A4", print_background=False,
                     prefer_css_page_size=True)
        finally:
            browser.close()
    with pdf.open(str(printed)) as document:
        for index in sorted({0, len(document) - 1}):
            image = directory / f"print-page-{index + 1}.png"
            document[index].get_pixmap(matrix=pdf.Matrix(1, 1)).save(str(image))
            previews.append({"image": str(image), "viewport": "print", "page": index + 1})
    return previews, str(printed)
