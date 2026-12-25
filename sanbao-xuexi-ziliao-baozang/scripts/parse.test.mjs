import assert from "node:assert/strict";
import test from "node:test";
import { extractDisplayImages, extractPanLinks, parseCategory, parseLesson } from "./lib/parse.mjs";
import { directoryFor, fileUrl, safeSegment } from "./lib/paths.mjs";

test("parses category rows", () => {
  assert.deepEqual(parseCategory(JSON.stringify([{ id: 1262751, bookname: "资料一" }, { id: "1262752", bookname: "资料二" }])), [{ id: "1262751", name: "资料一" }, { id: "1262752", name: "资料二" }]);
});

test("extracts adjacent pan codes", () => {
  assert.deepEqual(extractPanLinks("https://pan.baidu.com/s/first 提取码: abcd\nhttps://pan.baidu.com/s/second?pwd=ef12"), ["https://pan.baidu.com/s/first?pwd=abcd", "https://pan.baidu.com/s/second?pwd=ef12"]);
});

test("only uses cover and description images", () => {
  const lesson = { id: "1262751", bookname: "资料一", document_info: "https://pan.baidu.com/s/first 提取码: abcd", images: "images/cover.png", descript: "&lt;img src=&quot;images/detail-1.png&quot;&gt;&lt;img src=&quot;images/detail-2.png&quot;&gt;", document_qrcode: "images/qrcode.png", teacherphoto: "images/teacher.png" };
  const parsed = parseLesson(`<script>const config = { lesson: ${JSON.stringify(lesson)},\n lesson_page: {} };</script>`, "https://example/lesson?id=1262751", "https://img.example/");
  assert.equal(parsed.name, "资料一");
  assert.deepEqual(parsed.panLinks, ["https://pan.baidu.com/s/first?pwd=abcd"]);
  assert.deepEqual(parsed.images.map((item) => item.type), ["封面", "详情图", "详情图"]);
  assert.ok(parsed.images.every((item) => !item.source.includes("qrcode") && !item.source.includes("teacher")));
});

test("deduplicates display images", () => {
  assert.equal(extractDisplayImages({ images: "cover.png", descript: '<img src="cover.png"><img src="detail.png">' }, "https://img.example/").length, 2);
});

test("normalizes Windows paths and detects collisions", () => {
  assert.equal(safeSegment("语文:上册."), "语文_上册_");
  assert.equal(safeSegment("CON"), "_CON");
  const registry = new Map();
  directoryFor("E:/root", ["模块", "A:B"], registry);
  assert.throws(() => directoryFor("E:/root", ["模块", "A?B"], registry), /collision/i);
  const url = fileUrl("E:/学习 资料/模块#1%");
  assert.ok(url.startsWith("file:///"));
  assert.ok(url.includes("%20"));
  assert.ok(url.endsWith("%E6%A8%A1%E5%9D%97%231%25"));
});
