import assert from "node:assert/strict";
import fs from "node:fs/promises";
import http from "node:http";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { collect } from "./collect.mjs";

function lessonHtml(id, origin) {
  const lesson = { id: String(id), bookname: `资料${id}`, document_info: `链接: https://pan.baidu.com/s/share${id} 提取码: a${String(id).padStart(3, "0").slice(-3)}`, images: `${origin}/images/${id}-cover.png`, descript: `<img src="${origin}/images/${id}-1.png"><img src="${origin}/images/${id}-2.png">`, document_qrcode: `${origin}/images/qrcode.png`, teacherphoto: `${origin}/images/teacher.png` };
  return `<script>const config={lesson: ${JSON.stringify(lesson)},\n lesson_page:{}};</script>`;
}

async function fixtureServer() {
  const counts = new Map();
  const server = http.createServer((request, response) => {
    const url = new URL(request.url, `http://${request.headers.host}`);
    counts.set(url.pathname + url.search, (counts.get(url.pathname + url.search) ?? 0) + 1);
    if (url.pathname === "/category" && url.searchParams.get("do") === "lesson") {
      response.setHeader("content-type", "text/html; charset=utf-8");
      response.end(lessonHtml(url.searchParams.get("id"), `http://${request.headers.host}`));
    } else if (url.pathname === "/category") {
      const page = Number(url.searchParams.get("page"));
      const start = page === 1 ? 1 : page === 2 ? 11 : 13;
      const count = page === 1 ? 10 : page === 2 ? 2 : 0;
      response.setHeader("content-type", "application/json");
      response.end(JSON.stringify(Array.from({ length: count }, (_, index) => ({ id: start + index, bookname: `资料${start + index}` }))));
    } else if (url.pathname.startsWith("/direct/")) {
      response.setHeader("content-type", "text/html; charset=utf-8");
      response.end(lessonHtml(url.pathname.split("/").pop(), `http://${request.headers.host}`));
    } else if (url.pathname.startsWith("/images/")) {
      response.setHeader("content-type", "image/png");
      response.end(Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]));
    } else {
      response.statusCode = 404;
      response.end();
    }
  });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  const address = server.address();
  return { server, counts, origin: `http://127.0.0.1:${address.port}` };
}

test("collects all pages, images, limits and resumes", async () => {
  const fixture = await fixtureServer();
  const temp = await fs.mkdtemp(path.join(os.tmpdir(), "xuexi-collect-"));
  try {
    const config = { module: "测试模块", outputRoot: path.join(temp, "output"), limit: null, entries: [{ path: ["测试模块", "子模块", "语文", "上册"], navigation: ["测试模块", "子模块", "语文上册"], listUrl: `${fixture.origin}/category?do=search&m=fy_lessonv2` }] };
    const full = await collect(config, path.join(temp, "work"), { quiet: true, concurrency: 3 });
    assert.equal(full.output.rows.length, 12);
    assert.equal(full.output.rows[0].images.length, 3);
    assert.equal(full.output.coverage[0].state, "已完成，共12个资料页、12条网盘链接、36张图片");
    await fs.access(full.output.rows[0].imageDir);
    const lessonRequests = [...fixture.counts.entries()].filter(([key]) => key.startsWith("/category?") && key.includes("do=lesson")).reduce((sum, [, count]) => sum + count, 0);
    await collect(config, path.join(temp, "work"), { quiet: true, concurrency: 3 });
    const lessonRequestsAfter = [...fixture.counts.entries()].filter(([key]) => key.startsWith("/category?") && key.includes("do=lesson")).reduce((sum, [, count]) => sum + count, 0);
    assert.equal(lessonRequestsAfter, lessonRequests);

    const limitedConfig = { ...config, outputRoot: path.join(temp, "limited-output"), limit: 2 };
    const limited = await collect(limitedConfig, path.join(temp, "limited-work"), { quiet: true, concurrency: 2 });
    assert.equal(limited.output.rows.length, 2);
  } finally {
    await new Promise((resolve) => fixture.server.close(resolve));
    await fs.rm(temp, { recursive: true, force: true });
  }
});

test("collects direct lesson entries exposed by a module page", async () => {
  const fixture = await fixtureServer();
  const temp = await fs.mkdtemp(path.join(os.tmpdir(), "xuexi-direct-"));
  try {
    const config = {
      module: "测试模块",
      outputRoot: path.join(temp, "output"),
      limit: null,
      entries: [{
        path: ["测试模块", "一课一练", "高中语文", "必修上"],
        navigation: ["测试模块", "一课一练", "高中语文", "必修上"],
        lessons: [{ url: `${fixture.origin}/direct/21?uid=123`, name: "必修上" }],
      }],
    };
    const result = await collect(config, path.join(temp, "work"), { quiet: true, concurrency: 1 });
    assert.equal(result.output.rows.length, 1);
    assert.equal(result.output.rows[0].source, `${fixture.origin}/direct/21`);
    assert.equal(result.output.rows[0].path.join("/"), "测试模块/一课一练/高中语文/必修上");
    assert.equal(result.output.rows[0].images.length, 3);
  } finally {
    await new Promise((resolve) => fixture.server.close(resolve));
    await fs.rm(temp, { recursive: true, force: true });
  }
});

test("resume retries failed lessons and keeps cached detail image numbering", async () => {
  const fixture = await fixtureServer();
  const temp = await fs.mkdtemp(path.join(os.tmpdir(), "xuexi-retry-"));
  try {
    const config = { module: "测试模块", outputRoot: path.join(temp, "output"), entries: [{
      path: ["测试模块", "子模块"], navigation: ["测试模块", "子模块"],
      lessons: [{ url: `${fixture.origin}/direct/21` }, { url: `${fixture.origin}/direct/22` }],
    }] };
    const fetchImpl = async (address, options) => {
      if (String(address).includes("/direct/22") || String(address).endsWith("/21-2.png"))
        return new Response("unavailable", { status: 503 });
      return fetch(address, options);
    };
    const first = await collect(config, path.join(temp, "work"), { quiet: true, concurrency: 1, fetchImpl });
    assert.ok(first.summary.failures > 0);
    const firstDetail = first.output.rows[0].images.find((image) => image.source.endsWith("/21-1.png")).localPath;
    const second = await collect(config, path.join(temp, "work"), { quiet: true, concurrency: 1 });
    assert.equal(second.output.rows.length, 2);
    assert.equal(second.summary.failures, 0);
    const row = second.output.rows.find((item) => item.source.endsWith("/21"));
    assert.equal(row.images.length, 3);
    assert.equal(row.images.find((image) => image.source.endsWith("/21-1.png")).localPath, firstDetail);
    assert.match(row.images.find((image) => image.source.endsWith("/21-2.png")).localPath, /详情图_02\.png$/);
  } finally {
    await new Promise((resolve) => fixture.server.close(resolve));
    await fs.rm(temp, { recursive: true, force: true });
  }
});

test("narrowing scope excludes old checkpoint entries", async () => {
  const fixture = await fixtureServer();
  const temp = await fs.mkdtemp(path.join(os.tmpdir(), "xuexi-scope-"));
  try {
    const config = { module: "测试模块", outputRoot: path.join(temp, "output"), entries: [21, 22].map((id) => ({
      path: ["测试模块", String(id)], navigation: ["测试模块", String(id)],
      lessons: [{ url: `${fixture.origin}/direct/${id}` }],
    })) };
    await collect(config, path.join(temp, "work"), { quiet: true });
    const narrowed = await collect({ ...config, entries: config.entries.slice(1) }, path.join(temp, "work"), { quiet: true });
    assert.equal(narrowed.output.rows.length, 1);
    assert.equal(narrowed.summary.lessons, 1);
    await assert.rejects(() => collect({ ...config, outputRoot: path.join(temp, "another-output") },
      path.join(temp, "work"), { quiet: true }), /Checkpoint module\/output root differs/);
  } finally {
    await new Promise((resolve) => fixture.server.close(resolve));
    await fs.rm(temp, { recursive: true, force: true });
  }
});

test("image requests retry once and do not accept empty response bodies", async () => {
  const fixture = await fixtureServer();
  const temp = await fs.mkdtemp(path.join(os.tmpdir(), "xuexi-image-retry-"));
  try {
    let attempts = 0;
    const config = { module: "测试模块", outputRoot: path.join(temp, "output"), entries: [{
      path: ["测试模块", "子模块"], navigation: ["测试模块", "子模块"],
      lessons: [{ url: `${fixture.origin}/direct/21` }],
    }] };
    const fetchImpl = async (address, options) => {
      if (String(address).endsWith("/21-1.png") && ++attempts === 1)
        return new Response("", { status: 200, headers: { "content-type": "image/png" } });
      return fetch(address, options);
    };
    const result = await collect(config, path.join(temp, "work"), { quiet: true, fetchImpl });
    assert.equal(attempts, 2);
    assert.equal(result.summary.failures, 0);
    assert.equal(result.output.rows[0].images.length, 3);
  } finally {
    await new Promise((resolve) => fixture.server.close(resolve));
    await fs.rm(temp, { recursive: true, force: true });
  }
});
