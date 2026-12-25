#!/usr/bin/env node

import fsSync from "node:fs";
import fs from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { randomUUID } from "node:crypto";
import { requestImageJSON } from "./request-controls.mjs";
import { lookupActualCost, buildCostSummary, formatCostSummary } from "./cost-summary.mjs";
import { imageDimensions } from "./image-info.mjs";

const DEFAULT_MODEL = "gpt-image-2.5-flare";
const DEFAULT_BASE_URL = "";
const DEFAULT_TIMEOUT_MS = 240_000;
const DEFAULT_N = 1;
const DEFAULT_RESOLUTION = "1k";
const DEFAULT_ASPECT_RATIO = "1:1";
const DEFAULT_MODE = "current";
const DEFAULT_CURRENT_QUALITY = "low";
const DEFAULT_MAX_RETRIES = 2;
const DEFAULT_MIN_INTERVAL_MS = 0;
const MAX_REFERENCE_IMAGES = 16;
const MAX_REFERENCE_IMAGE_BYTES = 10 * 1024 * 1024;
const SUPPORTED_MODES = new Set(["current", "official-compatible"]);
const MODEL_GPT_IMAGE_2 = "gpt-image-2";
const MODEL_FLARE = "gpt-image-2.5-flare";
const MODEL_SUNBURST = "gpt-image-2.5-sunburst";
const SUPPORTED_MODELS = new Set([MODEL_GPT_IMAGE_2, MODEL_FLARE, MODEL_SUNBURST]);
const SUPPORTED_QUALITIES = new Set(["auto", "low", "medium", "high", "xhigh", "max"]);
const LEGACY_QUALITIES = new Set(["auto", "low", "medium", "high"]);
const SUPPORTED_BACKGROUNDS = new Set(["auto", "opaque", "transparent"]);
const SUPPORTED_OUTPUT_FORMATS = new Set(["png", "jpeg", "webp"]);
const SUPPORTED_MODERATION = new Set(["auto", "low"]);
const SUPPORTED_RESOLUTIONS = new Set(["1k", "2k", "4k"]);
const SUPPORTED_ASPECT_RATIOS = new Set([
  "1:1",
  "3:2",
  "2:3",
  "4:3",
  "3:4",
  "5:4",
  "4:5",
  "16:9",
  "9:16",
  "2:1",
  "1:2",
  "21:9",
  "9:21",
]);
const OFFICIAL_PRESET_SIZES = new Map([
  ["1k|1:1", "1024x1024"],
  ["1k|3:2", "1536x1024"],
  ["1k|2:3", "1024x1536"],
  ["2k|1:1", "2048x2048"],
  ["2k|16:9", "2048x1152"],
  ["4k|16:9", "3840x2160"],
  ["4k|9:16", "2160x3840"],
]);
const IMAGE_MIME_BY_EXT = new Map([
  [".png", "image/png"],
  [".jpg", "image/jpeg"],
  [".jpeg", "image/jpeg"],
  [".webp", "image/webp"],
  [".gif", "image/gif"],
  [".bmp", "image/bmp"],
  [".avif", "image/avif"],
  [".heic", "image/heic"],
  [".heif", "image/heif"],
  [".tif", "image/tiff"],
  [".tiff", "image/tiff"],
]);
const SUPPORTED_REFERENCE_IMAGE_MIME_TYPES = new Set(IMAGE_MIME_BY_EXT.values());

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const DOTENV_PATH = path.resolve(__dirname, "../config/.env");
const privateValues = new Set();

function redactText(value) {
  let text = String(value);
  for (const secret of privateValues) text = text.split(secret).join("[redacted]");
  return text;
}

function redactRecord(value) {
  if (typeof value === "string") return redactText(value);
  if (Array.isArray(value)) return value.map(redactRecord);
  if (value && typeof value === "object") {
    return Object.fromEntries(Object.entries(value).map(([key, item]) => [
      key, /api[_-]?key|authorization|access[_-]?token|secret/i.test(key) ? "[redacted]" : redactRecord(item),
    ]));
  }
  return value;
}

// Upstream errors and metadata can echo credentials; sanitize every text output.
for (const method of ["log", "error", "warn"]) {
  const original = console[method].bind(console);
  console[method] = (...values) => original(...values.map((value) =>
    typeof value === "string" ? redactText(value) : redactRecord(value)));
}

function nowText() {
  return new Date().toTimeString().slice(0, 8);
}

function timestampText() {
  const now = new Date();
  const pad = (value) => String(value).padStart(2, "0");
  return [
    now.getFullYear(),
    pad(now.getMonth() + 1),
    pad(now.getDate()),
    "_",
    pad(now.getHours()),
    pad(now.getMinutes()),
    pad(now.getSeconds()),
  ].join("");
}

function printHelp() {
  console.log(`用法:
  node gpt-image2.mjs [prompt]
  node gpt-image2.mjs --prompt "提示词"

可选参数:
  -p, --prompt <text>      提示词，优先级高于位置参数
  -m, --model <name>       模型名：gpt-image-2.5-flare（默认，更快）、gpt-image-2.5-sunburst（更精细）、gpt-image-2
  -n <count>               生成张数，默认读取 .env 的 GPT_IMAGE2_N，未设置则 ${DEFAULT_N}
  -i, --image <path>       参考图路径，可重复传入；有参考图时固定输出 1 张
  --reference <path>       --image 的别名
  --reference-image <path> --image 的别名
  --mode <current|official-compatible>
                            内部请求模式，默认读取 .env 的 GPT_IMAGE2_MODE，未设置则 ${DEFAULT_MODE}
  --resolution <1k|2k|4k>  分辨率；未指定时默认读取 .env 的 GPT_IMAGE2_RESOLUTION，未设置则 ${DEFAULT_RESOLUTION.toUpperCase()}
  --aspect-ratio <ratio>   宽高比，例如 1:1、16:9、9:16；未指定时默认读取 .env 的 GPT_IMAGE2_ASPECT_RATIO，未设置则 ${DEFAULT_ASPECT_RATIO}
  --quality <auto|low|medium|high|xhigh|max>
                            默认画图通道未指定时使用 low；xhigh/max 仅 flare/sunburst
  --background <auto|opaque|transparent>
                            透明底仅 flare/sunburst，且需 png 或 webp
  --output-format <png|jpeg|webp>
  --output-compression <0-100>
                            仅 jpeg/webp
  --moderation <auto|low>  审核强度，未指定则不传
  --base-url <url>         接口地址，读取 config/.env 的 GPT_IMAGE2_BASE_URL；未配置时停止
  --api-key <key>          API Key，默认读取 .env 的 GPT_IMAGE2_API_KEY
  --out-dir <path>         输出目录，默认读取 .env 的 GPT_IMAGE2_OUT_DIR，未设置则 ./image2_output
  --timeout-ms <number>    请求超时毫秒数，默认读取 .env 的 GPT_IMAGE2_TIMEOUT_MS，未设置则 ${DEFAULT_TIMEOUT_MS}
  --max-retries <0-10>     仅对 429 限流重试，默认 ${DEFAULT_MAX_RETRIES} 次；不自动重发超时或 5xx 请求
  --min-interval-ms <ms>  相同通道和密钥的本机请求启动间隔，默认 ${DEFAULT_MIN_INTERVAL_MS}（关闭）；不代表账户额度
  --show-cost             图片后附模型、分辨率、质量、输入/输出 token、实际生图费用
  --no-cost               本次不查询或显示费用摘要
  --cost-lookup-cli <path> 只读费用查询工具路径（内部配置）
  --dry-run                只打印将要请求的 URL 和请求形态，不调用接口、不扣费
  --execution-config <path> 使用本任务已校验的非敏感参数快照，覆盖环境中的作图默认值
  --check-config           只校验本机配置并显示非敏感默认值，不发送请求
  -h, --help               显示帮助
`);
}

function loadDotEnv(filePath) {
  if (!fsSync.existsSync(filePath)) {
    return {};
  }

  const content = fsSync.readFileSync(filePath, "utf8");
  const env = {};

  for (const rawLine of content.split(/\r?\n/)) {
    const line = rawLine.trim();
    if (!line || line.startsWith("#")) {
      continue;
    }

    const splitIndex = line.indexOf("=");
    if (splitIndex === -1) {
      continue;
    }

    const key = line.slice(0, splitIndex).trim();
    let value = line.slice(splitIndex + 1).trim();
    if (!key) {
      continue;
    }

    const hasWrappedQuotes =
      (value.startsWith('"') && value.endsWith('"')) ||
      (value.startsWith("'") && value.endsWith("'"));
    if (hasWrappedQuotes) {
      value = value.slice(1, -1);
    }

    env[key] = value;
  }

  return env;
}

function parsePositiveInt(value, name) {
  const raw = String(value ?? "").trim();
  const parsed = Number(raw);
  if (!/^\d+$/.test(raw) || !Number.isSafeInteger(parsed) || parsed <= 0) {
    throw new Error(`${name} 必须是正整数`);
  }
  return parsed;
}

function parseNonnegativeInt(value, name, max = Number.MAX_SAFE_INTEGER) {
  const raw = String(value ?? "").trim();
  const parsed = Number(raw);
  if (!/^\d+$/.test(raw) || !Number.isSafeInteger(parsed) || parsed > max) {
    throw new Error(`${name} 必须是 0 到 ${max} 的整数`);
  }
  return parsed;
}

function parseBoolean(value, name) {
  const raw = String(value ?? "").trim().toLowerCase();
  if (["true", "1", "yes", "on"].includes(raw)) return true;
  if (["false", "0", "no", "off", ""].includes(raw)) return false;
  throw new Error(`${name} 必须是 true 或 false`);
}

function normalizeOptionalResolution(value, name) {
  const normalized = String(value || "").trim().toLowerCase();
  if (!normalized) {
    return "";
  }
  if (!SUPPORTED_RESOLUTIONS.has(normalized)) {
    throw new Error(`${name} 只能是 1k、2k 或 4k`);
  }
  return normalized;
}

function normalizeOptionalAspectRatio(value, name) {
  const normalized = String(value || "").trim();
  if (!normalized) {
    return "";
  }
  if (!SUPPORTED_ASPECT_RATIOS.has(normalized)) {
    throw new Error(`${name} 不支持: ${normalized}`);
  }
  return normalized;
}

function normalizeMode(value, name) {
  const raw = String(value || "").trim().toLowerCase();
  const normalized = raw === "openai" || raw === "official" || raw === "openai-compatible"
    ? "official-compatible"
    : raw;
  if (!normalized) {
    return DEFAULT_MODE;
  }
  if (!SUPPORTED_MODES.has(normalized)) {
    throw new Error(`${name} 只能是 current 或 official-compatible`);
  }
  return normalized;
}

function normalizeOptionalQuality(value, name) {
  const normalized = String(value || "").trim().toLowerCase();
  if (!normalized) {
    return "";
  }
  if (!SUPPORTED_QUALITIES.has(normalized)) {
    throw new Error(`${name} 只能是 auto、low、medium、high、xhigh 或 max`);
  }
  return normalized;
}

function isExactGPTImage2(model) {
  return String(model || "").trim().toLowerCase() === MODEL_GPT_IMAGE_2;
}

function normalizeModel(value, name) {
  const raw = String(value || "").trim().toLowerCase();
  if (!raw) {
    return DEFAULT_MODEL;
  }
  if (raw === "flare" || raw === "gpt-image-2.5") {
    return MODEL_FLARE;
  }
  if (raw === "sunburst") {
    return MODEL_SUNBURST;
  }
  if (SUPPORTED_MODELS.has(raw)) {
    return raw;
  }
  if (raw.startsWith(`${MODEL_FLARE}-`) || raw.startsWith(`${MODEL_SUNBURST}-`)) {
    return raw;
  }
  throw new Error(`${name} 只能是 gpt-image-2.5-flare、gpt-image-2.5-sunburst 或 gpt-image-2`);
}

function assertQualityForModel(quality, model) {
  if (!quality) {
    return;
  }
  if (isExactGPTImage2(model) && !LEGACY_QUALITIES.has(quality)) {
    throw new Error("旧模型不支持超高/最高画质，请改用更快的 flare、更精细的 sunburst，或把画质降到 high");
  }
}

function normalizeOptionalBackground(value, name) {
  const normalized = String(value || "").trim().toLowerCase();
  if (!normalized) {
    return "";
  }
  if (!SUPPORTED_BACKGROUNDS.has(normalized)) {
    throw new Error(`${name} 只能是 auto、opaque 或 transparent`);
  }
  return normalized;
}

function normalizeOptionalOutputFormat(value, name) {
  let normalized = String(value || "").trim().toLowerCase();
  if (!normalized) {
    return "";
  }
  if (normalized === "jpg") {
    normalized = "jpeg";
  }
  if (!SUPPORTED_OUTPUT_FORMATS.has(normalized)) {
    throw new Error(`${name} 只能是 png、jpeg 或 webp`);
  }
  return normalized;
}

function normalizeOptionalModeration(value, name) {
  const normalized = String(value || "").trim().toLowerCase();
  if (!normalized) {
    return "";
  }
  if (!SUPPORTED_MODERATION.has(normalized)) {
    throw new Error(`${name} 只能是 auto 或 low`);
  }
  return normalized;
}

function normalizeOptionalOutputCompression(value, name) {
  const raw = String(value ?? "").trim();
  if (!raw) {
    return "";
  }
  return parseNonnegativeInt(raw, name, 100);
}

function resolveOutputOptions(options) {
  const model = normalizeModel(options.model, "--model");
  const quality = options.quality;
  const background = options.background;
  let outputFormat = options.outputFormat;
  const outputCompression = options.outputCompression;
  const moderation = options.moderation;

  assertQualityForModel(quality, model);

  if (background === "transparent") {
    if (isExactGPTImage2(model)) {
      throw new Error("旧模型不支持透明底，请改用更快的 flare 或更精细的 sunburst");
    }
    if (!outputFormat) {
      outputFormat = "png";
    }
    if (outputFormat === "jpeg") {
      throw new Error("透明底只能用 png 或 webp，不能用 jpeg");
    }
  }

  if (outputCompression !== "" && outputCompression != null) {
    if (!outputFormat || outputFormat === "png") {
      throw new Error("output_compression 只能用于 jpeg 或 webp");
    }
  }

  return {
    ...options,
    model,
    quality,
    background,
    outputFormat,
    outputCompression,
    moderation,
  };
}

function applyOptionalImageFields(requestBody, options) {
  if (options.quality) {
    requestBody.quality = options.quality;
  }
  if (options.background) {
    requestBody.background = options.background;
  }
  if (options.outputFormat) {
    requestBody.output_format = options.outputFormat;
  }
  if (options.outputCompression !== "" && options.outputCompression != null) {
    requestBody.output_compression = options.outputCompression;
  }
  if (options.moderation) {
    requestBody.moderation = options.moderation;
  }
  return requestBody;
}

function greatestCommonDivisor(a, b) {
  let x = Math.abs(a);
  let y = Math.abs(b);
  while (y !== 0) {
    const next = x % y;
    x = y;
    y = next;
  }
  return x;
}

function leastCommonMultiple(a, b) {
  if (a <= 0 || b <= 0) {
    return 0;
  }
  return Math.floor((a / greatestCommonDivisor(a, b)) * b);
}

function resolveOfficialImageSize(resolution, aspectRatio) {
  const normalizedResolution = normalizeOptionalResolution(resolution || DEFAULT_RESOLUTION, "--resolution");
  const normalizedRatio = normalizeOptionalAspectRatio(aspectRatio || DEFAULT_ASPECT_RATIO, "--aspect-ratio");
  const preset = OFFICIAL_PRESET_SIZES.get(`${normalizedResolution}|${normalizedRatio}`);
  if (preset) {
    return preset;
  }

  const parts = normalizedRatio.split(":").map((part) => Number.parseInt(part, 10));
  if (parts.length !== 2 || parts.some((part) => !Number.isInteger(part) || part <= 0)) {
    throw new Error(`不支持的宽高比: ${normalizedRatio}`);
  }
  let [rawW, rawH] = parts;
  let ratioValue = rawW / rawH;
  if (ratioValue < 1) {
    ratioValue = 1 / ratioValue;
  }
  if (ratioValue > 3) {
    throw new Error(`不支持的宽高比: ${normalizedRatio}`);
  }

  const targetPixelsByResolution = {
    "1k": 1_048_576,
    "2k": 4_194_304,
    "4k": 8_294_400,
  };
  const reducedDivisor = greatestCommonDivisor(rawW, rawH);
  const ratioW = rawW / reducedDivisor;
  const ratioH = rawH / reducedDivisor;
  const widthStep = 16 / greatestCommonDivisor(ratioW, 16);
  const heightStep = 16 / greatestCommonDivisor(ratioH, 16);
  const unit = leastCommonMultiple(widthStep, heightStep);
  if (unit <= 0) {
    throw new Error(`不支持的宽高比: ${normalizedRatio}`);
  }
  const maxScaleBySide = Math.min(3840 / ratioW, 3840 / ratioH);
  const maxScaleByPixels = Math.sqrt(targetPixelsByResolution[normalizedResolution] / (ratioW * ratioH));
  const maxScale = Math.min(maxScaleBySide, maxScaleByPixels);
  const scale = Math.floor(maxScale / unit) * unit;
  if (scale <= 0) {
    throw new Error(`不支持的宽高比: ${normalizedRatio}`);
  }
  const width = ratioW * scale;
  const height = ratioH * scale;
  const pixels = width * height;
  if (pixels < 655_360 || pixels > 8_294_400) {
    throw new Error(`不支持的分辨率/宽高比组合: ${normalizedResolution} ${normalizedRatio}`);
  }
  return `${width}x${height}`;
}

function resolveOutputDir(outDir) {
  return path.isAbsolute(outDir) ? outDir : path.resolve(process.cwd(), outDir);
}

function resolveInputPath(inputPath) {
  return path.isAbsolute(inputPath) ? inputPath : path.resolve(process.cwd(), inputPath);
}

function parseArgs(argv, dotenvConfig) {
  const configIndex = argv.indexOf("--execution-config");
  let taskDefaults = {};
  const taskKeys = new Set([
    "GPT_IMAGE2_MODEL", "GPT_IMAGE2_N", "GPT_IMAGE2_MODE", "GPT_IMAGE2_RESOLUTION",
    "GPT_IMAGE2_ASPECT_RATIO", "GPT_IMAGE2_QUALITY", "GPT_IMAGE2_BACKGROUND",
    "GPT_IMAGE2_OUTPUT_FORMAT", "GPT_IMAGE2_OUTPUT_COMPRESSION",
    "GPT_IMAGE2_MODERATION", "GPT_IMAGE2_SHOW_COST",
  ]);
  if (configIndex !== -1) {
    const configPath = argv[configIndex + 1];
    if (!configPath || configPath.startsWith("-")) throw new Error("--execution-config requires a file");
    const config = JSON.parse(fsSync.readFileSync(configPath, "utf8").replace(/^\uFEFF/, ""));
    if (config.schema_version !== 1 || !config.request_defaults ||
        typeof config.request_defaults !== "object" || Array.isArray(config.request_defaults) ||
        Object.keys(config.request_defaults).some(key => !taskKeys.has(key))) {
      throw new Error("Invalid non-secret execution configuration");
    }
    taskDefaults = config.request_defaults;
    if ([...taskKeys].some(key => !Object.hasOwn(taskDefaults, key)) ||
        Object.values(taskDefaults).some(value =>
          !["string", "number", "boolean"].includes(typeof value))) {
      throw new Error("Execution configuration must resolve every supported request default");
    }
    argv = [...argv.slice(0, configIndex), ...argv.slice(configIndex + 2)];
  }
  const taskValue = (key, fallback) => Object.hasOwn(taskDefaults, key)
    ? String(taskDefaults[key]) : fallback;
  let promptFlag = null;
  const positionals = [];
  const options = {
    model: normalizeModel(
      taskValue("GPT_IMAGE2_MODEL", process.env.GPT_IMAGE2_MODEL || dotenvConfig.GPT_IMAGE2_MODEL || DEFAULT_MODEL),
      "GPT_IMAGE2_MODEL",
    ),
    n: parsePositiveInt(
      taskValue("GPT_IMAGE2_N", process.env.GPT_IMAGE2_N || dotenvConfig.GPT_IMAGE2_N || String(DEFAULT_N)),
      "GPT_IMAGE2_N",
    ),
    mode: normalizeMode(
      taskValue("GPT_IMAGE2_MODE", process.env.GPT_IMAGE2_MODE ||
        dotenvConfig.GPT_IMAGE2_MODE ||
        DEFAULT_MODE),
      "GPT_IMAGE2_MODE",
    ),
    resolution: normalizeOptionalResolution(
      taskValue("GPT_IMAGE2_RESOLUTION", process.env.GPT_IMAGE2_RESOLUTION ||
        dotenvConfig.GPT_IMAGE2_RESOLUTION ||
        DEFAULT_RESOLUTION),
      "GPT_IMAGE2_RESOLUTION",
    ),
    aspectRatio: normalizeOptionalAspectRatio(
      taskValue("GPT_IMAGE2_ASPECT_RATIO", process.env.GPT_IMAGE2_ASPECT_RATIO ||
        dotenvConfig.GPT_IMAGE2_ASPECT_RATIO ||
        DEFAULT_ASPECT_RATIO),
      "GPT_IMAGE2_ASPECT_RATIO",
    ),
    quality: normalizeOptionalQuality(
      taskValue("GPT_IMAGE2_QUALITY", process.env.GPT_IMAGE2_QUALITY || dotenvConfig.GPT_IMAGE2_QUALITY || ""),
      "GPT_IMAGE2_QUALITY",
    ),
    background: normalizeOptionalBackground(
      taskValue("GPT_IMAGE2_BACKGROUND", process.env.GPT_IMAGE2_BACKGROUND || dotenvConfig.GPT_IMAGE2_BACKGROUND || ""),
      "GPT_IMAGE2_BACKGROUND",
    ),
    outputFormat: normalizeOptionalOutputFormat(
      taskValue("GPT_IMAGE2_OUTPUT_FORMAT", process.env.GPT_IMAGE2_OUTPUT_FORMAT || dotenvConfig.GPT_IMAGE2_OUTPUT_FORMAT || ""),
      "GPT_IMAGE2_OUTPUT_FORMAT",
    ),
    outputCompression: normalizeOptionalOutputCompression(
      taskValue("GPT_IMAGE2_OUTPUT_COMPRESSION", process.env.GPT_IMAGE2_OUTPUT_COMPRESSION || dotenvConfig.GPT_IMAGE2_OUTPUT_COMPRESSION || ""),
      "GPT_IMAGE2_OUTPUT_COMPRESSION",
    ),
    moderation: normalizeOptionalModeration(
      taskValue("GPT_IMAGE2_MODERATION", process.env.GPT_IMAGE2_MODERATION || dotenvConfig.GPT_IMAGE2_MODERATION || ""),
      "GPT_IMAGE2_MODERATION",
    ),
    baseUrl:
      process.env.GPT_IMAGE2_BASE_URL || dotenvConfig.GPT_IMAGE2_BASE_URL || DEFAULT_BASE_URL,
    apiKey: process.env.GPT_IMAGE2_API_KEY || dotenvConfig.GPT_IMAGE2_API_KEY || "",
    outDir: resolveOutputDir(
      process.env.GPT_IMAGE2_OUT_DIR || dotenvConfig.GPT_IMAGE2_OUT_DIR || "./image2_output",
    ),
    timeoutMs: parsePositiveInt(
      process.env.GPT_IMAGE2_TIMEOUT_MS ||
        dotenvConfig.GPT_IMAGE2_TIMEOUT_MS ||
        String(DEFAULT_TIMEOUT_MS),
      "GPT_IMAGE2_TIMEOUT_MS",
    ),
    maxRetries: parseNonnegativeInt(
      process.env.GPT_IMAGE2_MAX_RETRIES ?? dotenvConfig.GPT_IMAGE2_MAX_RETRIES ?? DEFAULT_MAX_RETRIES,
      "GPT_IMAGE2_MAX_RETRIES", 10,
    ),
    minIntervalMs: parseNonnegativeInt(
      process.env.GPT_IMAGE2_MIN_INTERVAL_MS ?? dotenvConfig.GPT_IMAGE2_MIN_INTERVAL_MS ?? DEFAULT_MIN_INTERVAL_MS,
      "GPT_IMAGE2_MIN_INTERVAL_MS", 3_600_000,
    ),
    showCost: parseBoolean(
      taskValue("GPT_IMAGE2_SHOW_COST", process.env.GPT_IMAGE2_SHOW_COST ?? dotenvConfig.GPT_IMAGE2_SHOW_COST ?? false),
      "GPT_IMAGE2_SHOW_COST",
    ),
    costLookupCLI: process.env.GPT_IMAGE2_COST_LOOKUP_CLI || dotenvConfig.GPT_IMAGE2_COST_LOOKUP_CLI || "",
    dryRun: false,
    images: [],
  };

  const readValue = (index, arg) => {
    const value = argv[index + 1];
    if (!value || value.startsWith("-")) {
      throw new Error(`${arg} 需要一个值`);
    }
    return value;
  };

  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i];

    if (arg === "-h" || arg === "--help") {
      printHelp();
      process.exit(0);
    }

    if (arg === "-p" || arg === "--prompt") {
      promptFlag = readValue(i, arg);
      i += 1;
      continue;
    }

    if (arg === "-m" || arg === "--model") {
      options.model = normalizeModel(readValue(i, arg), arg);
      i += 1;
      continue;
    }

    if (arg === "--mode") {
      options.mode = normalizeMode(readValue(i, arg), arg);
      i += 1;
      continue;
    }

    if (arg === "-n") {
      options.n = parsePositiveInt(readValue(i, arg), "-n");
      i += 1;
      continue;
    }

    if (arg === "-i" || arg === "--image" || arg === "--reference" || arg === "--reference-image") {
      options.images.push(resolveInputPath(readValue(i, arg)));
      i += 1;
      continue;
    }

    if (arg === "--resolution") {
      options.resolution = normalizeOptionalResolution(readValue(i, arg), "--resolution");
      i += 1;
      continue;
    }

    if (arg === "--aspect-ratio") {
      options.aspectRatio = normalizeOptionalAspectRatio(readValue(i, arg), "--aspect-ratio");
      i += 1;
      continue;
    }

    if (arg === "--quality") {
      options.quality = normalizeOptionalQuality(readValue(i, arg), "--quality");
      i += 1;
      continue;
    }

    if (arg === "--background") {
      options.background = normalizeOptionalBackground(readValue(i, arg), "--background");
      i += 1;
      continue;
    }

    if (arg === "--output-format") {
      options.outputFormat = normalizeOptionalOutputFormat(readValue(i, arg), "--output-format");
      i += 1;
      continue;
    }

    if (arg === "--output-compression") {
      options.outputCompression = normalizeOptionalOutputCompression(
        readValue(i, arg),
        "--output-compression",
      );
      i += 1;
      continue;
    }

    if (arg === "--moderation") {
      options.moderation = normalizeOptionalModeration(readValue(i, arg), "--moderation");
      i += 1;
      continue;
    }

    if (arg === "--base-url") {
      options.baseUrl = readValue(i, arg);
      i += 1;
      continue;
    }

    if (arg === "--api-key") {
      options.apiKey = readValue(i, arg);
      i += 1;
      continue;
    }

    if (arg === "--out-dir") {
      options.outDir = resolveOutputDir(readValue(i, arg));
      i += 1;
      continue;
    }

    if (arg === "--timeout-ms") {
      options.timeoutMs = parsePositiveInt(readValue(i, arg), "--timeout-ms");
      i += 1;
      continue;
    }

    if (arg === "--dry-run") {
      options.dryRun = true;
      continue;
    }

    if (arg === "--show-cost" || arg === "--no-cost") {
      options.showCost = arg === "--show-cost";
      continue;
    }

    if (arg === "--cost-lookup-cli") {
      options.costLookupCLI = path.resolve(readValue(i, arg));
      i += 1;
      continue;
    }

    if (arg === "--max-retries" || arg === "--min-interval-ms") {
      options[arg === "--max-retries" ? "maxRetries" : "minIntervalMs"] = parseNonnegativeInt(
        readValue(i, arg), arg, arg === "--max-retries" ? 10 : 3_600_000,
      );
      i += 1;
      continue;
    }

    if (arg.startsWith("-")) {
      throw new Error(`未知参数: ${arg}`);
    }

    positionals.push(arg);
  }

  const parsedOptions = {
    ...options,
    prompt: (promptFlag ?? positionals.join(" ")).trim(),
  };
  if (!parsedOptions.prompt) throw new Error("缺少有效提示词，请说明要生成什么图片");
  if (!parsedOptions.aspectRatio) {
    parsedOptions.aspectRatio = DEFAULT_ASPECT_RATIO;
  }
  return resolveOutputOptions(parsedOptions);
}

function inferMimeTypeFromMagic(raw) {
  if (raw.length >= 8 && raw.subarray(0, 8).equals(Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]))) {
    return "image/png";
  }
  if (raw.length >= 3 && raw[0] === 0xff && raw[1] === 0xd8 && raw[2] === 0xff) {
    return "image/jpeg";
  }
  if (raw.length >= 12 && raw.subarray(0, 4).toString("ascii") === "RIFF" && raw.subarray(8, 12).toString("ascii") === "WEBP") {
    return "image/webp";
  }
  if (raw.length >= 6) {
    const gifHeader = raw.subarray(0, 6).toString("ascii");
    if (gifHeader === "GIF87a" || gifHeader === "GIF89a") {
      return "image/gif";
    }
  }
  if (raw.length >= 2 && raw.subarray(0, 2).toString("ascii") === "BM") {
    return "image/bmp";
  }
  if (raw.length >= 12 && raw.subarray(4, 8).toString("ascii") === "ftyp") {
    const brand = raw.subarray(8, 12).toString("ascii").trim();
    if (brand === "avif" || brand === "avis") {
      return "image/avif";
    }
    if (brand === "heic" || brand === "heix" || brand === "hevc" || brand === "hevx" || brand === "mif1" || brand === "msf1") {
      return "image/heic";
    }
  }
  if (
    raw.length >= 4 &&
    ((raw[0] === 0x49 && raw[1] === 0x49 && raw[2] === 0x2a && raw[3] === 0x00) ||
      (raw[0] === 0x4d && raw[1] === 0x4d && raw[2] === 0x00 && raw[3] === 0x2a))
  ) {
    return "image/tiff";
  }
  return "";
}

function inferReferenceImageMimeType(filePath, raw) {
  return inferMimeTypeFromMagic(raw) || IMAGE_MIME_BY_EXT.get(path.extname(filePath).toLowerCase()) || "";
}

async function loadReferenceImages(imagePaths) {
  if (imagePaths.length > MAX_REFERENCE_IMAGES) {
    throw new Error(`参考图最多支持 ${MAX_REFERENCE_IMAGES} 张`);
  }

  const images = [];
  for (const imagePath of imagePaths) {
    const stat = await fs.stat(imagePath).catch((error) => {
      throw new Error(`参考图不存在或无法读取: ${imagePath} (${error.message})`);
    });
    if (!stat.isFile()) {
      throw new Error(`参考图不是文件: ${imagePath}`);
    }
    if (stat.size <= 0) {
      throw new Error(`参考图为空文件: ${imagePath}`);
    }
    if (stat.size > MAX_REFERENCE_IMAGE_BYTES) {
      throw new Error(`参考图超过 10MB 限制: ${imagePath}`);
    }

    const raw = await fs.readFile(imagePath);
    const mimeType = inferReferenceImageMimeType(imagePath, raw);
    if (!SUPPORTED_REFERENCE_IMAGE_MIME_TYPES.has(mimeType)) {
      throw new Error(`参考图格式不支持或无法识别: ${imagePath}`);
    }

    images.push({
      path: imagePath,
      filename: path.basename(imagePath),
      mimeType,
      raw,
      sizeBytes: raw.length,
    });
  }
  return images;
}

function decodeImageField(value) {
  if (typeof value !== "string") throw new Error("图片 Base64 字段必须是字符串");
  let payload = value.trim();

  if (payload.startsWith("data:")) {
    const splitIndex = payload.indexOf(",");
    if (splitIndex === -1) {
      throw new Error("data URL 缺少逗号分隔符");
    }
    const header = payload.slice(5, splitIndex);
    if (!/^image\/[^;,]+;base64$/i.test(header)) throw new Error("图片 data URL 必须使用 Base64 编码");
    payload = payload.slice(splitIndex + 1);
  }

  payload = payload.replace(/\s+/g, "");
  if (!payload || !/^[A-Za-z0-9+/]+={0,2}$/.test(payload) || payload.length % 4 === 1) {
    throw new Error("图片 Base64 为空或编码无效");
  }
  const missingPadding = (4 - (payload.length % 4)) % 4;
  if (missingPadding > 0) {
    payload += "=".repeat(missingPadding);
  }

  const raw = Buffer.from(payload, "base64");
  if (raw.toString("base64").replace(/=+$/, "") !== payload.replace(/=+$/, "")) {
    throw new Error("图片 Base64 编码无效");
  }
  return validateImageBytes(raw);
}

function validateImageBytes(raw) {
  const mimeType = inferMimeTypeFromMagic(raw);
  if (!raw.length || !["image/png", "image/jpeg", "image/webp"].includes(mimeType)) {
    throw new Error("返回内容不是可识别的 PNG/JPEG/WebP 图片");
  }
  return { raw, mimeType, ...imageDimensions(raw, mimeType) };
}

function suffixFromMime(mimeType) {
  return { "image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp" }[mimeType];
}

function joinUrl(baseUrl, suffix) {
  return `${baseUrl.replace(/\/+$/, "")}${suffix}`;
}

async function requestJson(url, body, options) {
  return requestImageJSON(url, () => JSON.stringify(body), "application/json", options);
}

async function requestMultipart(url, fields, images, options) {
  return requestImageJSON(url, () => {
    const form = new FormData();
    for (const [key, value] of Object.entries(fields)) {
      if (value !== undefined && value !== null && value !== "") form.append(key, String(value));
    }
    for (const image of images) {
      form.append("image", new Blob([image.raw], { type: image.mimeType }), image.filename);
    }
    return form;
  }, null, options);
}

async function downloadImageURL(url, timeoutMs) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);

  try {
    const response = await fetch(url, {
      method: "GET",
      signal: controller.signal,
    });
    if (!response.ok) {
      const text = await response.text().catch(() => "");
      throw new Error(`download HTTP ${response.status}: ${text.slice(0, 500)}`);
    }

    const contentType = (response.headers.get("content-type") || "").split(";", 1)[0].trim();
    if (contentType && contentType !== "application/octet-stream" && !contentType.startsWith("image/")) {
      throw new Error(`download returned non-image content-type: ${contentType}`);
    }

    const arrayBuffer = await response.arrayBuffer();
    return validateImageBytes(Buffer.from(arrayBuffer));
  } finally {
    clearTimeout(timer);
  }
}

async function main() {
  const dotenvConfig = loadDotEnv(DOTENV_PATH);
  for (const value of [dotenvConfig.GPT_IMAGE2_API_KEY, process.env.GPT_IMAGE2_API_KEY]) {
    if (value) privateValues.add(value);
  }
  const keyFlag = process.argv.indexOf("--api-key");
  if (keyFlag >= 0 && process.argv[keyFlag + 1]) privateValues.add(process.argv[keyFlag + 1]);
  const checkConfig = process.argv.length === 3 && process.argv[2] === "--check-config";
  const options = parseArgs(checkConfig
    ? ["--prompt", "configuration check", "--dry-run"] : process.argv.slice(2), dotenvConfig);
  if (!options.apiKey || !options.baseUrl) {
    throw new Error("缺少接口配置，请在本技能 config/.env 中配置 URL 和密钥");
  }
  privateValues.add(options.apiKey);
  const serviceURL = new URL(options.baseUrl);
  if (serviceURL.username || serviceURL.password || serviceURL.search || serviceURL.hash) {
    throw new Error("接口地址不能含用户名、密码、查询参数或片段；密钥只能用于认证配置");
  }
  if (serviceURL.protocol !== "https:" &&
      !(serviceURL.protocol === "http:" && ["127.0.0.1", "localhost", "[::1]"].includes(serviceURL.hostname))) {
    throw new Error("接口地址必须使用 HTTPS；本地模拟测试可使用 HTTP");
  }
  if (checkConfig) {
    console.log(JSON.stringify({
      configured: true, model: options.model, resolution: options.resolution,
      aspect_ratio: options.aspectRatio, quality: options.quality || DEFAULT_CURRENT_QUALITY,
      default_count: options.n, show_cost: options.showCost,
      background: options.background, output_format: options.outputFormat,
      output_compression: options.outputCompression, moderation: options.moderation,
    }));
    return;
  }

  console.log(`[${nowText()}] prompt: ${options.prompt}`);
  const imageSize = resolveOfficialImageSize(options.resolution, options.aspectRatio);
  const hasReferenceImages = options.images.length > 0;
  const referenceImages = hasReferenceImages ? await loadReferenceImages(options.images) : [];
  const quality = options.quality || (options.mode === "current" ? DEFAULT_CURRENT_QUALITY : "");
  assertQualityForModel(quality, options.model);
  const requestOptions = { ...options, quality };

  const extra = [
    `model=${options.model}`,
    `resolution=${options.resolution}`,
    `aspect_ratio=${options.aspectRatio}`,
    `size=${imageSize}`,
  ];
  if (quality) extra.push(`quality=${quality}`);
  if (options.background) extra.push(`background=${options.background}`);
  if (options.outputFormat) extra.push(`output_format=${options.outputFormat}`);
  if (options.outputCompression !== "" && options.outputCompression != null) {
    extra.push(`output_compression=${options.outputCompression}`);
  }
  if (options.moderation) extra.push(`moderation=${options.moderation}`);
  extra.push(hasReferenceImages
    ? `reference_images=${referenceImages.length}, output=1`
    : `output=${options.n}`);
  console.log(`[${nowText()}] options: ${extra.join(", ")}`);

  let requestUrl = "";
  let requestBody = null;
  let resp = null;
  let responseMetadata = null;
  let elapsedSeconds = 0;

  if (hasReferenceImages) {
    requestUrl = joinUrl(options.baseUrl, "/images/edits");
    requestBody = applyOptionalImageFields({
      model: options.model,
      prompt: options.prompt,
      size: imageSize,
    }, requestOptions);

    if (options.dryRun) {
      console.log(`[${nowText()}] dry-run url: ${requestUrl}`);
      console.log(JSON.stringify({
        fields: requestBody,
        reference_images: referenceImages.map((image) => ({
          path: image.path,
          filename: image.filename,
          mime_type: image.mimeType,
          size_bytes: image.sizeBytes,
        })),
        output_count: 1,
      }, null, 2));
      return;
    }

    const start = Date.now();
    const result = await requestMultipart(requestUrl, requestBody, referenceImages, options);
    resp = result.body;
    responseMetadata = result.metadata;
    elapsedSeconds = (Date.now() - start) / 1000;
    console.log(`[${nowText()}] 耗时 ${elapsedSeconds.toFixed(1)}s`);
  } else {
    requestUrl = joinUrl(options.baseUrl, "/images/generations");
    requestBody = applyOptionalImageFields({
      model: options.model,
      prompt: options.prompt,
      n: options.n,
      size: imageSize,
    }, requestOptions);

    if (options.dryRun) {
      console.log(`[${nowText()}] dry-run url: ${requestUrl}`);
      console.log(JSON.stringify(requestBody, null, 2));
      return;
    }

    const start = Date.now();
    const result = await requestJson(requestUrl, requestBody, options);
    resp = result.body;
    responseMetadata = result.metadata;
    elapsedSeconds = (Date.now() - start) / 1000;
    console.log(`[${nowText()}] 耗时 ${elapsedSeconds.toFixed(1)}s`);
  }

  console.log(`resp.created = ${resp.created}`);
  console.log(`resp.usage = ${JSON.stringify(resp.usage ?? null)}`);

  await fs.mkdir(options.outDir, { recursive: true });
  const runId = `${timestampText()}_${randomUUID()}`;
  const metadataPath = path.join(options.outDir, `gpt-image2_${runId}.json`);
  const record = {
    run_id: runId,
    saved_at: new Date().toISOString(),
    status: "pending",
    request: requestBody,
    reference_images: referenceImages.map(({ path, mimeType, sizeBytes }) => ({ path, mime_type: mimeType, bytes: sizeBytes })),
    response_created: resp.created ?? null,
    response_model: resp.model ?? null,
    usage: resp.usage ?? null,
    ...responseMetadata,
    elapsed_seconds: elapsedSeconds,
    images: [],
    errors: [],
  };
  const responseData = Array.isArray(resp.data) ? resp.data : [];
  if (hasReferenceImages && responseData.length > 1) {
    console.log(`[${nowText()}] reference image mode returned ${responseData.length} images; saving the first one only`);
  }
  const data = hasReferenceImages ? responseData.slice(0, 1) : responseData;
  if (!data.length) record.errors.push("接口返回了空图片结果，没有可保存的图片");

  for (const [index, img] of data.entries()) {
    try {
      let image;
      let source;
      if (img?.b64_json != null && img.b64_json !== "") {
        image = decodeImageField(img.b64_json);
        source = "base64";
      } else if (typeof img?.url === "string" && img.url.trim()) {
        image = await downloadImageURL(img.url, options.timeoutMs);
        source = "url";
      } else {
        throw new Error("没有可用图片字段（b64_json 或 url）");
      }
      const { raw, mimeType, width, height } = image;
      const filename = path.join(
        options.outDir,
        `gpt-image2_${runId}_${index + 1}${suffixFromMime(mimeType)}`,
      );
      await fs.writeFile(filename, raw, { flag: "wx" });
      record.images.push({
        path: filename, mime_type: mimeType, bytes: raw.length, source,
        width: width ?? null, height: height ?? null,
        model: img.model ?? resp.model ?? options.model,
        revised_prompt: img.revised_prompt ?? null,
      });
      console.log(`  [${index}] saved ${filename} (${raw.length.toLocaleString()} bytes, ${mimeType})`);
    } catch (error) {
      record.errors.push(`图片 ${index + 1}：${error.message}`);
    }
  }

  const expectedCount = hasReferenceImages ? 1 : options.n;
  if (record.images.length < expectedCount && !record.errors.length) {
    record.errors.push(`请求 ${expectedCount} 张，实际只保存了 ${record.images.length} 张`);
  }
  record.status = record.errors.length ? (record.images.length ? "partial" : "failed") : "success";
  await fs.writeFile(metadataPath, `${JSON.stringify(redactRecord(record), null, 2)}\n`, { flag: "wx", mode: 0o600 });
  let costSummary;
  if (options.showCost) {
    record.cost = await lookupActualCost(record, options);
    costSummary = buildCostSummary(record);
    const updatePath = `${metadataPath}.${randomUUID()}.tmp`;
    try {
      await fs.writeFile(updatePath, `${JSON.stringify(redactRecord(record), null, 2)}\n`, { flag: "wx", mode: 0o600 });
      await fs.rename(updatePath, metadataPath);
    } catch {
      await fs.unlink(updatePath).catch(() => {});
      console.log("费用摘要已查询，但未能写入本地生成记录");
    }
  }
  console.log(`result = ${JSON.stringify(redactRecord({ status: record.status, images: record.images, metadata_path: metadataPath, errors: record.errors, ...(costSummary ? { cost_summary: costSummary } : {}) }))}`);
  for (const [index, image] of record.images.entries()) {
    const destination = image.path.replace(/</g, "%3C").replace(/>/g, "%3E").replace(/\n/g, "%0A").replace(/\r/g, "%0D");
    console.log(`![生成图片 ${index + 1}](<${destination}>)`);
  }
  if (costSummary) console.log(formatCostSummary(costSummary));
  if (record.errors.length) throw new Error(record.errors.join("；"));
}

main().catch((error) => {
  console.error(error instanceof Error ? error.stack || error.message : String(error));
  process.exitCode = 1;
});
