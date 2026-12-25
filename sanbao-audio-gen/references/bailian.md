# Alibaba Cloud Bailian / DashScope

Checked against official documentation on 2026-11-26.

- Routing and models: https://help.aliyun.com/zh/model-studio/qwen-tts-api
- New Qwen-Audio-TTS HTTP API: https://help.aliyun.com/zh/model-studio/qwen-audio-tts-http-api
- Qwen3 HTTP API: https://help.aliyun.com/zh/model-studio/qwen-tts-api
- API key setup: https://help.aliyun.com/zh/model-studio/get-api-key

Credentials and model availability are region-specific. Keep the user's region;
do not silently switch regions on failure.

## Default: Qwen-Audio-TTS

```powershell
python <script> configure bailian --save-key --region china --workspace <workspace-id>
```

Default model: `qwen-audio-3.1-tts-flash`. Default voice: `longanhuan_v3.1`.
Requires a workspace ID plus its API key and enabled model. Workspace ID is
ordinary configuration visible in the console, not a secret.

Endpoint: `https://{workspace}.cn-beijing.maas.aliyuncs.com/api/v1/services/audio/tts/SpeechSynthesizer`.
International uses `ap-southeast-1` in place of `cn-beijing`.
Uses `model` and `input` with `text`, `voice`, `format: wav`,
`sample_rate: 24000`, `rate` and optional singular `instruction`.
By default the adapter downloads non-streaming URL output immediately and uses
its decoded sample count for timing. The documented new-model example voice
is `longanhuan_v3.1`; do not reuse Qwen3's `Cherry` without checking compatibility.
Get voice IDs from the official voice list for the chosen model.

Non-streaming URL output remains the default. Native `stream` or
`word_timestamp_enabled` options select SSE; actual provider word timestamps
are retained. All current optional fields, native SSML, per-provider ranges,
and their CLI/UI mappings are in [model-inputs.md](model-inputs.md).
There is no standalone native `pause_after`; use supported SSML for in-text
breaks or the explicitly separate local tail-silence control.

The local Flash 3.1 voice catalogue is
[bailian-3.1-catalog.json](bailian-3.1-catalog.json). Refresh it with
`scripts/refresh_bailian_catalog.py`; it reads only the official page section
for `qwen-audio-3.1-tts-flash`, not another model's voices.
The built-in [voice library](voice-library.md) presents these voices in its Bailian area.
The audition entrypoint checks the catalogue's voice-specific instruction,
SSML, and timestamp support before a paid request. Formal synthesis validates
the model parameter schema; check the chosen voice's catalogue capabilities
before submitting voice-specific options. Doubao inline tags
are not Bailian control parameters.

The bridge accepts speed 0.5–2.0 and expression prompts such as "温暖自然".
It does not substitute another model on errors.

## Optional: Legacy Qwen3 Flash

Use only if requested or the user deliberately selects their existing legacy
access. Current official routing marks Qwen3 instruct/VC/VD models as offline;
do not choose old `qwen3-tts-instruct-flash` merely to enable emotions.

```powershell
python <script> configure bailian --model qwen3-tts-flash --voice Cherry --region china
```

Only the region's DashScope key is needed. The endpoint is
`https://dashscope.aliyuncs.com/api/v1/services/aigc/multimodal-generation/generation`;
international uses `dashscope-intl.aliyuncs.com`.
Body uses `model`, `input.text`, `input.voice`, `input.language_type: Auto`.
No expression instructions are sent. Numeric speed is applied locally using
FFmpeg `atempo`; it is not a native API parameter.

Both adapters download `output.audio.url` immediately, without forwarding the
API key. Official responses can contain HTTP OSS URLs, which this bridge upgrades
to HTTPS. Timing is measured from decoded audio, never guessed from text.
