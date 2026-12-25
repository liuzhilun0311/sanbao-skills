"""Offline regression checks for subprocess portability and audio validation."""

import importlib.util
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock
import wave


SCRIPT = Path(__file__).with_name("download_songs.py")
SPEC = importlib.util.spec_from_file_location("download_songs", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class PortabilityTests(unittest.TestCase):
    def test_posix_does_not_require_windows_constant(self):
        with mock.patch("os.name", "posix"):
            if hasattr(subprocess, "CREATE_NO_WINDOW"):
                with mock.patch.object(subprocess, "CREATE_NO_WINDOW", create=True):
                    del subprocess.CREATE_NO_WINDOW
                    namespace = runpy.run_path(str(SCRIPT))
            else:
                namespace = runpy.run_path(str(SCRIPT))
        self.assertEqual(namespace["CREATE_FLAGS"], 0)
        response = mock.Mock(stdout='{"streams":[{"codec_type":"audio"}],"format":{"duration":"2"}}')
        with mock.patch.object(subprocess, "run", return_value=response) as execute:
            self.assertEqual(namespace["validate_audio"](Path("fixture.wav"), 2), 2)
            self.assertEqual(len(execute.call_args_list), 2)
            for call in execute.call_args_list:
                self.assertEqual(call.kwargs["creationflags"], 0)
        with mock.patch.object(subprocess, "run", return_value=mock.Mock(stdout="SHA256=" + "a" * 64)):
            self.assertEqual(namespace["audio_digest"](Path("fixture.wav")), "a" * 64)

    def test_full_titles_do_not_match_prefixes(self):
        self.assertFalse(MODULE.title_matches("Fade", "Faded"))
        self.assertFalse(MODULE.title_matches("起风", "起风了"))
        self.assertTrue(MODULE.title_matches("Example", "Example (Live)"))
        self.assertFalse(MODULE.title_matches("Example", "Example 试听"))

    @unittest.skipUnless(shutil.which("ffprobe") and shutil.which("ffmpeg"), "FFmpeg tools unavailable")
    def test_real_audio_validation_and_fingerprint(self):
        with tempfile.TemporaryDirectory() as folder:
            audio = Path(folder) / "fixture.wav"
            with wave.open(str(audio), "wb") as stream:
                stream.setnchannels(1)
                stream.setsampwidth(2)
                stream.setframerate(8000)
                stream.writeframes(b"\0\0" * 16000)
            self.assertAlmostEqual(MODULE.validate_audio(audio, 2), 2, places=2)
            self.assertEqual(len(MODULE.audio_digest(audio)), 64)
            with self.assertRaisesRegex(ValueError, "Duration mismatch"):
                MODULE.validate_audio(audio, 30)


if __name__ == "__main__":
    unittest.main()
