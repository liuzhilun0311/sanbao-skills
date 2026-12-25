import fs from "node:fs/promises";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { parseCategory, parseLesson } from "./lib/parse.mjs";
import { directoryFor, safeSegment } from "./lib/paths.mjs";

function parseArgs(argv) {
  const args = {};
  for (let index = 2; index < argv.length; index++) {
    const key = argv[index];
    if (!["--config", "--work-dir"].includes(key)) throw new Error(`Unknown option: ${key}`);
    if (!argv[index + 1]) throw new Error(`Missing value: ${key}`);
    args[key.slice(2)] = argv[++index];
  }
  if (!args.config || !args["work-dir"]) throw new Error("Required: --config FILE --work-dir DIRECTORY");
  return args;
}

function validateConfig(config) {
  if (typeof config.module !== "string" || !config.module.trim()) throw new Error("module is required");
  if (typeof config.outputRoot !== "string" || !config.outputRoot.trim()) throw new Error("outputRoot is required");
  if (!Array.isArray(config.entries) || !config.entries.length) throw new Error("entries are required");
  if (config.limit != null && (!Number.isInteger(config.limit) || config.limit < 1)) throw new Error("limit must be a positive integer or null");
  for (const entry of config.entries) {
    if (!Array.isArray(entry.path) || entry.path[0] !== config.module) throw new Error("entry path must start with module");
    if (!Array.isArray(entry.navigation) || !entry.navigation.length) throw new Error("entry navigation is required");
    const hasList = typeof entry.listUrl === "string" && entry.listUrl.trim();
    const hasLessons = Array.isArray(entry.lessons) && entry.lessons.length;
    if (Boolean(hasList) === Boolean(hasLessons)) throw new Error("entry requires exactly one of listUrl or lessons");
    if (hasList) {
      const url = new URL(entry.listUrl);
      if (!/^https?:$/.test(url.protocol)) throw new Error("entry listUrl must use HTTP(S)");
      url.searchParams.delete("uid");
      entry.listUrl = url.href;
    } else {
      entry.lessons = entry.lessons.map((lesson) => {
        if (!lesson || typeof lesson.url !== "string") throw new Error("direct lesson url is required");
        const url = new URL(lesson.url);
        if (!/^https?:$/.test(url.protocol)) throw new Error("direct lesson url must use HTTP(S)");
        url.searchParams.delete("uid");
        return { url: url.href, name: String(lesson.name ?? "").trim() };
      });
    }
  }
}

async function requestText(url, options, fetchImpl) {
  let lastError;
  for (let attempt = 0; attempt < 2; attempt++) {
    try {
      const response = await fetchImpl(url, { ...options, signal: AbortSignal.timeout(30000), headers: { "user-agent": "Mozilla/5.0", ...(options?.headers ?? {}) } });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      return await response.text();
    } catch (error) {
      lastError = error;
      if (attempt === 0) await new Promise((resolve) => setTimeout(resolve, 100));
    }
  }
  throw lastError;
}

function pageUrl(listUrl, page) {
  const url = new URL(listUrl);
  url.searchParams.set("page", String(page));
  url.searchParams.delete("uid");
  return url.href;
}

function lessonUrl(listUrl, id) {
  const url = new URL(listUrl);
  for (const key of ["cat_id", "pid", "page", "op", "uid"]) url.searchParams.delete(key);
  url.searchParams.set("do", "lesson");
  url.searchParams.set("id", String(id));
  return url.href;
}

function entryKeyFor(entry) {
  return JSON.stringify([entry.path, entry.listUrl ?? entry.lessons.map((lesson) => lesson.url)]);
}

function imageExtension(contentType, source) {
  const known = { "image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/gif": ".gif" };
  const type = String(contentType ?? "").split(";")[0].trim().toLowerCase();
  if (known[type]) return known[type];
  const ext = path.extname(new URL(source).pathname).toLowerCase();
  return /^\.(jpe?g|png|webp|gif)$/.test(ext) ? ext.replace(".jpeg", ".jpg") : ".img";
}

async function writeJsonAtomic(target, value) {
  const temp = `${target}.${process.pid}.tmp`;
  await fs.writeFile(temp, JSON.stringify(value, null, 2), "utf8");
  await fs.rename(temp, target);
}

async function loadState(checkpointPath) {
  try {
    return JSON.parse(await fs.readFile(checkpointPath, "utf8"));
  } catch (error) {
    if (error.code !== "ENOENT") throw error;
    return { entries: {}, lessons: [], results: {}, downloadedImages: {}, coverage: {}, failures: [] };
  }
}

async function downloadImages(parsed, lesson, config, state, fetchImpl, registry) {
  const materialDir = directoryFor(config.outputRoot, [...lesson.path, "展示图", safeSegment(parsed.name || lesson.listedName)], registry);
  await fs.mkdir(materialDir, { recursive: true });
  const downloaded = [];
  let detailIndex = 0;
  for (const image of parsed.images) {
    const base = image.type === "封面" ? "封面" : `详情图_${String(++detailIndex).padStart(2, "0")}`;
    const downloadKey = `${lesson.key}|${image.source}`;
    const cached = state.downloadedImages[downloadKey];
    if (cached) {
      try {
        if (!(await fs.stat(cached)).size) throw new Error("Empty cached image");
        downloaded.push({ ...image, localPath: cached });
        continue;
      } catch {}
    }
    try {
      let response, bytes;
      for (let attempt = 0; attempt < 2; attempt++) {
        try {
          response = await fetchImpl(image.source, { signal: AbortSignal.timeout(30000), headers: { "user-agent": "Mozilla/5.0", referer: parsed.source } });
          if (!response.ok) throw new Error(`HTTP ${response.status}`);
          bytes = new Uint8Array(await response.arrayBuffer());
          if (!bytes.length) throw new Error("Empty image response");
          break;
        } catch (error) {
          if (attempt === 1) throw error;
        }
      }
      const ext = imageExtension(response.headers.get("content-type"), image.source);
      const localPath = path.join(materialDir, `${base}${ext}`);
      await fs.writeFile(localPath, bytes);
      state.downloadedImages[downloadKey] = localPath;
      downloaded.push({ ...image, localPath });
    } catch (error) {
      state.failures.push({ type: "image", key: lesson.key, source: image.source, error: String(error.message ?? error) });
    }
  }
  return { imageDir: materialDir, images: downloaded, imageFailures: parsed.images.length - downloaded.length };
}

export async function collect(configInput, workDir, options = {}) {
  const config = structuredClone(configInput);
  validateConfig(config);
  const concurrency = options.concurrency ?? 6;
  if (!Number.isInteger(concurrency) || concurrency < 1) throw new Error("concurrency must be a positive integer");
  const fetchImpl = options.fetchImpl ?? fetch;
  await fs.mkdir(workDir, { recursive: true });
  const checkpointPath = path.join(workDir, "checkpoint.json");
  const outputPath = path.join(workDir, "records.json");
  const state = await loadState(checkpointPath);
  const identity = JSON.stringify([config.module, path.resolve(config.outputRoot)]);
  if (state.identity && state.identity !== identity) throw new Error("Checkpoint module/output root differs; use a new work directory");
  state.identity = identity;
  const registry = new Map();
  let pendingCheckpoint = Promise.resolve();
  const saveCheckpoint = () => {
    pendingCheckpoint = pendingCheckpoint.then(() => writeJsonAtomic(checkpointPath, state));
    return pendingCheckpoint;
  };

  for (const entry of config.entries) {
    directoryFor(config.outputRoot, entry.path, registry);
    const entryKey = entryKeyFor(entry);
    if (state.entries[entryKey]?.complete) continue;
    try {
      const lessons = [];
      if (entry.listUrl) {
        for (let page = 1; ; page++) {
          const text = await requestText(pageUrl(entry.listUrl, page), { headers: { "x-requested-with": "XMLHttpRequest", referer: entry.listUrl } }, fetchImpl);
          const batch = parseCategory(text);
          if (!batch.length) break;
          for (const item of batch) lessons.push({ ...item, path: entry.path, navigation: entry.navigation, listUrl: entry.listUrl });
          if (batch.length < 10) break;
        }
      } else {
        for (const item of entry.lessons) {
          const id = new URL(item.url).searchParams.get("id") || item.url;
          lessons.push({ id, name: item.name, path: entry.path, navigation: entry.navigation, sourceUrl: item.url });
        }
      }
      const unique = [...new Map(lessons.map((item) => [item.sourceUrl ?? item.id, item])).values()];
      state.lessons = state.lessons.filter((item) => item.entryKey !== entryKey);
      state.lessons.push(...unique.map((item) => ({ ...item, entryKey, key: JSON.stringify([entry.path, item.sourceUrl ?? item.id]) })));
      state.entries[entryKey] = { complete: true, path: entry.path, lessons: unique.length };
      await saveCheckpoint();
    } catch (error) {
      state.entries[entryKey] = { complete: false, path: entry.path, error: String(error.message ?? error) };
      state.failures.push({ type: "entry", key: entryKey, error: String(error.message ?? error) });
      await saveCheckpoint();
    }
  }

  const activeEntries = new Set(config.entries.map(entryKeyFor));
  const activeLessons = state.lessons.filter((item) => activeEntries.has(item.entryKey));
  const queue = config.limit == null ? activeLessons : activeLessons.slice(0, config.limit);
  state.failures = state.failures.filter((item) => item.type === "entry"
    ? activeEntries.has(item.key) && !state.entries[item.key]?.complete
    : queue.some((lesson) => lesson.key === item.key));
  let processed = 0;
  let nextIndex = 0;
  await Promise.all(Array.from({ length: concurrency }, async () => {
    while (nextIndex < queue.length) {
      const lesson = queue[nextIndex++];
      const previous = state.results[lesson.key];
      if (previous?.ok && !previous.imageFailures) {
        const present = await Promise.all(previous.images.map(async (image) => {
          try { return (await fs.stat(image.localPath)).size > 0; } catch { return false; }
        }));
        const hadImageFailure = state.failures.some((item) => item.key === lesson.key && item.type === "image");
        if (present.every(Boolean) && !hadImageFailure) { processed++; continue; }
      }
      state.failures = state.failures.filter((item) => item.key !== lesson.key);
      try {
        const source = lesson.sourceUrl ?? lessonUrl(lesson.listUrl, lesson.id);
        const html = await requestText(source, {}, fetchImpl);
        const attachUrl = html.match(/"attachurl"\s*:\s*"([^"]+)"/)?.[1]?.replaceAll("\\/", "/");
        const parsed = parseLesson(html, source, attachUrl || new URL("/", source).href);
        if (!parsed.panLinks.length) throw new Error("No Baidu link found");
        const imageResult = await downloadImages(parsed, lesson, config, state, fetchImpl, registry);
        state.results[lesson.key] = { ok: true, ...parsed, ...imageResult };
      } catch (error) {
        state.results[lesson.key] = { ok: false, error: String(error.message ?? error) };
        state.failures.push({ type: "lesson", key: lesson.key, error: String(error.message ?? error) });
      }
      processed++;
      if (processed % 20 === 0 || processed === queue.length) {
        await saveCheckpoint();
        if (!options.quiet) console.log(`资料页进度 ${processed}/${queue.length}`);
      }
    }
  }));
  await saveCheckpoint();

  const rows = [];
  const coverage = [];
  for (const entry of config.entries) {
    const entryKey = entryKeyFor(entry);
    const lessons = queue.filter((item) => item.entryKey === entryKey);
    let links = 0;
    let images = 0;
    let failed = 0;
    let failedImages = 0;
    for (const lesson of lessons) {
      const result = state.results[lesson.key];
      if (!result?.ok) { failed++; continue; }
      links += result.panLinks.length;
      images += result.images.length;
      failedImages += result.imageFailures ?? 0;
      for (const pan of result.panLinks) rows.push({ path: lesson.path, name: result.name || lesson.name, source: result.source, pan, imageDir: result.imageDir, images: result.images, navigation: lesson.navigation });
    }
    const status = state.entries[entryKey];
    let stateText;
    if (!status?.complete) stateText = `入口读取失败：${status?.error ?? "未知错误"}`;
    else if (config.limit != null && !lessons.length) stateText = "未试采（已达到数量上限）";
    else if (config.limit != null) stateText = `已试采${lessons.length}个资料页、${links}条网盘链接、${images}张图片${failed ? `；${failed}个资料页失败` : ""}`;
    else if (failed) stateText = `已处理，共${lessons.length}个资料页、${links}条网盘链接、${images}张图片；${failed}个资料页失败`;
    else stateText = `已完成，共${lessons.length}个资料页、${links}条网盘链接、${images}张图片`;
    if (failedImages) stateText = stateText.replace("已完成", "已处理") + `；${failedImages}张图片失败`;
    coverage.push({ path: entry.path, state: stateText });
  }
  const output = { module: config.module, rows, coverage, failures: state.failures };
  await writeJsonAtomic(outputPath, output);
  const uniqueImages = new Set(rows.flatMap((row) => row.images.map((image) => image.localPath)));
  return { output, outputPath, checkpointPath, summary: { categories: config.entries.length, lessons: queue.length, records: rows.length, images: uniqueImages.size, failures: state.failures.length, output: outputPath } };
}

if (process.argv[1] && pathToFileURL(path.resolve(process.argv[1])).href === import.meta.url) {
  const args = parseArgs(process.argv);
  const config = JSON.parse(await fs.readFile(args.config, "utf8"));
  const result = await collect(config, path.resolve(args["work-dir"]));
  console.log(JSON.stringify(result.summary));
}

