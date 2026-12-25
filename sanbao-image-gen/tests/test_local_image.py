"""Verify local artifact semantics without downloading models or calling services."""

import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageChops

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/local_image.py"
FIXTURE = Path(__file__).parent / "fixtures/local_face_executor.py"
spec = importlib.util.spec_from_file_location("local_image", SCRIPT)
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)


class LocalImageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="local-image-", dir=Path.cwd())
        self.root = Path(self.temp.name)
        self.source = self.root / "source 中文 space.png"
        image = Image.new("RGBA", (8, 6), (11, 37, 91, 255))
        image.putpixel((3, 3), (51, 70, 25, 128))
        image.save(self.source)
        self.mask = self.root / "mask.png"
        mask = Image.new("L", (8, 6), 0)
        mask.paste(255, (2, 1, 6, 5))
        mask.save(self.mask)

    def tearDown(self):
        self.temp.cleanup()

    def run_tool(self, operation, *extra, success=True):
        command = [sys.executable, str(SCRIPT), operation, *map(str, extra)]
        result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8",
                                env={**os.environ, "PYTHONUTF8": "1"})
        self.assertEqual(result.returncode, 0 if success else 1, result.stdout + result.stderr)
        return json.loads(result.stdout if success else result.stderr)

    def config(self, name, value):
        path = self.root / name
        path.write_text(json.dumps(value), encoding="utf-8")
        return path

    def face_config(self, behavior="change"):
        return self.config("face.json", {
            "command": [sys.executable, str(FIXTURE), "--source", "{source}",
                        "--target", "{target}", "--output", "{output}",
                        "--source-index", "{source_index}", "--target-index", "{target_index}",
                        "--behavior", behavior]})

    def test_cutout_rgb_and_existing_alpha_preserved(self):
        output = self.root / "cutout"
        record = self.run_tool("remove-background", "--image", self.source, "--mask", self.mask,
                               "--workspace", output)
        self.assertTrue(record["rgb_pixels_preserved"])
        with Image.open(output / "result.png") as image, Image.open(self.source) as source:
            self.assertEqual(image.convert("RGB").tobytes(), source.convert("RGB").tobytes())
            self.assertEqual(image.getpixel((0, 0))[3], 0)
            self.assertEqual(image.getpixel((3, 3))[3], 128)
        self.assertTrue((output / "preview.png").is_file())
        self.assertTrue((output / "alpha-mask.png").is_file())

    def test_alpha_mask_is_keep_not_edit(self):
        mask = Image.new("RGBA", (8, 6), (255, 255, 255, 0))
        mask.paste((0, 0, 0, 255), (2, 1, 6, 5))
        mask.save(self.mask)
        output = self.root / "alpha"
        self.run_tool("remove-background", "--image", self.source, "--mask", self.mask,
                      "--mask-mode", "alpha", "--workspace", output)
        with Image.open(output / "result.png") as result:
            self.assertEqual(result.getpixel((0, 0))[3], 0)
            self.assertEqual(result.getpixel((2, 2))[3], 255)

    def test_rembg_custom_session_uses_local_model_and_mask_only(self):
        output = self.root / "rembg"
        output.mkdir()
        model = self.root / "u2net.onnx"
        model.touch()
        observed = {}

        def new_session(name, **kwargs):
            observed["name"] = name
            observed.update(kwargs)
            return "test-session"

        def remove(image, session, only_mask):
            self.assertEqual(image.mode, "RGB")
            self.assertEqual(session, "test-session")
            self.assertTrue(only_mask)
            with Image.open(self.mask) as mask:
                return mask.copy()

        args = types.SimpleNamespace(mask=None)
        fake = types.SimpleNamespace(new_session=new_session, remove=remove)
        with patch.dict(sys.modules, {"rembg": fake}):
            result, info = tool.cutout(args, {"model_file": str(model)},
                                       tool.open_image(self.source), output)
        self.assertEqual(observed, {"name": "u2net_custom", "model_path": str(model),
                                    "providers": ["CPUExecutionProvider"]})
        self.assertEqual(result.size, (8, 6))
        self.assertTrue(info["rgb_pixels_preserved"])

    def test_configured_python_delegates_checks_and_preserves_exit_code(self):
        runtime = self.root / "isolated-python.exe"
        runtime.touch()
        config = self.config("runtime.json", {"python": str(runtime), "model_file": "unused.onnx"})
        argv = ["local_image.py", "remove-background", "--config", str(config), "--check-config"]

        def mock_run(command, **kwargs):
            self.assertEqual(command, [str(runtime.resolve()), str(SCRIPT), *argv[1:]])
            self.assertFalse(kwargs["shell"])
            return subprocess.CompletedProcess(command, 7)

        with patch.object(sys, "argv", argv), patch.object(tool.subprocess, "run", mock_run):
            self.assertEqual(tool.main(), 7)

    def test_bad_mask_and_uniform_mask_rejected(self):
        Image.new("L", (2, 2)).save(self.mask)
        output = self.root / "bad"
        self.run_tool("remove-background", "--image", self.source, "--mask", self.mask,
                      "--workspace", output, "--dry-run", success=False)
        self.assertFalse(output.exists())
        Image.new("L", (8, 6), 0).save(self.mask)
        self.run_tool("remove-background", "--image", self.source, "--mask", self.mask,
                      "--workspace", output, success=False)
        self.assertTrue((output / "failure.json").is_file())
        self.assertFalse((output / "result.png").exists())

    def test_lanczos_actual_dimensions_and_transparency(self):
        output = self.root / "resize"
        record = self.run_tool("upscale", "--image", self.source, "--scale", 2.5, "--workspace", output)
        self.assertEqual(record["output_size"], [20, 15])
        self.assertFalse(record["dedicated_super_resolution"])
        with Image.open(output / "result.png") as image:
            self.assertEqual(image.mode, "RGBA")
            self.assertLess(image.getchannel("A").getextrema()[0], 255)
        self.run_tool("upscale", "--image", self.source, "--workspace", output, success=False)

    def test_dry_run_is_offline_and_creates_nothing(self):
        output = self.root / "dry"
        record = self.run_tool("upscale", "--image", self.source, "--workspace", output, "--dry-run")
        self.assertTrue(record["dry_run"])
        self.assertFalse(output.exists())
        for scale in ("nan", "inf", "-1", "1", "10000"):
            self.run_tool("upscale", "--image", self.source, "--scale", scale,
                          "--workspace", output, "--dry-run", success=False)
        self.assertFalse(output.exists())

    def test_configured_face_runner_protects_outside_and_alpha(self):
        output = self.root / "face"
        record = self.run_tool("face-swap", "--config", self.face_config(), "--source", self.source,
                               "--image", self.source, "--rect", "2,1,4,4",
                               "--source-face-index", 1, "--target-face-index", 2, "--workspace", output)
        self.assertTrue(record["protected_pixels_identical"])
        self.assertFalse(record["identity_match_verified"])
        with Image.open(output / "result.png") as result, Image.open(self.source) as source:
            self.assertEqual(result.getpixel((0, 0)), source.getpixel((0, 0)))
            self.assertEqual(result.getpixel((3, 3)), (190, 1, 2, 128))
            self.assertEqual(result.getchannel("A").tobytes(), source.getchannel("A").tobytes())

    def test_face_executor_wrong_size_and_noop_rejected(self):
        for behavior in ("wrong-size", "noop"):
            output = self.root / behavior
            self.run_tool("face-swap", "--config", self.face_config(behavior),
                          "--source", self.source, "--image", self.source,
                          "--rect", "2,1,4,4", "--workspace", output, success=False)
            self.assertFalse((output / "result.png").exists())
            self.assertTrue((output / "failure.json").is_file())

    def test_face_missing_backend_and_bad_selection_rejected(self):
        empty = self.config("empty.json", {"command": []})
        self.run_tool("face-swap", "--config", empty, "--check-config", success=False)
        output = self.root / "invalid-face"
        self.run_tool("face-swap", "--config", self.face_config(), "--source", self.source,
                      "--image", self.source, "--rect", "7,1,4,4", "--workspace", output,
                      "--dry-run", success=False)
        self.assertFalse(output.exists())
        broken = self.config("broken.json", {"command": [sys.executable, "{source}"]})
        self.run_tool("face-swap", "--config", broken, "--check-config", success=False)

    def test_task_paths_cannot_be_skill_or_library_outputs(self):
        with self.assertRaises(ValueError):
            tool.external_workspace(ROOT / "generated-test")
        library = self.root / "reference"
        library.mkdir()
        (library / "README.md").touch()
        (library / "image-generation").mkdir()
        (library / "categories").mkdir()
        with self.assertRaises(ValueError):
            tool.external_workspace(library / "generated")

    def test_ncnn_adapter_contract_and_size_validation(self):
        models = self.root / "models"
        models.mkdir()
        for suffix in ("param", "bin"):
            (models / f"realesrgan-x4plus.{suffix}").touch()
        config = self.config("ncnn.json", {
            "executable": sys.executable, "models_dir": str(models)})
        output = self.root / "ncnn"
        argv = ["local_image.py", "upscale", "--backend", "realesrgan-ncnn",
                "--scale", "4", "--config", str(config), "--image", str(self.source),
                "--workspace", str(output)]

        def mock_run(command, **kwargs):
            self.assertIs(kwargs["shell"], False)
            self.assertEqual(command[command.index("-s") + 1], "4")
            self.assertEqual(command[command.index("-n") + 1], "realesrgan-x4plus")
            with Image.open(command[command.index("-i") + 1]) as image:
                image.resize((32, 24)).save(command[command.index("-o") + 1])
            return subprocess.CompletedProcess(command, 0)

        with patch.object(sys, "argv", argv), patch.object(tool.subprocess, "run", mock_run):
            with contextlib.redirect_stdout(io.StringIO()) as stream:
                self.assertEqual(tool.main(), 0)
        record = json.loads(stream.getvalue())
        self.assertTrue(record["dedicated_super_resolution"])
        self.assertEqual(record["output_size"], [32, 24])
        self.run_tool("upscale", "--backend", "realesrgan-ncnn", "--scale", 2,
                      "--config", config, "--check-config", success=False)


if __name__ == "__main__":
    unittest.main(verbosity=2)
