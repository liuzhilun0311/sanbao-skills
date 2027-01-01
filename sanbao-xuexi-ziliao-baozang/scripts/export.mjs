import fs from "node:fs/promises";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { spawn } from "node:child_process";
import { directoryFor, fileUrl, safeSegment } from "./lib/paths.mjs";

export async function publishUpdate(temp, output) {
  const parsed = path.parse(output);
  for (let index = 1; ; index++) {
    const destination = path.join(parsed.dir, `${parsed.name}_更新${index === 1 ? "" : `_${index}`}${parsed.ext}`);
    try {
      await fs.copyFile(temp, destination, fs.constants.COPYFILE_EXCL);
      await fs.rm(temp);
      return destination;
    } catch (error) {
      if (error.code !== "EEXIST") throw error;
    }
  }
}

export const headers = ["模块", "一级目录", "二级目录", "三级目录", "资料名称", "小程序资料页", "百度网盘链接（含提取码）", "完整目录路径", "图片路径"];

function parseArgs(argv) {
  const args = {};
  for (let index = 2; index < argv.length; index++) {
    const key = argv[index];
    if (key === "--replace") args.replace = true;
    else {
      if (!["--input", "--output-root", "--output", "--preview-dir", "--python"].includes(key)) throw new Error(`Unknown option: ${key}`);
      if (!argv[index + 1] || argv[index + 1].startsWith("--")) throw new Error(`Missing value: ${key}`);
      args[key.slice(2)] = argv[++index];
    }
  }
  if (!args.input || !args["output-root"]) throw new Error("Required: --input FILE --output-root DIRECTORY");
  return args;
}

function httpUrl(value, label) {
  const url = new URL(value);
  if (!/^https?:$/.test(url.protocol)) throw new Error(`${label} must use HTTP(S)`);
  return url.href;
}

function panUrl(value) {
  const url = new URL(value);
  if (url.protocol !== "https:" || url.hostname !== "pan.baidu.com" || !url.pathname.startsWith("/s/")) throw new Error("Expected a real Baidu share URL");
  return url.href;
}

function matrixFromRecord(data, row, root, registry) {
  if (!Array.isArray(row.path) || row.path.length < 2 || row.path[0] !== data.module) throw new Error("Row path must start with module");
  if (typeof row.name !== "string" || !row.name.trim()) throw new Error("Row name is required");
  const source = httpUrl(row.source, "source");
  const pan = panUrl(row.pan);
  const directory = directoryFor(root, row.path, registry);
  const imageDir = row.imageDir ? path.resolve(row.imageDir) : path.join(directory, "展示图", safeSegment(row.name));
  return [data.module, row.path[1] ?? "", row.path[2] ?? "", row.path.slice(3).join(" / "), row.name.trim(), source, pan, directory, imageDir];
}

function rowKey(row) {
  return JSON.stringify([row[7], row[5], row[6]]);
}

export function portableWorkbook(request, python) {
  return new Promise((resolve, reject) => {
    const command = python || process.env.SANBAO_PYTHON || (process.platform === "win32" ? "python" : "python3");
    const child = spawn(command, [fileURLToPath(new URL("./workbook.py", import.meta.url))], {stdio: ["pipe", "pipe", "pipe"]});
    let output = "", errors = "";
    child.stdout.setEncoding("utf8").on("data", value => { output += value; });
    child.stderr.setEncoding("utf8").on("data", value => { errors += value; });
    child.on("error", reject);
    child.stdin.on("error", reject);
    child.on("close", code => {
      if (code) return reject(new Error(`Workbook adapter failed; requires Python and openpyxl: ${errors.trim()}`));
      try { resolve(JSON.parse(output)); } catch (error) { reject(error); }
    });
    child.stdin.end(JSON.stringify(request));
  });
}

async function exportPortable(options, data, root, output) {
  const registry = new Map(), unique = new Map();
  let exists = false;
  try { await fs.access(output); exists = true; } catch {}
  if (exists && !options.replace) throw new Error("Output exists; merge verified records first, then use --replace");
  if (exists) {
    const saved = await portableWorkbook({action: "read", path: output}, options.python);
    if (JSON.stringify(saved.values[0]) !== JSON.stringify(headers)) throw new Error("Existing workbook does not use the required nine columns");
    for (const row of saved.values.slice(1)) if (row.some(value => value !== "")) unique.set(rowKey(row), row);
  }
  for (const row of data.rows) {
    const matrix = matrixFromRecord(data, row, root, registry);
    unique.set(rowKey(matrix), matrix);
  }
  const rows = [...unique.values()];
  if (!rows.length) throw new Error("No verified download rows");
  const coverage = (data.coverage ?? []).map(item => {
    if (!Array.isArray(item.path) || item.path[0] !== data.module || typeof item.state !== "string") throw new Error("Invalid coverage row");
    return [data.module, item.path.slice(1).join(" / "), directoryFor(root, item.path, registry), item.state];
  });
  const sheets = [{name: "下载清单", table: "DownloadLinks", values: [headers, ...rows],
    widths: [14, 18, 18, 28, 52, 58, 58, 62, 66], links: rows.flatMap((row, index) =>
      [row[5], row[6], fileUrl(row[7]), fileUrl(row[8])].map((target, offset) => ({row: index + 2, col: offset + 6, target})))}];
  if (coverage.length) sheets.push({name: "采集范围", table: "CollectionScope",
    values: [["模块", "目录", "完整目录路径", "采集状态"], ...coverage], widths: [14, 38, 70, 40],
    links: coverage.map((row, index) => ({row: index + 2, col: 3, target: fileUrl(row[2])}))});
  const directories = new Set([...rows.flatMap(row => [row[7], row[8]]), ...coverage.map(row => row[2])]);
  for (const directory of directories) await fs.mkdir(directory, {recursive: true});
  const temp = path.join(root, `.${path.basename(output)}.${process.pid}.tmp.xlsx`);
  let actualOutput = output, result;
  try {
    result = await portableWorkbook({action: "write", output: temp, sheets, preview_dir: options.previewDir}, options.python);
    try { await fs.rename(temp, output); }
    catch (error) {
      if (!["EPERM", "EBUSY", "EEXIST"].includes(error.code)) throw error;
      actualOutput = await publishUpdate(temp, output);
    }
  } finally { await fs.rm(temp, {force: true}); }
  return {output: actualOutput, records: rows.length, hyperlinks: rows.length * 4,
    directories: directories.size, verified: result.verified, previews: result.previews};
}

export async function exportWorkbook(options) {
  const data = typeof options.input === "string" ? JSON.parse(await fs.readFile(options.input, "utf8")) : options.input;
  if (typeof data.module !== "string" || !data.module.trim()) throw new Error("module is required");
  if (!Array.isArray(data.rows)) throw new Error("rows must be an array");
  const root = path.resolve(options.outputRoot);
  const output = path.resolve(options.output ?? path.join(root, `${safeSegment(data.module)}.xlsx`));
  if (path.dirname(output) !== root) throw new Error("Workbook must be in output root");
  await fs.mkdir(root, { recursive: true });
  return exportPortable(options, data, root, output);
}

if (process.argv[1] && pathToFileURL(path.resolve(process.argv[1])).href === import.meta.url) {
  const args = parseArgs(process.argv);
  const result = await exportWorkbook({ input: args.input, outputRoot: args["output-root"], output: args.output, previewDir: args["preview-dir"], python: args.python, replace: args.replace });
  console.log(JSON.stringify(result));
}

