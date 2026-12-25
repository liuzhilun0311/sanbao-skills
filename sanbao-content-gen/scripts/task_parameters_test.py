"""Check the reviewed template, identity resolution and filled-file retention."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import task_parameters
from task_parameters import render, retain
from task_state import load
from validate_parameters import TEMPLATE, validate
from workflow_switches import table_rows


class TaskParameterTests(unittest.TestCase):
    def test_layout_and_defaults_follow_reviewed_template(self):
        text = render()
        self.assertTrue(text.startswith("# 技能输入参数设置"))
        rows = table_rows(text)
        self.assertEqual(rows["预设 `preset`"][3].strip(), "1. `tech-explainer`（技术解释）<br/>")
        self.assertTrue(all(not row[4].strip() for name, row in rows.items()
                            if name not in ("参数名称", "---")))
        self.assertNotIn("课程输入材料", rows)
        self.assertNotIn("偏好学习阈值", rows)
        self.assertNotIn("长平台输出策略", rows)
        names = list(rows)
        self.assertEqual(names[names.index("配色 `palette`") + 1], "图片密度 `density`")

    def test_prefilled_header_and_table_match(self):
        text = render("企业交付", "field_enterprise-ai-fde")
        result = validate(text)
        self.assertTrue(result["valid"], result["errors"])
        self.assertEqual(result["effective_parameters"]["专业领域"], "field_enterprise-ai-fde")
        self.assertEqual(result["effective_parameters"]["任务名称"], "企业交付")
        self.assertEqual(result["route"]["starting_point"], 1)
        self.assertEqual(result["sources"]["preset"], "任务默认快照")

    def test_header_only_identity_and_conflicts(self):
        text = render().replace("任务名称：", "任务名称：动力电池")
        text = text.replace("专业领域：", "专业领域：动力电池")
        result = validate(text)
        self.assertTrue(result["valid"], result["errors"])
        self.assertEqual(result["sources"]["任务名称"], "页首明确填写")
        for name, answer in (("任务名称", "另一任务"), ("专业领域", "2")):
            rows = table_rows(text)
            old = "|".join(rows[name])
            rows[name][4] = answer
            bad = validate(text.replace(old, "|".join(rows[name])))
            self.assertFalse(bad["valid"])
            self.assertTrue(any("不一致" in error for error in bad["errors"]))

    def test_missing_identity_not_filled_by_defaults(self):
        for allow in (False, True):
            self.assertFalse(validate(render(), allow_defaults=allow)["valid"])

    def test_table_only_needs_no_usage_prose_or_header_markers(self):
        text = "\n".join(line for line in render("仅表格任务", "field_battery").splitlines()
                         if line.startswith("|"))
        for start in range(1, 6):
            rows = table_rows(text)
            old = "|".join(rows["本次任务起点"])
            rows["本次任务起点"][4] = str(start)
            current = text.replace(old, "|".join(rows["本次任务起点"]))
            for scope in ("full", "plan", "images", "content", "publish"):
                with self.subTest(start=start, scope=scope):
                    result = validate(current, scope=scope)
                    expected = not (scope == "content" and start not in (1, 2)
                                    or scope == "publish" and start != 5)
                    self.assertEqual(result["valid"], expected, result["errors"])
                    self.assertEqual(result["route"]["starting_point"], start)
                    self.assertEqual(result["route"]["longform"]["variants"], [None])
                    self.assertEqual(result["sources"]["任务名称"], "明确填写")
                    self.assertEqual(result["route"]["review"]["value"], 0)
                    self.assertEqual(result["route"]["image_review"]["value"], 0)

    def test_conditional_optional_default_is_not_an_explicit_answer(self):
        text = render("条件默认", "field_battery")
        rows = table_rows(text)
        for name, column, value in (
                ("输出格式 `output_format`", 4, "3"),
                ("输出压缩 `output_compression`", 3, "2.70")):
            old = "|".join(rows[name])
            rows[name][column] = value
            text = text.replace(old, "|".join(rows[name]))
        result = validate(text)
        self.assertTrue(result["valid"], result["errors"])
        self.assertEqual(result["sources"]["output_compression"], "任务默认快照")

    def test_table_only_retention_still_requires_real_material(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            filled = root / "仅参数.md"
            text = "\n".join(line for line in render("精简模板", "field_battery").splitlines()
                             if line.startswith("|"))
            filled.write_text(text, encoding="utf-8")
            with self.assertRaises(ValueError):
                retain(filled, root / "outputs")
            self.assertFalse((root / "outputs").exists())
            source = root / "正文.txt"
            source.write_text("实际材料，表格外没有任何操作说明。", encoding="utf-8")
            record = retain(filled, root / "outputs", inputs=[source])
            self.assertEqual(Path(record["parameter_file"]).read_bytes(), filled.read_bytes())
            state = load(record["state"])
            self.assertEqual(state["parameter_schema_version"], 4)
            self.assertEqual(state["starting_point_schema_version"], 2)
            self.assertEqual(state["longform_schema_version"], 2)
            self.assertIn(str(source.resolve()), state["input_snapshot"])
            self.assertEqual(state["stages"], {})

    def test_conditional_fields_cannot_be_silently_skipped(self):
        text = render("测试任务", "field_battery")
        rows = table_rows(text)
        old = "|".join(rows["水印开关 `watermark.enabled`"])
        rows["水印开关 `watermark.enabled`"][4] = "1"
        result = validate(text.replace(old, "|".join(rows["水印开关 `watermark.enabled`"])))
        self.assertFalse(result["valid"])
        self.assertTrue(any("条件满足" in error for error in result["errors"]))

    def test_dynamic_field_options_show_available_fields_only(self):
        with patch.object(task_parameters, "available_fields",
                          return_value={"field_battery": "动力电池", "field_new": "新维护领域"}):
            text = render()
        row = table_rows(text)["专业领域"][5]
        self.assertIn("field_battery", row)
        self.assertIn("field_new", row)
        self.assertNotIn("field_ai", row)
        self.assertNotIn("新增领域", row)

    def test_filled_file_retained_exactly_with_input_and_parameter_snapshots(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            filled = root / "用户填写.md"
            filled.write_text(render("留存测试", "field_battery"), encoding="utf-8-sig")
            original = filled.read_bytes()
            source = root / "原材料.txt"
            source.write_text("用于检查实际输入记录，不进行内容生成。", encoding="utf-8")
            record = retain(filled, root / "outputs", inputs=[source])
            self.assertTrue(record["byte_identical"])
            saved = Path(record["parameter_file"])
            self.assertEqual(saved.read_bytes(), original)
            self.assertEqual(saved.name, "留存测试_参数.md")
            state = load(record["state"])
            self.assertEqual(state["parameter_schema_version"], 4)
            self.assertIn(str(source.resolve()), state["input_snapshot"])
            self.assertIn(str(saved.resolve()), state["parameter_snapshot"])
            self.assertEqual(state["parameters"]["effective_parameters"]["专业领域"], "field_battery")
            self.assertEqual(state["stages"], {})
            retain(filled, state_path=record["state"])
            filled.write_text(filled.read_text(encoding="utf-8-sig") + "\n用户修改\n", encoding="utf-8")
            with self.assertRaises(FileExistsError):
                retain(filled, state_path=record["state"])
            self.assertEqual(saved.read_bytes(), original)

    def test_missing_input_or_invalid_parameters_create_no_task_directory(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            filled = root / "填写.md"
            filled.write_text(render("测试", "field_battery"), encoding="utf-8")
            with self.assertRaises(ValueError):
                retain(filled, root / "outputs")
            self.assertFalse((root / "outputs").exists())
            filled.write_text(render(), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Parameters invalid"):
                retain(filled, root / "outputs")
            self.assertFalse((root / "outputs").exists())


if __name__ == "__main__":
    unittest.main()
