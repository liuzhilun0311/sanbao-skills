# Model contracts

Checked against the service documentation on 2026-11-27. Documented examples are not guarantees for every combination. Local mock tests verify client behavior, not live access, billing or image quality.

## GPT Image

Explicit IDs:

- `gpt-image-2.5-flare`, `gpt-image-2.5-sunburst`
- `gpt-image-2.6-flare`, `gpt-image-2.6-sunburst`

Send JSON to `https://code.heihuzi.ai/v1/images/generations`; reference edits use multipart at `/v1/images/edits`, one file under `image` or multiple under repeated `image[]`. All GPT requests explicitly include the model; never rely on the service's 2.5 default. Authorization is Bearer. Images are decoded from `data[].b64_json`; response `usage` supplies token counts.

Both versions support PNG/JPEG/WebP and quality `auto|low|medium|high|xhigh|max`. PNG/WebP can carry transparent backgrounds. The 2.5 documentation verifies one and two outputs; this skill retains its existing four-output ceiling and one output per reference request. These are client limits, not verified service maxima.

2.6 adds:

- `complexity: low|medium|high`, independent of quality.
- Up to ten outputs, also for reference edits; image input usage scales with output count.
- GIF output, fixed 512x512 per frame. `frame_count` is 2-16, default 9; `frame_duration_ms` is at least 20, default 200, quantized by the service to 10ms. Frame controls are invalid on static requests.
- Explicit large and custom sizes, with 16-pixel alignment. The client also retains its existing 3840-edge, 3:1-ratio and 655360-8294400-pixel static-size limits. GIF is the 512x512 exception.

The client supports non-streaming responses only. The service documents streaming for static GPT images, which is not exposed here. Mask support was rechecked on 2026-12-01 against the service's 2.5 edits page: multipart `mask`, same-size alpha PNG, transparent region editable. `--mask` is exposed only for 2.5 Flare/Sunburst with one reference image. Local request tests do not establish live permission or visual quality; no paid mask test has been performed. GIF transparency is not documented as verified; this skill rejects that combination.

Key: `GPT_IMAGE_API_KEY` for all GPT Image 2.5/2.6 Flare/Sunburst generation and editing. The key must have permission for the requested version. No automatic model fallback on permission errors.

Sources:

- https://docs.heihuzi.ai/cn/api-reference/images/gpt-image-2.6/generation
- https://docs.heihuzi.ai/cn/api-reference/images/gpt-image-2.6/edits
- https://docs.heihuzi.ai/cn/api-reference/images/gpt-image-2.5/generation
- https://docs.heihuzi.ai/cn/api-reference/images/gpt-image-2.5/edits

## Nano Banana 2.1

ID: `gemini-nano-banana-2.1`. Use `POST https://code.heihuzi.ai/v1beta/models/gemini-nano-banana-2.1:generateContent` with the independent `BANANA_IMAGE_API_KEY` bound to the Nano Banana image group. The service accepts Bearer or `x-goog-api-key`; this client uses Bearer. Do not route Banana through OpenAI Images endpoints.

Put prompt text and reference `inlineData` in `contents[].parts`. Set `generationConfig.responseModalities` to `["IMAGE"]`, and `imageConfig.imageSize` to uppercase `1K|2K|4K`. Fourteen ratios and up to fourteen reference images are documented. The client's four-image text batch uses independent requests; reference runs retain one output.

`thinkingConfig.thinkingLevel` accepts `minimal|medium|high`; `low` is invalid. `--thinking-level` explicitly selects this native setting. For compatibility, when it is absent, quality `low` maps to `minimal`; other quality labels leave the native thinking setting unspecified. Quality labels do not select JPEG quality or a native image-quality tier.

Read `candidates[].content.parts[].inlineData`, skipping `thought: true`. Save using detected actual bytes, not a requested extension or returned MIME label. The documentation's tested outputs are JPEG; the client can also save PNG responses. `--output-format png|jpeg` expresses an expectation only and sends no encoding field. No transparent-background, WebP/GIF output, compression or moderation controls are exposed for Banana.

Usage: input is `promptTokenCount`; output combines `candidatesTokenCount` and `thoughtsTokenCount` when known. Missing usage stays unknown. Ignore `thoughtSignature` for these single-turn operations.

Sources:

- https://docs.heihuzi.ai/cn/api-reference/images/nano-banana-2/generation
- https://docs.heihuzi.ai/cn/api-reference/images/nano-banana-2/edits
