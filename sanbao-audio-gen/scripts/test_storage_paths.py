"""Verify that host configuration is irrelevant to voice storage."""

import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import storage_paths
import voice_bridge
import voice_library


class StorageTests(unittest.TestCase):
    def test_configuration_and_data_are_independent_of_agent_home(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            values = {'CODEX_HOME': str(root / 'unused-host'), 'XDG_CONFIG_HOME': str(root / 'config'),
                      'XDG_DATA_HOME': str(root / 'data'), 'APPDATA': str(root / 'config'),
                      'LOCALAPPDATA': str(root / 'data'), 'VOICE_BRIDGE_CONFIG': '', 'VOICE_BRIDGE_DATA': ''}
            with patch.dict(os.environ, values):
                self.assertEqual(voice_bridge.config_path(), root / 'config/sanbao-audio-gen/config.json')
                self.assertEqual(storage_paths.data_root(), root / 'data/sanbao-audio-gen')
                self.assertFalse((root / 'unused-host').exists())

    def test_explicit_paths_reuse_existing_configuration(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config = root / 'previous' / 'config.json'
            with patch.dict(os.environ, {'VOICE_BRIDGE_CONFIG': str(config), 'VOICE_BRIDGE_DATA': str(root / 'samples')}):
                self.assertEqual(voice_bridge.config_path(), config.resolve())
                self.assertEqual(storage_paths.data_root(), (root / 'samples').resolve())

    def test_framework_snippets_are_opt_in(self):
        parser = voice_bridge.parser()
        args = parser.parse_args(['synthesize', '--provider', 'doubao', '--text-file', 'input.txt', '--output', 'output'])
        self.assertEqual(args.handoff, 'none')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            voice_bridge.write_handoff(root, {'fps': 30, 'durationInFrames': 30, 'durationSeconds': 1}, 'voiceover', 'remotion')
            self.assertTrue((root / 'remotion.tsx').is_file())
            self.assertFalse((root / 'hyperframes.html').exists())


if __name__ == '__main__':
    unittest.main()
