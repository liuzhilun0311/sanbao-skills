# Doubao / Seed-TTS 2.0 and 3.0

Checked against official documentation on 2026-11-26.

- 3.0 HTTP: https://docs.volcengine.com/docs/doubao-voice/seed-tts-3-0-http-streaming?lang=zh
- 3.0 voices: https://docs.volcengine.com/docs/doubao-voice/voice-list-3-0-1
- 2.0 HTTP: https://docs.volcengine.com/docs/doubao-voice/unidirectional-streaming-text-to-speech-http?lang=zh
- 2.0 WebSocket: https://docs.volcengine.com/docs/doubao-voice/bidirectional-streaming-text-to-speech-websocket?lang=zh
- 2.0 voices: https://docs.volcengine.com/docs/doubao-voice/tone-list-3?lang=zh
- Activation: https://console.volcengine.com/speech/new/setting/activate?projectName=default
- API keys: https://console.volcengine.com/speech/new/setting/apikeys?projectName=default

Verified the actual official HTML code examples as well as extracted prose.
In particular, the 2.0 prose extraction omitted the required resource header;
the original request examples explicitly include it.

## Credentials and activation

The user plans to activate both model generations in the new speech console.
Use the API Key from the appropriate speech project, with permission for the
requested model and voice. Do not treat an Ark key or an old AppID/Access Token
as interchangeable with this credential.

The console activation URL redirects to login without an authenticated session.
Reading public documentation does not establish that this user's models are
already activated. Do not claim account verification, create keys, or click
paid activation controls while merely configuring the local skill.

The bridge shares its configured Doubao credential across model selection.
Each actual call still requires that credential to have the chosen model's access.

## 3.0

This adapter uses
`https://voice.cn-beijing.volces.com/api/v3/text-to-speech/{voice_id}/streaming`,
`X-Api-Key` authentication, and a fresh `X-Request-Id`.
It does not use a Bearer header.

Example setup, run interactively by the user:

```powershell
python <script> configure doubao --save-key --voice multi_female_tuanzi_v3_uranus_bigtts
```

The default is the documented Tuanzi voice. Consult the live catalogue for
other IDs and supported styles.

The adapter requests mono 24 kHz PCM, wraps it as a WAV, and parses newline
delimited JSON: `ready`, `audio`, `final`. Audio is base64 in `audio`;
successful completion requires `is_final: true` and
`reason: TTS_STREAM_FINAL_REASON_CLOSED`.

Use `model_id: doubao-seed-tts-3.0`, `voice_settings.speed` as a multiplier,
and `voice_settings.instructions` as an array of expression prompts.
Follow a voice's supported emotion/style names where available; arbitrary
natural-language delivery is model-dependent.

Current native optional parameters, numeric ranges, SSML/subtitle handling,
and CLI mappings are maintained in [model-inputs.md](model-inputs.md).
`silence_duration` is a native tail silence in milliseconds (0-30000), distinct
from the bridge's local seconds-based `pause_after`.

## 2.0

For complete narration text, use the official HTTP endpoint rather than
implementing real-time WebSocket sessions:
`https://openspeech.bytedance.com/api/v3/tts/unidirectional`.
The user-supplied WebSocket URL documents the same generation's real-time mode;
this bridge currently exports files, not a live dialogue stream.

Required bridge headers:

```text
X-Api-Key: <speech API key>
X-Api-Resource-Id: seed-tts-2.0
X-Api-Request-Id: <fresh UUID>
Content-Type: application/json
```

Use `req_params.text`, `req_params.speaker` and `req_params.audio_params`.
Default preset voice: Vivi 2.0, `zh_female_vv_uranus_bigtts`, verified in the
official 2.0 voice catalogue. The bridge's internal model selector is
`seed-tts-2.0`; preset-voice requests omit `req_params.model`.
That field's documented `seed-tts-2.0-standard` use is for cloned voices,
which this skill does not implement.

Convert the multiplier to integer `speech_rate = round((speed - 1) * 100)`,
covering -50 through 100. Expression instructions use
`req_params.additions`, a JSON string containing `context_texts: [prompt]`.
Use a compatible 2.0 voice; do not insert instructions into the spoken text.

Return audio as PCM, 24000 Hz. JSONL frames carry base64 `data`;
audio frames use `code: 0`, and the official clients terminate at `code: 20000000`.
The bridge requires this completion marker and rejects partial/error output.
Do not parse these responses using the 3.0 event schema.

## Local generation

Use `--model 2.0` or `--model 3.0` on `synthesize` for a one-time selection.
The default remains 3.0 unless changed through `configure`.
Switching generation picks its default voice unless the request supplies one.
An explicit voice must belong to the chosen model; the adapter does not
automatically rewrite an explicit incompatible voice.

Audio is buffered per bounded text chunk. Long scenes are split while preserving
their exact text, then joined locally. Successful complete scenes are checkpointed;
incomplete requests are never automatically retried. Cache fingerprints include
the model and voice, so a model switch cannot reuse another generation's audio.
