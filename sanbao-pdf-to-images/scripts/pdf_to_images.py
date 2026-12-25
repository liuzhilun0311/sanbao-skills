#!/usr/bin/env python3
"""Render PDFs to numbered images, with optional text watermarks."""

import argparse
from collections import deque
from concurrent.futures import ThreadPoolExecutor, as_completed
import glob
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time


PRINT_LOCK = threading.Lock()


def log(message):
    with PRINT_LOCK:
        print(message, flush=True)


def run_options():
    if os.name == "nt":
        return {"creationflags": subprocess.CREATE_NO_WINDOW}
    return {}


def find_tool(name, directory):
    if directory:
        candidate = Path(directory) / (name + (".exe" if os.name == "nt" else ""))
        if candidate.is_file():
            return str(candidate.resolve())
    else:
        candidate = shutil.which(name)
        if candidate:
            return candidate
    raise ValueError(
        f"Cannot find {name}. Install Poppler or use --poppler-bin DIRECTORY."
    )


def discover(inputs, recursive):
    found = {}
    for value in inputs:
        expanded = os.path.expanduser(value)
        literal = Path(expanded)
        if literal.exists():
            matches = [literal]
        else:
            matches = [Path(p) for p in glob.glob(expanded, recursive=recursive)]
        if not matches:
            raise ValueError(f"Input does not exist or matched no files: {value}")
        for match in matches:
            if match.is_dir():
                entries = match.rglob("*") if recursive else match.iterdir()
                candidates = (
                    p for p in entries if p.is_file() and p.suffix.lower() == ".pdf"
                )
            elif match.is_file() and match.suffix.lower() == ".pdf":
                candidates = [match]
            else:
                raise ValueError(f"Not a PDF file or directory: {match}")
            for candidate in candidates:
                resolved = candidate.resolve()
                found[os.path.normcase(str(resolved))] = resolved
    if not found:
        raise ValueError("No PDF files found.")
    return sorted(found.values(), key=lambda p: str(p).casefold())


def plan_outputs(pdfs, output):
    base = Path(output).expanduser().resolve() if output else None
    plans = []
    used = {}
    for pdf in pdfs:
        destination = (
            (base if len(pdfs) == 1 else base / pdf.stem)
            if base else pdf.with_suffix("")
        )
        destination = destination.resolve()
        key = os.path.normcase(str(destination))
        if key in used:
            raise ValueError(
                f"Output collision: {used[key]} and {pdf} -> {destination}. "
                "Run these PDFs separately with different --output directories."
            )
        used[key] = pdf
        plans.append((pdf, destination))
    # A destination must never be an input PDF or a child of an input file.
    for _, destination in plans:
        for pdf in pdfs:
            if destination == pdf or pdf in destination.parents:
                raise ValueError(f"Output conflicts with input PDF: {destination}")
    return plans


def page_count(pdfinfo, pdf):
    result = subprocess.run(
        [pdfinfo, str(pdf)], capture_output=True, text=True,
        encoding="utf-8", errors="replace", **run_options(),
    )
    if result.returncode:
        raise ValueError(result.stderr.strip() or "pdfinfo failed.")
    match = re.search(r"^Pages:\s+(\d+)\s*$", result.stdout, re.MULTILINE)
    if not match or int(match.group(1)) < 1:
        raise ValueError("Could not read a positive page count.")
    return int(match.group(1))


def ranges(numbers):
    if not numbers:
        return
    start = previous = numbers[0]
    for number in numbers[1:]:
        if number != previous + 1:
            yield start, previous
            start = number
        previous = number
    yield start, previous


def render_range(pdftoppm, pdf, prefix, first, last, args, dpi, pixels=None):
    command = [
        pdftoppm, "-r", str(dpi), "-f", str(first), "-l", str(last), "-cropbox",
        "-progress", "-png" if args.format == "png" else "-jpeg",
    ]
    if pixels:
        # Poppler versions differ in UserUnit support; set the planned size explicitly.
        command += [
            "-scale-dimension-before-rotation",
            "-scale-to-x", str(pixels[0]), "-scale-to-y", str(pixels[1]),
        ]
    if args.format == "jpg":
        command += ["-jpegopt", "quality=92"]
    command += [str(pdf), str(prefix)]
    errors = deque(maxlen=12)
    with subprocess.Popen(
        command, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
        text=True, encoding="utf-8", errors="replace", **run_options(),
    ) as process:
        for line in process.stderr:
            progress = re.match(r"^(\d+)\s+(\d+)\s+", line)
            if progress:
                page = int(progress.group(1))
                if page == first or page == last or page % 20 == 0:
                    log(f"[PAGE] {pdf.name}: {page}/{progress.group(2)}")
            elif line.strip():
                errors.append(line.strip())
        if process.wait():
            raise ValueError("\n".join(errors) or "pdftoppm failed.")
    for warning in errors:
        log(f"[WARN] {pdf.name}: {warning}")


def convert(pdf, destination, pdfinfo, pdftoppm, args, watermark=None):
    from PIL import Image
    from quality import QualityDocument, REPORT_SCHEMA

    count = page_count(pdfinfo, pdf)
    extension = args.format
    targets = {n: destination / f"{n}.{extension}" for n in range(1, count + 1)}
    existing = [n for n, path in targets.items() if path.exists()]
    if existing and args.existing == "error":
        raise ValueError(
            f"Target already exists: {targets[existing[0]]}. "
            "Use --existing skip or --existing overwrite intentionally."
        )
    for number in existing:
        path = targets[number]
        if not path.is_file():
            raise ValueError(f"Target is not a file: {path}")
        if args.existing == "skip" and path.stat().st_size == 0:
            raise ValueError(f"Cannot reuse empty image: {path}")
    skipped = set(existing) if args.existing == "skip" else set()
    missing = [n for n in targets if n not in skipped]
    report_path = destination / "quality-report.json"
    if report_path.exists():
        if args.existing == "error":
            raise ValueError(f"Target already exists: {report_path}")
        try:
            previous = json.loads(report_path.read_text(encoding="utf-8"))
            owned = (
                previous.get("schema") == REPORT_SCHEMA
                and previous.get("source_pdf") == str(pdf.resolve())
            )
        except (ValueError, OSError, AttributeError):
            owned = False
        if not owned:
            raise ValueError(f"Refusing to replace an unrelated quality report: {report_path}")
    quality = QualityDocument(pdf, args.dpi, args.max_megapixels)
    if len(quality.pages) != count:
        raise ValueError("PDF page count differs between analysis and rendering.")
    destination.mkdir(parents=True, exist_ok=True)
    log(f"[START] {pdf} -> {destination} ({count} pages)")
    with tempfile.TemporaryDirectory(prefix=".pdf-to-images-", dir=destination) as temp:
        staging = Path(temp)
        for number in missing:
            if quality.pages[number]["strategy"] == "native":
                path = staging / f"page-{number:0{len(str(count))}d}.{extension}"
                try:
                    quality.export_native(number, path)
                except Exception as exc:
                    path.unlink(missing_ok=True)
                    quality.fallback(number, exc)
                    log(f"[WARN] {pdf.name}, page {number}: native export failed; rendering complete page.")
        render_numbers = [n for n in missing if quality.pages[n]["strategy"] == "render"]
        groups = []
        for number in render_numbers:
            plan = quality.pages[number]
            dpi = plan["selected_dpi"]
            pixels = tuple(plan["output_pixels"]) if plan["_user_unit"] != 1 else None
            if groups and number == groups[-1][1] + 1 and (dpi, pixels) == groups[-1][2:]:
                groups[-1] = (groups[-1][0], number, dpi, pixels)
            else:
                groups.append((number, number, dpi, pixels))
        for first, last, dpi, pixels in groups:
            render_range(pdftoppm, pdf, staging / "page", first, last, args, dpi, pixels)
        rendered = {}
        for path in staging.iterdir():
            match = re.fullmatch(rf"page-(\d+)\.{extension}", path.name)
            if not match or not path.is_file() or path.stat().st_size == 0:
                raise ValueError(f"Unexpected or empty render output: {path}")
            number = int(match.group(1))
            if number in rendered:
                raise ValueError(f"Duplicate rendered page: {number}")
            rendered[number] = path
        if set(rendered) != set(missing):
            raise ValueError("Rendered page numbers do not match the expected PDF pages.")
        if watermark:
            for number in missing:
                watermark.apply(rendered[number])
            log(f"[WATERMARK] {pdf.name}: {len(missing)} pages, position={watermark.position}")
        actual_sizes = {}
        for number in missing:
            with Image.open(rendered[number]) as image:
                size = list(image.size)
                image.verify()
            planned = quality.pages[number]["output_pixels"]
            if any(abs(actual - wanted) > 1 for actual, wanted in zip(size, planned)):
                raise ValueError(
                    f"Page {number}: rendered pixel dimensions {size} "
                    f"do not match the quality plan {planned}."
                )
            actual_sizes[number] = size
            plan = quality.pages[number]
            log(
                f"[QUALITY] {pdf.name}, page {number}: {plan['strategy']} "
                f"{size[0]}x{size[1]}, dpi={plan['selected_dpi'] or 'native'}"
            )
        staged_report = staging / "quality-report.json"
        staged_report.write_text(
            json.dumps(quality.report(skipped, actual_sizes, extension, watermark),
                       ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        for number in missing:
            if args.existing == "overwrite":
                os.replace(rendered[number], targets[number])
            else:
                # Exclusive creation also protects against a concurrent export.
                created = False
                try:
                    with targets[number].open("xb") as output:
                        created = True
                        with rendered[number].open("rb") as source:
                            shutil.copyfileobj(source, output, 1024 * 1024)
                except BaseException:
                    if created:
                        targets[number].unlink(missing_ok=True)
                    raise
        if report_path.exists():
            os.replace(staged_report, report_path)
        else:
            with report_path.open("xb") as output:
                output.write(staged_report.read_bytes())
    extra = [
        p.name for p in destination.iterdir()
        if p.is_file() and p.stem.isdecimal()
        and p.suffix.lower() == f".{extension}" and int(p.stem) > count
    ]
    if extra:
        log(f"[WARN] Extra old numbered images preserved in {destination}: {len(extra)}")
    log(f"[OK] {pdf.name}: written={len(missing)}, reused={len(skipped)} -> {destination}")
    return len(missing), len(skipped)


def dpi_value(value):
    if value.lower() == "auto":
        return "auto"
    return positive_integer(value)


def positive_float(value):
    number = float(value)
    if not math.isfinite(number) or number <= 0:
        raise argparse.ArgumentTypeError("Must be a finite positive number.")
    return number


def positive_integer(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("Must be a positive integer.")
    return number


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", nargs="+", help="PDF files, directories or glob patterns.")
    parser.add_argument("-o", "--output", help="Exact folder for one PDF; parent folder for multiple PDFs.")
    parser.add_argument("--recursive", action="store_true", help="Include PDFs in subdirectories.")
    parser.add_argument("--format", choices=("png", "jpg"), default="png")
    parser.add_argument("--dpi", type=dpi_value, default="auto", help="auto (default) preserves full-page images; otherwise a positive render DPI.")
    parser.add_argument("--max-megapixels", type=positive_float, default=80, help="Per-page pixel limit; exceedance fails instead of silently reducing quality.")
    parser.add_argument("--workers", type=positive_integer, default=min(4, os.cpu_count() or 1))
    parser.add_argument("--existing", choices=("error", "skip", "overwrite"), default="error")
    parser.add_argument("--poppler-bin", default=os.environ.get("PDF_TO_IMAGES_POPPLER"))
    parser.add_argument("--watermark", help="Optional text watermark; omitted means no watermark.")
    parser.add_argument(
        "--watermark-position", default="tile",
        choices=("bottom-right", "diagonal", "tile"),
        help="B: bottom-right, C: diagonal, D: 3 faint marks (default); preserves image dimensions.",
    )
    parser.add_argument("--watermark-opacity", type=float, help="Opacity in (0, 1]; defaults depend on position.")
    parser.add_argument("--watermark-color", default="#666666", help="RGB color, e.g. #666666.")
    parser.add_argument("--watermark-font", help="TTF/OTF/TTC font path; auto-detects a CJK font on Windows.")
    parser.add_argument("--watermark-font-size", type=positive_integer, help="Font size in pixels; automatically fits the page.")
    parser.add_argument("--watermark-angle", type=float, default=30, help="Rotation for diagonal/tile, from -90 to 90.")
    args = parser.parse_args(argv)
    started = time.monotonic()
    try:
        try:
            import quality  # Check analysis dependencies before creating outputs.
        except ImportError as exc:
            raise ValueError(
                "Quality analysis requires pypdf and Pillow. "
                "Install them with: python -m pip install pypdf Pillow"
            ) from exc
        watermark = None
        if args.watermark is not None:
            if args.existing == "skip":
                raise ValueError(
                    "--watermark cannot be combined with --existing skip: "
                    "existing images may have a different watermark. "
                    "Use a new output directory or --existing overwrite."
                )
            try:
                from watermark import TextWatermark
            except ImportError as exc:
                raise ValueError(
                    "Watermarking requires Pillow. Install it with: python -m pip install Pillow"
                ) from exc
            watermark = TextWatermark(
                args.watermark, position=args.watermark_position,
                opacity=args.watermark_opacity, color=args.watermark_color,
                font=args.watermark_font, font_size=args.watermark_font_size,
                angle=args.watermark_angle,
            )
        pdfinfo = find_tool("pdfinfo", args.poppler_bin)
        pdftoppm = find_tool("pdftoppm", args.poppler_bin)
        plans = plan_outputs(discover(args.inputs, args.recursive), args.output)
    except (ValueError, OSError) as exc:
        log(f"[ERROR] {exc}")
        return 2
    failures = written = reused = 0
    with ThreadPoolExecutor(max_workers=min(args.workers, len(plans))) as pool:
        futures = {
            pool.submit(convert, pdf, destination, pdfinfo, pdftoppm, args, watermark): pdf
            for pdf, destination in plans
        }
        for future in as_completed(futures):
            try:
                new_count, skip_count = future.result()
                written += new_count
                reused += skip_count
            except Exception as exc:
                failures += 1
                log(f"[FAIL] {futures[future]}: {exc}")
    log(
        f"[SUMMARY] PDFs={len(plans)}, succeeded={len(plans) - failures}, "
        f"failed={failures}, written={written}, reused={reused}, "
        f"seconds={time.monotonic() - started:.2f}"
    )
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
