import json
from pathlib import Path
import tempfile
import unittest

from preferences import load_preferences, record_choices


class PreferenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "extend.md"

    def record(self, task, **choices):
        return record_choices(self.path, task, choices)

    def edit(self, change):
        text = self.path.read_text(encoding="utf-8")
        start = text.index("```json\n") + len("```json\n")
        end = text.index("\n```", start)
        data = json.loads(text[start:end])
        change(data)
        self.path.write_text(text[:start] + json.dumps(data) + text[end:], encoding="utf-8")

    def test_first_explicit_answers_establish_defaults(self):
        self.record("one", density="rich", show_cost=False)
        self.assertEqual(load_preferences(self.path)["defaults"], {"density": "rich", "show_cost": False})

    def test_third_distinct_task_promotes_only_selected_parameter(self):
        self.record("first", style="ink-notes", density="rich")
        for task in ("second", "third"):
            self.assertEqual(self.record(task, style="flat")["promoted"], {})
        result = self.record("fourth", style="flat")
        self.assertEqual(result["promoted"], {"style": {"old": "ink-notes", "new": "flat"}})
        self.assertEqual(load_preferences(self.path)["defaults"]["density"], "rich")

    def test_duplicate_task_never_counts_or_replaces_answer(self):
        self.record("first", style="ink-notes")
        self.record("second", style="flat")
        self.record("second", style="flat")
        self.record("third", style="flat")
        self.assertEqual(load_preferences(self.path)["defaults"]["style"], "ink-notes")
        self.assertTrue(self.record("second", style="scientific")["duplicate"])
        self.record("fourth", style="flat")
        self.assertEqual(load_preferences(self.path)["defaults"]["style"], "flat")

    def test_other_answer_breaks_streak(self):
        self.record("first", style="ink-notes")
        self.record("second", style="flat")
        self.record("third", style="scientific")
        self.record("fourth", style="flat")
        self.record("fifth", style="flat")
        self.assertEqual(load_preferences(self.path)["defaults"]["style"], "ink-notes")
        self.record("sixth", style="flat")
        self.assertEqual(load_preferences(self.path)["defaults"]["style"], "flat")

    def test_absent_parameter_is_not_an_answer(self):
        self.record("first", style="ink-notes")
        self.record("second", style="flat")
        self.record("third", density="rich")
        self.record("fourth", style="flat")
        self.assertEqual(load_preferences(self.path)["defaults"]["style"], "ink-notes")
        self.record("fifth", style="flat")
        self.assertEqual(load_preferences(self.path)["defaults"]["style"], "flat")

    def test_manual_change_resets_only_affected_history(self):
        self.record("first", style="ink-notes", density="rich")
        self.record("second", style="flat", density="balanced")
        self.record("third", style="flat", density="balanced")
        self.edit(lambda data: data["defaults"].update(style="scientific"))
        result = self.record("fourth", style="flat", density="balanced")
        self.assertEqual(load_preferences(self.path)["defaults"]["style"], "scientific")
        self.assertIn("density", result["promoted"])
        self.record("fifth", style="flat")
        self.record("sixth", style="flat")
        self.assertEqual(load_preferences(self.path)["defaults"]["style"], "flat")

    def test_disabled_learning_keeps_existing_defaults(self):
        self.record("first", style="ink-notes")
        self.edit(lambda data: data["learning"].update(enabled=False))
        for task in ("second", "third", "fourth"):
            self.record(task, style="flat")
        self.assertEqual(load_preferences(self.path)["defaults"]["style"], "ink-notes")

    def test_disabling_resets_streaks_even_for_absent_fields(self):
        self.record("first", style="ink-notes")
        self.record("second", style="flat")
        self.record("third", style="flat")
        self.edit(lambda data: data["learning"].update(enabled=False))
        self.record("fourth", density="rich")
        self.edit(lambda data: data["learning"].update(enabled=True))
        self.record("fifth", style="flat")
        self.assertEqual(load_preferences(self.path)["defaults"]["style"], "ink-notes")

    def test_explicit_service_default_is_distinct_from_missing_field(self):
        self.record("first", output_format=None)
        self.assertIn("output_format", load_preferences(self.path)["defaults"])
        self.assertIsNone(load_preferences(self.path)["defaults"]["output_format"])
        with self.assertRaises(ValueError):
            self.record("second", show_cost=None)

    def test_preserves_manual_prose(self):
        self.record("first", density="rich")
        self.path.write_text("My notes\n\n" + self.path.read_text(encoding="utf-8"), encoding="utf-8")
        self.record("second", density="balanced")
        self.assertTrue(self.path.read_text(encoding="utf-8").startswith("My notes\n"))

    def test_invalid_file_is_not_overwritten(self):
        self.path.write_text("```json\nnot json\n```\n", encoding="utf-8")
        original = self.path.read_bytes()
        with self.assertRaises(ValueError):
            self.record("first", style="flat")
        self.assertEqual(self.path.read_bytes(), original)

    def test_unknown_or_sensitive_fields_are_rejected(self):
        for choices in ({"api_key": "secret"}, {"approval": True}, {"generation_batch_size": 9}):
            with self.assertRaises(ValueError):
                record_choices(self.path, "first", choices)
        self.assertFalse(self.path.exists())

    def test_empty_answers_do_not_create_task_or_file(self):
        self.assertFalse(self.record("first")["recorded"])
        self.assertFalse(self.path.exists())

    def test_threshold_can_be_edited_but_not_below_three(self):
        self.record("first", style="ink-notes")
        self.edit(lambda data: data["learning"].update(threshold=4))
        for task in ("second", "third", "fourth"):
            self.record(task, style="flat")
        self.assertEqual(load_preferences(self.path)["defaults"]["style"], "ink-notes")
        self.record("fifth", style="flat")
        self.assertEqual(load_preferences(self.path)["defaults"]["style"], "flat")
        self.edit(lambda data: data["learning"].update(threshold=2))
        with self.assertRaises(ValueError):
            load_preferences(self.path)


if __name__ == "__main__":
    unittest.main()
