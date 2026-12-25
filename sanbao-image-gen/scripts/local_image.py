"""Local cutout, resize/super-resolution, and configured face-swap execution."""

import argparse
import hashlib
import importlib.util
import json
import math
import os
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageOps

MAX_PIXELS = 40_000_000
Image.MAX_IMAGE_PIXELS = MAX_PIXELS


def read_json(path):
    if not path:
        return {}
    with Path(path).expanduser().open(encoding="utf-8-sig") as handle:
        value = json.load(handle)
    if not isinstance(value, dict):
        raise ValueError("Config must be a JSON object")
    return value


def save_json(path, value):
    with path.open("x", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)


def absolute_file(value, name):
    path = Path(value).expanduser()
    if not value or not path.is_absolute() or not path.is_file():
        raise ValueError(f"{name} must be an existing absolute file path")
    return path.resolve()


def open_image(path):
    with Image.open(path) as image:
        if image.format not in {"PNG", "JPEG", "WEBP"} or getattr(image, "n_frames", 1) != 1:
            raise ValueError("Only single-frame PNG, JPEG, and WebP are supported")
        if image.width * image.height > MAX_PIXELS:
            raise ValueError("Image exceeds the 40-million-pixel limit")
        return ImageOps.exif_transpose(image).convert("RGBA")


def external_workspace(value):
    path = Path(value).expanduser().resolve()
    codex_skills = Path(os.environ.get("CODEX_HOME", str(Path.home() / ".codex"))) / "skills"
    roots = [codex_skills.resolve(), (Path.home() / ".agents/skills").resolve(),
             Path(__file__).resolve().parents[2]]
    if any(path == root or path.is_relative_to(root) for root in roots):
        raise ValueError("Outputs must be outside skill directories and the reference library")
    for parent in (path, *path.parents):
        if (parent / "README.md").is_file() and (parent / "categories").is_dir() and (parent / "image-generation").is_dir():
            raise ValueError("Outputs cannot be inside an awesome-genmedia checkout")
    if path.exists():
        raise ValueError("Use a new workspace; existing directories are never overwritten")
    return path


def rect_arg(value):
    try:
        x, y, w, h = (int(part) for part in value.split(","))
        if min(x, y) < 0 or min(w, h) < 1:
            raise ValueError()
        return x, y, w, h
    except ValueError as error:
        raise argparse.ArgumentTypeError("Expected x,y,width,height with positive dimensions") from error


def check_backend(args, config):
    if args.operation == "remove-background":
        if args.mask:
            absolute_file(args.mask, "mask")
            return {"backend": "supplied-mask", "ready": True}
        missing = [name for name in ("rembg", "onnxruntime") if importlib.util.find_spec(name) is None]
        model = config.get("model_file", "")
        if missing:
            raise ValueError("Missing local packages: " + ", ".join(missing) + "; use an isolated Python environment")
        absolute_file(model, "config.model_file (U2Net/U2NetP ONNX)")
        return {"backend": "rembg-u2net-custom", "ready": True, "inference_validated": False}
    if args.operation == "upscale":
        if not math.isfinite(args.scale) or args.scale <= 1:
            raise ValueError("Scale must be a finite number greater than one")
        if args.backend == "lanczos":
            return {"backend": "lanczos", "ready": True, "dedicated_super_resolution": False}
        absolute_file(config.get("executable", ""), "config.executable")
        models = Path(config.get("models_dir", "")).expanduser()
        if not models.is_absolute() or not models.is_dir():
            raise ValueError("config.models_dir must be an existing absolute directory")
        model = config.get("model_name", "realesrgan-x4plus")
        if model not in {"realesrgan-x4plus", "realesrgan-x4plus-anime", "realesrnet-x4plus"}:
            raise ValueError("This adapter supports the x4plus family only")
        for extension in ("param", "bin"):
            absolute_file(str(models / f"{model}.{extension}"), f"model {extension}")
        if args.scale != 4:
            raise ValueError("This NCNN adapter requires --scale 4; it never silently changes scale")
        return {"backend": "realesrgan-ncnn", "ready": True, "inference_validated": False}
    command = config.get("command")
    if not isinstance(command, list) or not command or not all(isinstance(x, str) and x for x in command):
        raise ValueError("Configure command as a nonempty argument array for a dedicated local face-swap executor")
    absolute_file(command[0], "command[0] executable")
    required = {"source", "target", "output", "source_index", "target_index"}
    for name in required:
        if not any("{" + name + "}" in token for token in command):
            raise ValueError(f"Face-swap command must consume {{{name}}}")
    allowed = required | {"rect", "workspace"}
    for token in command:
        try:
            token.format(**{name: "value" for name in allowed})
        except (KeyError, ValueError, IndexError, AttributeError) as error:
            raise ValueError(f"Invalid command placeholder: {error}") from error
    working = config.get("working_directory")
    if working and (not Path(working).is_absolute() or not Path(working).is_dir()):
        raise ValueError("working_directory must be an existing absolute directory")
    timeout = config.get("timeout_seconds", 600)
    if not isinstance(timeout, int) or not 1 <= timeout <= 3600:
        raise ValueError("timeout_seconds must be an integer from 1 to 3600")
    return {"backend": "configured-face-swap", "ready": True, "inference_validated": False}


def run_external(command, cwd, root, timeout):
    # A token array avoids shell interpolation and preserves paths containing spaces.
    with (root / "executor.log").open("x", encoding="utf-8") as log:
        completed = subprocess.run(command, cwd=cwd, stdout=log, stderr=subprocess.STDOUT,
                                   timeout=timeout, shell=False, check=False)
    if completed.returncode:
        raise ValueError(f"Executor exited with {completed.returncode}; inspect executor.log")


def cutout(args, config, source, root):
    if args.mask:
        with Image.open(args.mask) as supplied:
            if getattr(supplied, "n_frames", 1) != 1:
                raise ValueError("Mask must be a single frame")
            supplied = ImageOps.exif_transpose(supplied)
            if supplied.size != source.size:
                raise ValueError("Mask must match the EXIF-oriented source size")
            if args.mask_mode == "alpha":
                if "A" not in supplied.getbands():
                    raise ValueError("Alpha mask mode requires an alpha channel")
                mask = supplied.getchannel("A")
            else:
                mask = supplied.convert("L")
    else:
        from rembg import new_session, remove
        # The custom session loads only the explicit ONNX path; no automatic model download.
        session = new_session("u2net_custom", model_path=config["model_file"],
                              providers=["CPUExecutionProvider"])
        mask = remove(source.convert("RGB"), session=session, only_mask=True).convert("L")
    if mask.size != source.size:
        raise ValueError("Segmentation mask has unexpected dimensions")
    alpha = ImageChops.multiply(source.getchannel("A"), mask)
    if alpha.getextrema() in {(0, 0), (255, 255)}:
        raise ValueError("Mask is entirely opaque or empty; no usable cutout was produced")
    result = source.copy()
    result.putalpha(alpha)
    alpha.save(root / "alpha-mask.png")
    return result, {"rgb_pixels_preserved": True, "alpha_extrema": list(alpha.getextrema()),
                    "mask_convention": "white keeps subject, black removes background"}


def upscale(args, config, source, root):
    size = tuple(int(math.floor(side * args.scale + 0.5)) for side in source.size)
    if size[0] * size[1] > MAX_PIXELS:
        raise ValueError("Requested output exceeds the 40-million-pixel limit")
    if args.backend == "lanczos":
        return source.resize(size, Image.Resampling.LANCZOS), {
            "scale": args.scale, "dedicated_super_resolution": False,
            "detail_recovery_claimed": False}
    source.convert("RGB").save(root / "executor-input.png")
    output = root / "executor-output.png"
    command = [str(absolute_file(config["executable"], "executable")), "-i",
               str(root / "executor-input.png"), "-o", str(output), "-s", "4",
               "-m", str(Path(config["models_dir"]).resolve()), "-n",
               config.get("model_name", "realesrgan-x4plus"), "-f", "png"]
    run_external(command, str(Path(config["executable"]).parent), root, 600)
    result = open_image(output)
    if result.size != size:
        raise ValueError("Super-resolution output size differs from requested size; not resampling it")
    result.putalpha(source.getchannel("A").resize(size, Image.Resampling.LANCZOS))
    return result, {"scale": args.scale, "dedicated_super_resolution": True,
                    "alpha_method": "Lanczos from original", "face_enhancement": False}


def face_swap(args, config, target, root):
    if args.source_face_index < 0 or args.target_face_index < 0:
        raise ValueError("Face indexes must be nonnegative")
    x, y, w, h = args.rect
    if x + w > target.width or y + h > target.height:
        raise ValueError("Face selection extends beyond the EXIF-oriented target")
    identity = open_image(absolute_file(args.source, "source"))
    identity.save(root / "identity.png")
    output = root / "executor-output.png"
    values = {"source": str(root / "identity.png"), "target": str(root / "source.png"),
              "output": str(output), "source_index": str(args.source_face_index),
              "target_index": str(args.target_face_index), "rect": ",".join(map(str, args.rect)),
              "workspace": str(root)}
    command = [token.format(**values) for token in config["command"]]
    run_external(command, config.get("working_directory") or str(Path(command[0]).parent),
                 root, config.get("timeout_seconds", 600))
    generated = open_image(output)
    if generated.size != target.size:
        raise ValueError("Face executor must return the full target canvas at its original dimensions")
    box = (x, y, x + w, y + h)
    if not ImageChops.difference(generated.crop(box).convert("RGB"), target.crop(box).convert("RGB")).getbbox():
        raise ValueError("Executor made no RGB change inside the selected face region")
    result = target.copy()
    replacement = generated.crop(box)
    replacement.putalpha(target.getchannel("A").crop(box))
    result.paste(replacement, (x, y))
    difference = ImageChops.difference(result, target)
    difference.paste((0, 0, 0, 0), box)
    if any(channel.getbbox() for channel in difference.split()):
        raise ValueError("Protected-region pixel verification failed")
    return result, {"protected_pixels_identical": True, "face_rect": list(args.rect),
                    "source_face_index": args.source_face_index, "target_face_index": args.target_face_index,
                    "identity_match_verified": False}


def checker_preview(image):
    board = Image.new("RGBA", image.size)
    for y in range(0, image.height, 24):
        for x in range(0, image.width, 24):
            color = 225 if (x // 24 + y // 24) % 2 else 250
            board.paste((color, color, color, 255),
                        (x, y, min(x + 24, image.width), min(y + 24, image.height)))
    return Image.alpha_composite(board, image).convert("RGB")


def execute(args):
    config = read_json(args.config)
    if args.operation == "remove-background" and config.get("python"):
        runtime = absolute_file(config["python"], "config.python")
        if os.path.normcase(str(runtime)) != os.path.normcase(str(Path(sys.executable).resolve())):
            return subprocess.run([str(runtime), str(Path(__file__).resolve()), *sys.argv[1:]],
                                  shell=False, check=False).returncode
    checked = check_backend(args, config)
    if args.check_config:
        print(json.dumps(checked, ensure_ascii=False))
        return
    if not args.image or not args.workspace:
        raise ValueError("--image and --workspace are required for execution")
    if args.operation == "face-swap" and (not args.source or not args.rect):
        raise ValueError("Face swap requires --source and --rect")
    source = open_image(absolute_file(args.image, "image"))
    root = external_workspace(args.workspace)
    if args.operation == "upscale":
        size = tuple(int(math.floor(side * args.scale + 0.5)) for side in source.size)
        if size[0] * size[1] > MAX_PIXELS:
            raise ValueError("Requested output exceeds the 40-million-pixel limit")
    elif args.operation == "face-swap":
        if args.source_face_index < 0 or args.target_face_index < 0:
            raise ValueError("Face indexes must be nonnegative")
        x, y, w, h = args.rect
        if x + w > source.width or y + h > source.height:
            raise ValueError("Face selection extends beyond the EXIF-oriented target")
        open_image(absolute_file(args.source, "source"))
    elif args.mask:
        with Image.open(args.mask) as mask:
            if getattr(mask, "n_frames", 1) != 1:
                raise ValueError("Mask must be a single frame")
            if ImageOps.exif_transpose(mask).size != source.size:
                raise ValueError("Mask must match the EXIF-oriented source size")
            if args.mask_mode == "alpha" and "A" not in mask.getbands():
                raise ValueError("Alpha mask mode requires an alpha channel")
    if args.dry_run:
        print(json.dumps({**checked, "dry_run": True, "source_size": source.size,
                          "workspace": str(root)}, ensure_ascii=False))
        return
    root.mkdir(parents=True, exist_ok=False)
    save_json(root / "task.json", {"operation": args.operation, "backend": checked["backend"],
                                 "input": str(Path(args.image).resolve()), "input_size": source.size})
    source.save(root / "source.png")
    try:
        function = {"remove-background": cutout, "upscale": upscale, "face-swap": face_swap}[args.operation]
        result, details = function(args, config, source, root)
        path = root / "result.png"
        result.save(path, format="PNG")
        with Image.open(path) as persisted:
            if persisted.size != result.size or persisted.convert("RGBA").tobytes() != result.tobytes():
                raise ValueError("Saved PNG failed pixel verification")
        if args.operation == "remove-background":
            checker_preview(result).save(root / "preview.png")
        record = {"status": "completed", "operation": args.operation, "backend": checked["backend"],
                  "path": str(path), "output_size": list(result.size), **details,
                  "content_reviewed": False, "metadata_preserved": False,
                  "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
        save_json(root / "result.json", record)
        print(json.dumps(record, ensure_ascii=False))
    except Exception as error:
        save_json(root / "failure.json", {"status": "failed", "error": str(error),
                                         "automatic_retry": False})
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="operation", required=True)
    for name in ("remove-background", "upscale", "face-swap"):
        sub = subparsers.add_parser(name)
        sub.add_argument("--image", type=Path)
        sub.add_argument("--workspace", type=Path)
        sub.add_argument("--config", type=Path)
        sub.add_argument("--check-config", action="store_true")
        sub.add_argument("--dry-run", action="store_true")
        if name == "remove-background":
            sub.add_argument("--mask", type=Path)
            sub.add_argument("--mask-mode", choices=("luminance", "alpha"), default="luminance")
        elif name == "upscale":
            sub.add_argument("--backend", choices=("lanczos", "realesrgan-ncnn"), default="lanczos")
            sub.add_argument("--scale", type=float, default=2)
        else:
            sub.add_argument("--source", type=Path)
            sub.add_argument("--rect", type=rect_arg)
            sub.add_argument("--source-face-index", type=int, default=0)
            sub.add_argument("--target-face-index", type=int, default=0)
    args = parser.parse_args()
    try:
        return execute(args) or 0
    except Exception as error:
        print(json.dumps({"status": "error", "error": str(error)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
