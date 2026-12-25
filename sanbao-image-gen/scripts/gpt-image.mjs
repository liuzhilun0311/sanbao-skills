export function createGPTRequest(options, images, size) {
  const fields = {
    model: options.model, prompt: options.prompt, size,
    ...(!images.length || options.model.startsWith("gpt-image-2.6-") ? { n: options.n } : {}),
  };
  for (const [key, value] of Object.entries({
    quality: options.quality, background: options.background, output_format: options.outputFormat,
    output_compression: options.outputCompression, moderation: options.moderation,
    complexity: options.complexity, frame_count: options.frameCount,
    frame_duration_ms: options.frameDurationMs,
  })) {
    if (value !== "" && value !== undefined && value !== null) fields[key] = value;
  }
  return {
    url: new URL(images.length ? "/v1/images/edits" : "/v1/images/generations", options.baseUrl).href,
    summary: fields, count: 1,
    contentType: images.length ? null : "application/json",
    makeBody: () => {
      if (!images.length) return JSON.stringify(fields);
      const form = new FormData();
      for (const [key, value] of Object.entries(fields)) form.append(key, String(value));
      for (const image of images) {
        form.append(images.length > 1 ? "image[]" : "image", new Blob([image.raw], { type: image.mimeType }), image.filename);
      }
      if (options.maskImage) {
        form.append("mask", new Blob([options.maskImage.raw], { type: "image/png" }), options.maskImage.filename);
      }
      return form;
    },
    parse: (body) => ({
      data: Array.isArray(body.data) ? body.data : [],
      usage: body.usage ?? null, model: body.model ?? null, created: body.created ?? null,
    }),
  };
}
