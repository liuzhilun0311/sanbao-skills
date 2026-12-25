"""Conservative PDF quality planning and lossless full-page image export."""

import math
from pathlib import Path

from PIL import Image
from pypdf import PdfReader
from pypdf.generic import ContentStream


REPORT_SCHEMA = "pdf-to-images-quality-v1"
IDENTITY = (1, 0, 0, 1, 0, 0)
PAINT = {b"S", b"s", b"f", b"F", b"f*", b"B", b"B*", b"b", b"b*", b"sh"}
TEXT = {b"Tj", b"TJ", b"'", b'"'}


def resolve(value):
    return value.get_object() if hasattr(value, "get_object") else value


def multiply(left, right):
    a, b, c, d, e, f = left
    g, h, i, j, k, l = map(float, right)
    return (
        a * g + c * h, b * g + d * h, a * i + c * j, b * i + d * j,
        a * k + c * l + e, b * k + d * l + f,
    )


def bounds(matrix):
    a, b, c, d, e, f = matrix
    points = ((e, f), (a + e, b + f), (c + e, d + f), (a + c + e, b + d + f))
    return (
        min(p[0] for p in points), min(p[1] for p in points),
        max(p[0] for p in points), max(p[1] for p in points),
    )


def image_dpi(matrix, width, height, user_unit):
    # The smallest singular value covers rotated, skewed and anisotropic images.
    a, b, c, d = (
        matrix[0] / width, matrix[1] / width,
        matrix[2] / height, matrix[3] / height,
    )
    determinant = abs(a * d - b * c)
    if determinant < 1e-20:
        return None
    trace = a * a + b * b + c * c + d * d
    largest = math.sqrt((trace + math.sqrt(max(0, trace * trace - 4 * determinant**2))) / 2)
    return 72 * largest / (determinant * user_unit)


class QualityDocument:
    def __init__(self, path, dpi="auto", max_megapixels=80):
        self.path = Path(path)
        self.reader = PdfReader(self.path)
        self.dpi = dpi
        self.max_megapixels = max_megapixels
        self.pages = {}
        self.native_names = {}
        for number, page in enumerate(self.reader.pages, 1):
            self.pages[number] = self.analyze(page, number)

    def collect(self, page, box, user_unit):
        images = []
        features = {"text": False, "vector": False}

        def add_image(name, width, height, matrix, ignore_bounds=False):
            if width <= 0 or height <= 0:
                raise ValueError("Invalid embedded image dimensions.")
            rectangle = bounds(matrix)
            if not ignore_bounds and (
                rectangle[2] <= box[0] or rectangle[0] >= box[2]
                or rectangle[3] <= box[1] or rectangle[1] >= box[3]
            ):
                return
            density = image_dpi(matrix, width, height, user_unit)
            if density is None:
                return
            if not math.isfinite(density):
                raise ValueError("Invalid embedded image transformation.")
            images.append({
                "name": str(name), "pixels": [width, height],
                "effective_dpi": round(density, 4),
            })

        def walk(stream, resources, matrix=IDENTITY, depth=0, ignore_bounds=False):
            if depth > 24:
                raise ValueError("Nested PDF graphics exceed the analysis depth limit.")
            resources = resolve(resources) or {}
            operations = ContentStream(stream, self.reader).operations if stream is not None else []
            stack = []
            for values, operator in operations:
                if operator == b"q":
                    stack.append(matrix)
                elif operator == b"Q":
                    if not stack:
                        raise ValueError("Unbalanced PDF graphics state.")
                    matrix = stack.pop()
                elif operator == b"cm":
                    matrix = multiply(matrix, values)
                elif operator in TEXT:
                    features["text"] = True
                elif operator in PAINT:
                    features["vector"] = True
                elif operator == b"Do":
                    objects = resolve(resources.get("/XObject", {}))
                    image = resolve(objects[values[0]])
                    if image.get("/Subtype") == "/Image":
                        add_image(
                            values[0], int(image["/Width"]), int(image["/Height"]),
                            matrix, ignore_bounds,
                        )
                        for key in ("/SMask", "/Mask"):
                            mask = resolve(image.get(key))
                            if hasattr(mask, "get") and "/Width" in mask and "/Height" in mask:
                                add_image(
                                    f"{values[0]}{key}", int(mask["/Width"]),
                                    int(mask["/Height"]), matrix, ignore_bounds,
                                )
                    elif image.get("/Subtype") == "/Form":
                        walk(
                            image, image.get("/Resources", resources),
                            multiply(matrix, image.get("/Matrix", IDENTITY)),
                            depth + 1, ignore_bounds,
                        )
                    else:
                        raise ValueError("Unsupported painted PDF XObject.")
                elif operator == b"INLINE IMAGE":
                    settings = values["settings"]
                    add_image(
                        "inline", int(settings.get("/W", settings.get("/Width", 0))),
                        int(settings.get("/H", settings.get("/Height", 0))),
                        matrix, ignore_bounds,
                    )
                elif operator in (b"scn", b"SCN") and values:
                    patterns = resolve(resources.get("/Pattern", {}))
                    name = values[-1]
                    if str(name) in patterns:
                        pattern = resolve(patterns[name])
                        if pattern.get("/PatternType") == 1:
                            walk(
                                pattern, pattern.get("/Resources", resources),
                                multiply(matrix, pattern.get("/Matrix", IDENTITY)),
                                depth + 1, True,
                            )
            if stack:
                raise ValueError("Unbalanced PDF graphics state.")

        walk(page.get_contents(), page.get("/Resources", {}))
        # Annotation appearances have their own coordinate system and resources.
        for reference in resolve(page.get("/Annots", [])):
            annotation = resolve(reference)
            appearance = resolve(annotation.get("/AP", {}))
            normal = resolve(appearance.get("/N"))
            if normal is None:
                continue
            if hasattr(normal, "get_data"):
                appearances = [normal]
            else:
                state = annotation.get("/AS")
                appearances = (
                    [resolve(normal[state])] if state in normal
                    else [resolve(item) for item in normal.values()]
                )
            for stream in appearances:
                rectangle = list(map(float, annotation["/Rect"]))
                form_matrix = stream.get("/Matrix", IDENTITY)
                x0, y0, x1, y1 = map(float, stream["/BBox"])
                transformed = bounds(multiply(
                    tuple(map(float, form_matrix)), (x1 - x0, 0, 0, y1 - y0, x0, y0),
                ))
                aw, ah = transformed[2] - transformed[0], transformed[3] - transformed[1]
                if aw <= 0 or ah <= 0:
                    continue
                sx, sy = (rectangle[2] - rectangle[0]) / aw, (rectangle[3] - rectangle[1]) / ah
                placement = (
                    sx, 0, 0, sy, rectangle[0] - transformed[0] * sx,
                    rectangle[1] - transformed[1] * sy,
                )
                walk(
                    stream, stream.get("/Resources", {}),
                    multiply(placement, form_matrix),
                )
        return images, features

    def native_candidate(self, page, box):
        if (
            int(page.get("/Rotate", 0)) % 360
            or float(page.get("/UserUnit", 1)) != 1
            or resolve(page.get("/Annots", []))
            or "/Group" in page or "/OC" in page
            or "/OCProperties" in self.reader.trailer["/Root"]
            or tuple(map(float, page.mediabox)) != box
        ):
            return None
        resources = resolve(page.get("/Resources", {}))
        matrix, stack, candidate = IDENTITY, [], None
        content = page.get_contents()
        for values, operator in content.operations if content is not None else []:
            if operator == b"q":
                stack.append(matrix)
            elif operator == b"Q":
                if not stack:
                    return None
                matrix = stack.pop()
            elif operator == b"cm":
                matrix = multiply(matrix, values)
            elif operator == b"gs":
                states = resolve(resources.get("/ExtGState", {}))
                state = resolve(states[values[0]])
                harmless = {
                    "/Type": "/ExtGState", "/BM": "/Normal",
                    "/ca": 1, "/CA": 1, "/SMask": "/None",
                }
                if any(key not in harmless or value != harmless[key] for key, value in state.items()):
                    return None
            elif operator == b"Do" and candidate is None:
                objects = resolve(resources.get("/XObject", {}))
                image = resolve(objects[values[0]])
                if (
                    image.get("/Subtype") != "/Image"
                    or image.get("/ColorSpace") not in ("/DeviceRGB", "/DeviceGray")
                    or image.get("/BitsPerComponent") != 8
                    or any(key in image for key in (
                        "/SMask", "/Mask", "/ImageMask", "/Decode", "/OC",
                        "/Alternates", "/Matte", "/SMaskInData", "/DecodeParms",
                    ))
                ):
                    return None
                a, b, c, d, e, f = matrix
                if a <= 0 or d <= 0 or abs(b) > 1e-8 or abs(c) > 1e-8:
                    return None
                if max(abs(left - right) for left, right in zip(bounds(matrix), box)) > 0.01:
                    return None
                ratio = (a / int(image["/Width"])) / (d / int(image["/Height"]))
                if abs(ratio - 1) > 0.001:
                    return None
                candidate = str(values[0])
            else:
                return None
        return candidate if not stack else None

    def analyze(self, page, number):
        media = tuple(map(float, page.mediabox))
        crop = tuple(map(float, page.cropbox))
        box = (
            max(media[0], crop[0]), max(media[1], crop[1]),
            min(media[2], crop[2]), min(media[3], crop[3]),
        )
        unit = float(page.get("/UserUnit", 1))
        if unit <= 0 or box[2] <= box[0] or box[3] <= box[1]:
            raise ValueError(f"Page {number}: invalid visible page size.")
        analysis_warning = None
        try:
            images, features = self.collect(page, box, unit)
        except Exception as exc:
            if self.dpi == "auto":
                raise ValueError(
                    f"Page {number}: could not reliably analyze source resolution: {exc}. "
                    "Choose an explicit --dpi to render without automatic analysis."
                ) from exc
            images, features = [], {"text": False, "vector": False}
            analysis_warning = "source_analysis_incomplete_manual_dpi_used"
        required = max((image["effective_dpi"] for image in images), default=0)
        render_dpi = (
            math.ceil(max(300, required) - 1e-6) if self.dpi == "auto" else self.dpi
        )
        name = self.native_candidate(page, box) if self.dpi == "auto" else None
        width, height = (box[2] - box[0]) * unit, (box[3] - box[1]) * unit
        if int(page.get("/Rotate", 0)) % 180:
            width, height = height, width
        warnings = [analysis_warning] if analysis_warning else []
        if images and required < 150:
            warnings.append("low_resolution_source")
        if self.dpi != "auto" and required > render_dpi + 1:
            warnings.append("manual_dpi_downsamples_source")
        if name:
            image = resolve(resolve(page["/Resources"]["/XObject"])[name])
            pixels = [int(image["/Width"]), int(image["/Height"])]
            self.native_names[number] = name
        else:
            pixels = [math.ceil(width * render_dpi / 72), math.ceil(height * render_dpi / 72)]
        plan = {
            "page": number, "strategy": "native" if name else "render",
            "content_type": "mixed" if images and (features["text"] or features["vector"])
            else ("raster" if images else "vector_or_blank"),
            "page_points": [round(width, 5), round(height, 5)],
            "source_images": images,
            "selected_dpi": None if name else render_dpi,
            "output_pixels": pixels, "warnings": warnings,
            "reason": "single_opaque_full_page_image_preserve_pixels" if name
            else ("explicit_dpi" if self.dpi != "auto" else "render_complete_visible_page"),
            "_render_dpi": render_dpi,
            "_user_unit": unit,
        }
        self.check_pixels(plan)
        return plan

    def check_pixels(self, plan):
        pixels = math.prod(plan["output_pixels"])
        if pixels > self.max_megapixels * 1_000_000:
            raise ValueError(
                f"Page {plan['page']}: pixel limit exceeded "
                f"({pixels / 1_000_000:.2f} MP > {self.max_megapixels:g} MP). "
                "No automatic downsampling was applied. Increase --max-megapixels "
                "or explicitly choose --dpi."
            )

    def export_native(self, number, path):
        plan = self.pages[number]
        image_file = self.reader.pages[number - 1].images[self.native_names[number]]
        with image_file.image as image:
            image.load()
            if list(image.size) != plan["output_pixels"] or image.mode not in ("RGB", "L"):
                raise ValueError("Decoded native image did not match its PDF metadata.")
            if Path(path).suffix == ".jpg" and image_file.data.startswith(b"\xff\xd8"):
                Path(path).write_bytes(image_file.data)
            else:
                width, height = plan["page_points"]
                density = (image.width * 72 / width, image.height * 72 / height)
                options = {"dpi": density}
                if Path(path).suffix == ".jpg":
                    options.update(quality=92, subsampling=0)
                image.save(path, **options)

    def fallback(self, number, error):
        plan = self.pages[number]
        dpi = plan["_render_dpi"]
        plan.update(
            strategy="render", selected_dpi=dpi,
            output_pixels=[math.ceil(side * dpi / 72) for side in plan["page_points"]],
            reason=f"native_decode_fallback: {error}",
        )
        plan["warnings"].append("native_export_failed_complete_page_rendered")
        self.check_pixels(plan)

    def report(self, skipped, actual_sizes, image_format, watermark):
        records = []
        for number, original in self.pages.items():
            record = {key: value for key, value in original.items() if not key.startswith("_")}
            record["warnings"] = list(original["warnings"])
            if number in skipped:
                record.update(
                    strategy="reused_unverified", selected_dpi=None,
                    output_pixels=None, reason="existing_nonempty_file_not_revalidated",
                )
                record["warnings"].append("existing_image_quality_not_verified")
            else:
                record["output_pixels"] = actual_sizes[number]
            if image_format == "jpg":
                record["warnings"].append("jpeg_is_lossy")
            records.append(record)
        return {
            "schema": REPORT_SCHEMA, "source_pdf": str(self.path.resolve()),
            "mode": "auto" if self.dpi == "auto" else "manual",
            "format": image_format,
            "watermark": None if watermark is None else {
                "text": watermark.text, "position": watermark.position,
                "opacity": watermark.opacity, "angle": watermark.angle,
            },
            "pages": records,
        }
