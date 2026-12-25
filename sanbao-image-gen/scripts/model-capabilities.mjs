export const GPT_RATIOS = [
  "1:1", "3:2", "2:3", "4:3", "3:4", "5:4", "4:5",
  "16:9", "9:16", "2:1", "1:2", "21:9", "9:21",
];
export const BANANA_RATIOS = [
  "1:1", "2:3", "3:2", "3:4", "4:3", "4:5", "5:4",
  "9:16", "16:9", "21:9", "1:4", "4:1", "1:8", "8:1",
];
const qualities = ["auto", "low", "medium", "high", "xhigh", "max"];
const gpt = {
  provider: "gpt", transparent: true, maxReferences: 16,
  outputsPerReferenceRun: 1, supportsMultipleOutputs: true,
  ratios: GPT_RATIOS, qualities, resolutions: ["1k", "2k", "4k"],
  outputFormats: ["png", "jpeg", "webp"], maxCount: 4,
  keyVariable: "GPT_IMAGE_API_KEY", qualitySemantics: "image quality",
};
export const MODELS = {
  flare25: { ...gpt, maskEdits: true, id: "gpt-image-2.5-flare", name: "GPT Image 2.5 Flare", aliases: ["gpt-image-2.5", "2.5", "flare"] },
  sunburst25: { ...gpt, maskEdits: true, id: "gpt-image-2.5-sunburst", name: "GPT Image 2.5 Sunburst", aliases: ["sunburst"] },
  banana21: {
    id: "gemini-nano-banana-2.1", name: "Nano Banana 2.1",
    aliases: ["banana", "nano-banana-2.1", "nano-banana", "香蕉"],
    provider: "banana", transparent: false, maxReferences: 14,
    outputsPerReferenceRun: 1, supportsMultipleOutputs: false,
    ratios: BANANA_RATIOS, qualities, resolutions: ["1k", "2k", "4k"],
    outputFormats: ["png", "jpeg"], maxCount: 4, keyVariable: "BANANA_IMAGE_API_KEY",
    thinkingLevels: ["minimal", "medium", "high"],
    qualitySemantics: "low: minimal thinking; all other values: default thinking",
  },
  flare26: {
    ...gpt, id: "gpt-image-2.6-flare", name: "GPT Image 2.6 Flare",
    aliases: ["gpt-image-2.6", "2.6", "2.6-flare"], maxCount: 10,
    outputsPerReferenceRun: 10, outputFormats: ["png", "jpeg", "webp", "gif"],
    complexities: ["low", "medium", "high"],
    gif: { size: "512x512", minFrames: 2, maxFrames: 16, defaultFrames: 9, minFrameDurationMs: 20, defaultFrameDurationMs: 200 },
  },
  sunburst26: {
    ...gpt, id: "gpt-image-2.6-sunburst", name: "GPT Image 2.6 Sunburst",
    aliases: ["2.6-sunburst"], maxCount: 10,
    outputsPerReferenceRun: 10, outputFormats: ["png", "jpeg", "webp", "gif"],
    complexities: ["low", "medium", "high"],
    gif: { size: "512x512", minFrames: 2, maxFrames: 16, defaultFrames: 9, minFrameDurationMs: 20, defaultFrameDurationMs: 200 },
  },
};

export function modelCapabilities(value = "flare") {
  const raw = String(value).trim().toLowerCase() || "flare";
  for (const [alias, model] of Object.entries(MODELS)) {
    if ([alias, model.id, ...model.aliases].includes(raw)) return model;
  }
  throw new Error(`模型只能是 ${Object.values(MODELS).map((model) => model.id).join("、")}`);
}

export function validateModelOptions(options) {
  const model = modelCapabilities(options.model);
  if (options.n > model.maxCount) throw new Error(`${model.name} 最多支持 ${model.maxCount} 张输出`);
  if (options.outputFormat && !model.outputFormats.includes(options.outputFormat)) {
    throw new Error(`${model.name} 不支持输出格式 ${options.outputFormat}；可选：${model.outputFormats.join("、")}`);
  }
  if (options.complexity && !model.complexities?.includes(options.complexity)) {
    throw new Error("complexity 仅支持 GPT Image 2.6 的 low、medium、high");
  }
  if (options.thinkingLevel && !model.thinkingLevels?.includes(options.thinkingLevel)) {
    throw new Error("thinking_level 仅支持 Banana 的 minimal、medium、high");
  }
  const hasValue = (value) => value !== undefined && value !== null && value !== "";
  if (options.outputFormat !== "gif" && [options.frameCount, options.frameDurationMs].some(hasValue)) {
    throw new Error("frame_count 和 frame_duration_ms 只能用于 2.6 GIF");
  }
  if (options.outputFormat === "gif") {
    if (options.aspectRatio !== "1:1" || (options.size && options.size !== model.gif.size)) {
      throw new Error("GIF 仅支持 512x512、1:1");
    }
    if (options.background === "transparent") throw new Error("GIF 透明背景尚未验证，请使用 PNG/WebP");
    if (hasValue(options.frameCount) && (!Number.isInteger(options.frameCount) || options.frameCount < 2 || options.frameCount > 16)) {
      throw new Error("GIF frame_count 必须是 2 到 16 的整数");
    }
    if (hasValue(options.frameDurationMs) && (!Number.isSafeInteger(options.frameDurationMs) || options.frameDurationMs < 20)) {
      throw new Error("GIF frame_duration_ms 必须是至少 20 的整数，服务按 10ms 取整");
    }
  }
  if (!model.ratios.includes(options.aspectRatio)) {
    throw new Error(`${model.name} 不支持比例 ${options.aspectRatio}；可选：${model.ratios.join("、")}`);
  }
  if (options.images.length > model.maxReferences) {
    throw new Error(`${model.name} 最多支持 ${model.maxReferences} 张参考图`);
  }
  if (!model.transparent && options.background === "transparent") {
    throw new Error(`${model.name} 不支持透明底，请使用 Flare 或 Sunburst`);
  }
  if (model.provider === "banana") {
    if (options.size) throw new Error("Banana 请使用 resolution 和 aspect_ratio，不支持 size");
    if (options.outputCompression !== "" || options.moderation) {
      throw new Error("Banana 不支持 output_compression 或 moderation 参数，请清空这些 GPT 专属参数");
    }
  }
  return model;
}
