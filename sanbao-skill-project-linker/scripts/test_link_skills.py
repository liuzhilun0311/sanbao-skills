"""Exercise portable link creation and backup behavior in temporary directories."""

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import link_skills as links


class LinkTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.home = self.root / 'user'
        self.source = self.root / 'project' / 'example'
        self.source.mkdir(parents=True)
        (self.source / 'SKILL.md').write_text('---\nname: example\ndescription: Example\n---\n', encoding='utf-8')
        self.environment = patch.dict(os.environ, {'SANBAO_SKILL_BACKUP_ROOT': ''})
        self.environment.start()
        self.addCleanup(self.environment.stop)

    def plan(self, clients=None, **kwargs):
        return links.plan_links([self.source], self.home, clients, False, [], **kwargs)

    def test_no_implicit_client_installations(self):
        with self.assertRaisesRegex(ValueError, 'explicitly'):
            self.plan()
        self.assertFalse(self.home.exists())

    def test_default_backup_is_under_selected_home(self):
        plan = self.plan(['codex'])
        self.assertTrue(Path(plan['backup_root']).is_relative_to(self.home))
        self.assertFalse(self.home.exists())

    def test_custom_host_links_and_repeated_apply_is_unchanged(self):
        discovery = self.home / 'another-host' / 'skills'
        plan = self.plan(skills_dirs=[str(discovery)])
        result = links.apply_plan(plan)
        entry = discovery / 'example'
        self.assertEqual(result['status'], 'complete')
        self.assertEqual(entry.resolve(), self.source.resolve())
        (self.source / 'asset.txt').write_text('updated', encoding='utf-8')
        self.assertEqual((entry / 'asset.txt').read_text(), 'updated')
        self.assertEqual(links.apply_plan(self.plan(skills_dirs=[str(discovery)]))['status'], 'unchanged')

    def test_replacement_preserves_existing_files_in_backup(self):
        discovery = self.home / 'custom' / 'skills'
        entry = discovery / 'example'
        entry.mkdir(parents=True)
        (entry / 'user.txt').write_text('keep', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, '--replace'):
            self.plan(skills_dirs=[str(discovery)])
        plan = links.plan_links([self.source], self.home, None, True, [], skills_dirs=[str(discovery)])
        result = links.apply_plan(plan)
        manifest = json.loads(Path(result['manifest']).read_text())
        self.assertEqual(manifest['status'], 'complete')
        self.assertEqual(list(Path(plan['backup_root']).rglob('user.txt'))[0].read_text(), 'keep')
        self.assertEqual(entry.resolve(), self.source.resolve())

    def test_custom_targets_cannot_duplicate_or_write_into_source(self):
        target = str(self.home / 'custom' / 'skills')
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            self.plan(skills_dirs=[target, target])
        with self.assertRaisesRegex(ValueError, 'outside the source'):
            self.plan(skills_dirs=[str(self.source / 'installed')])

    def test_relative_custom_directory_and_backup_are_rejected(self):
        with self.assertRaisesRegex(ValueError, 'absolute'):
            self.plan(skills_dirs=['relative/skills'])
        with self.assertRaisesRegex(ValueError, 'absolute'):
            self.plan(['codex'], backup_root='relative/backups')


if __name__ == '__main__':
    unittest.main()
