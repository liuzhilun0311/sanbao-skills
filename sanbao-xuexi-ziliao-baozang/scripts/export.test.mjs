import assert from "node:assert/strict";
import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { createRequire } from "node:module";
import { pathToFileURL } from "node:url";
import { exportWorkbook, headers, publishUpdate } from "./export.mjs";

const nodeModules = process.env.CODEX_NODE_MODULES;
if (!nodeModules) throw new Error("CODEX_NODE_MODULES is required");

async function library() {
  const resolver = createRequire(path.join(nodeModules, "..", "artifact-resolver.cjs"));
  return import(pathToFileURL(resolver.resolve("@oai/artifact-tool")).href);
}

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
    const first = await exportWorkbook({ input: input(temp), outputRoot: temp, nodeModules, quiet: true });
    assert.equal(first.records, 3);
    const { FileBlob, SpreadsheetFile } = await library();
    const workbook = await SpreadsheetFile.importXlsx(await FileBlob.load(first.output));
    const sheet = workbook.worksheets.getItem("下载清单");
    assert.deepEqual(sheet.getRange("A1:I1").values[0], headers);
    assert.equal(sheet.getUsedRange().values.length - 1, 3);
    const formulas = sheet.getRange("F2:I4").formulas;
    assert.ok(formulas.every((row) => row.every((value) => String(value).startsWith("=HYPERLINK("))));
    assert.equal(sheet.getRange("D4").values[0][0], "七年级 / 第一套");
  } finally {
    await fs.rm(temp, { recursive: true, force: true });
  }
});

test("refuses overwrite without replace and deduplicates with replace", async () => {
  const temp = await fs.mkdtemp(path.join(os.tmpdir(), "xuexi-export-"));
  try {
    await exportWorkbook({ input: input(temp), outputRoot: temp, nodeModules, quiet: true });
    await assert.rejects(() => exportWorkbook({ input: input(temp), outputRoot: temp, nodeModules, quiet: true }), /Output exists/);
    const merged = await exportWorkbook({ input: input(temp), outputRoot: temp, nodeModules, quiet: true, replace: true });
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
