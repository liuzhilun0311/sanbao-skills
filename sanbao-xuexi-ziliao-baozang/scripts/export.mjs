import fs from "node:fs/promises";
import path from "node:path";
import { createRequire } from "node:module";
import { pathToFileURL } from "node:url";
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
      if (!["--input", "--output-root", "--output", "--node-modules", "--preview-dir"].includes(key)) throw new Error(`Unknown option: ${key}`);
      if (!argv[index + 1] || argv[index + 1].startsWith("--")) throw new Error(`Missing value: ${key}`);
      args[key.slice(2)] = argv[++index];
    }
  }
  if (!args.input || !args["output-root"] || !args["node-modules"]) throw new Error("Required: --input FILE --output-root DIRECTORY --node-modules DIRECTORY");
  return args;
}

async function loadLibrary(nodeModules) {
  const resolver = createRequire(path.join(path.resolve(nodeModules), "..", "artifact-resolver.cjs"));
  return import(pathToFileURL(resolver.resolve("@oai/artifact-tool")).href);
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

function formula(target, label) {
  return `=HYPERLINK("${target.replaceAll('"', '""')}","${label.replaceAll('"', '""')}")`;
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

async function readExisting(SpreadsheetFile, FileBlob, output) {
  const workbook = await SpreadsheetFile.importXlsx(await FileBlob.load(output));
  const sheet = workbook.worksheets.getItem("下载清单");
  const values = sheet.getUsedRange().values;
  if (JSON.stringify(values[0]) !== JSON.stringify(headers)) throw new Error("Existing workbook does not use the required nine columns");
  return values.slice(1).filter((row) => row.some((value) => value !== null && value !== ""));
}

function styleSheet(sheet, columns, rows, widths, tableName) {
  const range = sheet.getRangeByIndexes(0, 0, rows + 1, columns);
  range.format.font = { name: "Arial", size: 11 };
  range.format.wrapText = true;
  range.format.verticalAlignment = "center";
  sheet.getRangeByIndexes(0, 0, 1, columns).format = { fill: "#355744", font: { name: "Arial", size: 11, bold: true, color: "#FFFFFF" }, horizontalAlignment: "center", verticalAlignment: "center", rowHeight: 38, wrapText: true };
  if (rows) sheet.getRangeByIndexes(1, 0, rows, columns).format.rowHeight = 82;
  widths.forEach((width, index) => sheet.getRangeByIndexes(0, index, rows + 1, 1).format.columnWidth = width);
  sheet.tables.add(`A1:${columns === 9 ? "I" : "D"}${rows + 1}`, true, tableName);
  sheet.freezePanes.freezeRows(1);
  sheet.showGridLines = false;
}

export async function exportWorkbook(options) {
  const data = typeof options.input === "string" ? JSON.parse(await fs.readFile(options.input, "utf8")) : options.input;
  if (typeof data.module !== "string" || !data.module.trim()) throw new Error("module is required");
  if (!Array.isArray(data.rows)) throw new Error("rows must be an array");
  const root = path.resolve(options.outputRoot);
  const output = path.resolve(options.output ?? path.join(root, `${safeSegment(data.module)}.xlsx`));
  if (path.dirname(output) !== root) throw new Error("Workbook must be in output root");
  await fs.mkdir(root, { recursive: true });
  const library = await loadLibrary(options.nodeModules);
  const { Workbook, SpreadsheetFile, FileBlob } = library;
  const registry = new Map();
  const unique = new Map();
  let exists = false;
  try { await fs.access(output); exists = true; } catch {}
  if (exists && !options.replace) throw new Error("Output exists; merge verified records first, then use --replace");
  if (exists && options.replace) for (const row of await readExisting(SpreadsheetFile, FileBlob, output)) unique.set(rowKey(row), row);
  for (const row of data.rows) {
    const matrix = matrixFromRecord(data, row, root, registry);
    unique.set(rowKey(matrix), matrix);
  }
  const rows = [...unique.values()];
  if (!rows.length) throw new Error("No verified download rows");

  const coverage = (data.coverage ?? []).map((item) => {
    if (!Array.isArray(item.path) || item.path[0] !== data.module || typeof item.state !== "string") throw new Error("Invalid coverage row");
    return [data.module, item.path.slice(1).join(" / "), directoryFor(root, item.path, registry), item.state];
  });

  const workbook = Workbook.create();
  const sheet = workbook.worksheets.add("下载清单");
  sheet.getRangeByIndexes(0, 0, rows.length + 1, 9).values = [headers, ...rows];
  for (let index = 0; index < rows.length; index++) {
    const targets = [rows[index][5], rows[index][6], fileUrl(rows[index][7]), fileUrl(rows[index][8])];
    const labels = [rows[index][5], rows[index][6], rows[index][7], rows[index][8]];
    for (let offset = 0; offset < 4; offset++) {
      const cell = sheet.getRangeByIndexes(index + 1, offset + 5, 1, 1);
      cell.formulas = [[formula(targets[offset], labels[offset])]];
      cell.format.font.color = "#0563C1";
    }
  }
  styleSheet(sheet, 9, rows.length, [14, 18, 18, 28, 52, 58, 58, 62, 66], "DownloadLinks");
  if (coverage.length) {
    const scope = workbook.worksheets.add("采集范围");
    scope.getRangeByIndexes(0, 0, coverage.length + 1, 4).values = [["模块", "目录", "完整目录路径", "采集状态"], ...coverage];
    for (let index = 0; index < coverage.length; index++) {
      const cell = scope.getRangeByIndexes(index + 1, 2, 1, 1);
      cell.formulas = [[formula(fileUrl(coverage[index][2]), coverage[index][2])]];
      cell.format.font.color = "#0563C1";
    }
    styleSheet(scope, 4, coverage.length, [14, 38, 70, 40], "CollectionScope");
  }
  workbook.recalculate();
  const errors = await workbook.inspect({ kind: "match", searchTerm: "#REF!|#DIV/0!|#VALUE!|#NAME\\?|#N/A|#NUM!|#NULL!|#SPILL!|#CALC!", options: { useRegex: true, maxResults: 20 }, maxChars: 2000, summary: "formula error scan" });
  if (!options.quiet) console.log(errors.ndjson);
  if (errors.ndjson.includes('"kind":"match"')) throw new Error("Workbook contains formula errors");

  if (options.previewDir) {
    await fs.mkdir(options.previewDir, { recursive: true });
    const previews = [["下载清单", `A1:I${Math.min(rows.length + 1, 8)}`], ...(coverage.length ? [["采集范围", `A1:D${Math.min(coverage.length + 1, 8)}`]] : [])];
    for (const [name, range] of previews) {
      const image = await workbook.render({ sheetName: name, range, scale: 1, format: "png" });
      await fs.writeFile(path.join(options.previewDir, `${name}.png`), new Uint8Array(await image.arrayBuffer()));
    }
  }

  const physicalDirectories = new Set([...rows.flatMap((row) => [row[7], row[8]]), ...coverage.map((row) => row[2])]);
  for (const physical of physicalDirectories) await fs.mkdir(physical, { recursive: true });
  const temp = path.join(root, `.${path.basename(output)}.${process.pid}.tmp.xlsx`);
  let actualOutput = output;
  try {
    await (await SpreadsheetFile.exportXlsx(workbook)).save(temp);
    const saved = await SpreadsheetFile.importXlsx(await FileBlob.load(temp));
    const savedSheet = saved.worksheets.getItem("下载清单");
    const actual = savedSheet.getRangeByIndexes(0, 0, rows.length + 1, 9).values;
    if (JSON.stringify(actual) !== JSON.stringify([headers, ...rows])) throw new Error("Saved values mismatch");
    const formulas = savedSheet.getRangeByIndexes(1, 5, rows.length, 4).formulas;
    if (formulas.some((row) => row.some((value) => !String(value).startsWith("=HYPERLINK(")))) throw new Error("Saved hyperlink missing");
    try {
      await fs.rename(temp, output);
    } catch (error) {
      if (!["EPERM", "EBUSY", "EEXIST"].includes(error.code)) throw error;
      actualOutput = await publishUpdate(temp, output);
    }
  } finally {
    await fs.rm(temp, { force: true });
    await fs.rm(`${temp}.inspect.ndjson`, { force: true });
  }
  return { output: actualOutput, records: rows.length, hyperlinks: rows.length * 4, directories: physicalDirectories.size, verified: true };
}

if (process.argv[1] && pathToFileURL(path.resolve(process.argv[1])).href === import.meta.url) {
  const args = parseArgs(process.argv);
  const result = await exportWorkbook({ input: args.input, outputRoot: args["output-root"], output: args.output, nodeModules: args["node-modules"], previewDir: args["preview-dir"], replace: args.replace });
  console.log(JSON.stringify(result));
}

