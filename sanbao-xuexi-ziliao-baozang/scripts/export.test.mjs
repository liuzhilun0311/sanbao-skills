import assert from "node:assert/strict";
import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { exportWorkbook, headers, publishUpdate, portableWorkbook } from "./export.mjs";

function input(root) {
  const imageA = path.join(root, "测试模块", "子模块", "语文", "七年级上册", "展示图", "资料A");
  return { module: "测试模块", rows: [
    { path: ["测试模块", "子模块", "语文", "七年级上册"], name: "资料A", source: "https://example.test/lesson?id=1", pan: "https://pan.baidu.com/s/one?pwd=abcd", imageDir: imageA, images: [] },
    { path: ["测试模块", "子模块", "语文", "七年级上册"], name: "资料A", source: "https://example.test/lesson?id=1", pan: "https://pan.baidu.com/s/two?pwd=ef12", imageDir: imageA, images: [] },
    { path: ["测试模块", "子模块", "数学", "七年级", "第一套"], name: "资料B", source: "https://example.test/lesson?id=2", pan: "https://pan.baidu.com/s/three?pwd=gh34", imageDir: path.join(root, "测试模块", "子模块", "数学", "七年级", "第一套", "展示图", "资料B"), images: [] },
  ], coverage: [{ path: ["测试模块", "子模块"], state: "已完成" }] };
}

test("exports nine columns, four hyperlink fields and merges", async () => {
  const temp = await fs.mkdtemp(path.join(os.tmpdir(), "xuexi-export-"));
  try {
    const first = await exportWorkbook({ input: input(temp), outputRoot: temp, quiet: true });
    assert.equal(first.records, 3);
    const workbook = await portableWorkbook({action: "read", path: first.output});
    assert.deepEqual(workbook.values[0], headers);
    assert.equal(workbook.values.length - 1, 3);
    assert.ok(workbook.hyperlinks.every(row => row.every(value => typeof value === "string" && value.length)));
    assert.equal(workbook.values[3][3], "七年级 / 第一套");
  } finally {
    await fs.rm(temp, { recursive: true, force: true });
  }
});

test("refuses overwrite without replace and deduplicates with replace", async () => {
  const temp = await fs.mkdtemp(path.join(os.tmpdir(), "xuexi-export-"));
  try {
    await exportWorkbook({ input: input(temp), outputRoot: temp, quiet: true });
    await assert.rejects(() => exportWorkbook({ input: input(temp), outputRoot: temp, quiet: true }), /Output exists/);
    const merged = await exportWorkbook({ input: input(temp), outputRoot: temp, quiet: true, replace: true });
    assert.equal(merged.records, 3);
  } finally {
    await fs.rm(temp, { recursive: true, force: true });
  }
});

test("locked-workbook fallback preserves an existing update file", async () => {
  const temp = await fs.mkdtemp(path.join(os.tmpdir(), "xuexi-update-"));
  try {
    const staged = path.join(temp, "staged.xlsx");
    const existing = path.join(temp, "资料_更新.xlsx");
    await fs.writeFile(existing, "previous user edits");
    await fs.writeFile(staged, "new workbook");
    const output = await publishUpdate(staged, path.join(temp, "资料.xlsx"));
    assert.equal(output, path.join(temp, "资料_更新_2.xlsx"));
    assert.equal(await fs.readFile(existing, "utf8"), "previous user edits");
    assert.equal(await fs.readFile(output, "utf8"), "new workbook");
  } finally {
    await fs.rm(temp, { recursive: true, force: true });
  }
});

test("portable export keeps formula-looking input literal and produces an HTML data preview", async () => {
  const temp = await fs.mkdtemp(path.join(os.tmpdir(), "xuexi-literal-"));
  try {
    const data = input(temp);
    data.rows[0].name = '=HYPERLINK("https://invalid.test","literal")';
    const previewDir = path.join(temp, "preview");
    const result = await exportWorkbook({input: data, outputRoot: temp, previewDir});
    const saved = await portableWorkbook({action: "read", path: result.output});
    assert.equal(saved.values[1][4], data.rows[0].name);
    assert.equal(result.previews.length, 2);
    assert.match(await fs.readFile(result.previews[0], "utf8"), /数据预览/);
    assert.ok(result.previews.every(name => name.endsWith(".html")));
  } finally { await fs.rm(temp, {recursive: true, force: true}); }
});
