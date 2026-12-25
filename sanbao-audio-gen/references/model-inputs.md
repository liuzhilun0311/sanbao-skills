# 官方参数与技能输入

核对日期：2026-11-26。范围是当前配置使用的豆包 Seed TTS 3.0 和
百炼 `qwen-audio-3.1-tts-flash`。下表依据官方 HTTP 接口，而非其他代际、
其他模型或 SDK 的同名参数。参数校验与网页字段共用
`scripts/model_parameters.py`；旧版 2.0 / Qwen3 不接受这套新增参数。

官方资料：

- 豆包接口：https://docs.volcengine.com/docs/doubao-voice/seed-tts-3-0-http-streaming?lang=zh
- 豆包语言：https://docs.volcengine.com/docs/doubao-voice/seed-tts-3-0-language-support
- 豆包标签：https://docs.volcengine.com/docs/doubao-voice/audio-emotion-tag-inline-best-practices
- 百炼接口：https://help.aliyun.com/zh/model-studio/qwen-audio-tts-http-api
- 百炼音色：https://help.aliyun.com/zh/model-studio/qwen-audio-tts-voice-list
- 百炼 SSML：https://help.aliyun.com/zh/model-studio/ssml-latex-user-guide

## 共同入口

`--voice` 对应豆包路径 `voice_id` / 百炼 `input.voice`。
`--speed` 对应豆包 `voice_settings.speed` / 百炼 `input.rate`，范围均为
0.5–2。`--instructions` 和正式配音的 `--emotion` 组合后，对应豆包
`voice_settings.instructions` 数组的一项 / 百炼 `input.instruction`。
豆包需要多项独立指令时可在 `model_params.voice_settings.instructions`
中传数组，此时不能同时填写文本指令。

`--input-mode text|ssml` 选择输入格式。豆包在 SSML 模式提交 `ssml`，
省略互斥的 `text`；百炼仍提交 `input.text` 并设置 `input.enable_ssml=true`。
SSML 必须完整，支持哪些标签取决于模型/音色；豆包接口说明要求按目标版本
确认标签范围，不能把百炼 SSML 标签清单直接当作豆包已验证能力。
百炼系统音色按官方目录检查 SSML、表达指令和时间戳支持。

其余官方参数通过 `--model-params-file <UTF8.json>` 或
`--model-params '<JSON>'` 传入。多分镜可逐段覆盖 `model_params`、
`input_mode`；覆盖整个对象，不隐式合并父级对象。

`preview --dry-run` 与 `synthesize --dry-run` 返回去掉密钥的实际请求体，
以及流式传输状态；不发请求。网页提供相同的“实际请求参数”。

## 豆包 3.0

`model_params` 的层级与官方请求体一致。固定的 `model_id` 由模型选择器提供，
`text` / `ssml` 由文案提供，`voice_id` 来自音色，不在此重复填写。

| 字段 | 类型 / 范围 | 技能入口与行为 |
|---|---|---|
| `language_code` | 字符串，官方默认 auto | 语言/方言代码，例如 zh、en、zh-CN-x-sichuan |
| `voice_settings.volume` | 数值 0.5–2，默认 1 | 原生音量倍率 |
| `voice_settings.pitch` | 整数 -12–12，默认 0 | 原生音高偏移 |
| `voice_settings.instructions` | 字符串数组 | 高级 JSON 指令数组 |
| `voice_settings.dialect_boost` | 布尔，默认 false | 方言增强 |
| `voice_settings.similarity_boost` | 布尔，仅复刻音色 | 当前系统音色工作流不提供，不发送 |
| `enable_subtitle` | 布尔，默认 false | 接收 alignment 事件，保存真实字词时间 |
| `silence_duration` | 毫秒 0–30000，默认 0 | 原生尾部静音，直接发接口，不在本地补同一段 |
| `pronunciation_dictionary` | `{"tone":[规则]}` | JSON 发音修正 / 文本替换 |
| `session_id` | 字符串 | 跨串行请求关联上下文；独立上下文使用不同 ID |
| `text_normalization` | 布尔，默认 true | 数字/日期等文本归一化 |
| `enable_markdown_filter` | 布尔，官方默认 false | Markdown 解析；历史 inline tag 试听默认 true，显式值优先 |
| `watermark.aigc_watermark` | 布尔 | 原生结尾节奏标识 |
| `watermark.aigc_metadata` | 对象 | `enable`、`content_producer`、`produce_id`、`content_propagator`、`propagate_id` |
| `output_format.format` | pcm / mp3 / ogg_opus | 技能默认 pcm，官方默认 mp3 |
| `output_format.sample_rate` | 8000 / 16000 / 22050 / 24000 / 32000 / 44100 / 48000 | 技能默认 24000；ogg_opus 强制 48000 |
| `output_format.bit_rate` | 64000 / 160000 bps | pcm 不能传；mp3 8000Hz 仅 64000 |

正文最长 10000 字符。带原生参数的正式配音保持整段请求，不再按 400 字符拆分，
以免把原生尾部静音重复施加到每个小片段；超过限制应使用多分镜。
SSML 也不在标签内部切块。

## 百炼 Flash 3.1

`model_params` 的层级对应官方 `input` 内的字段，下面的 `stream` 是明确标注的
传输选项，映射请求头，不放入 `input`。模型、音色、正文、rate、instruction
已有独立入口。

| 字段 | 类型 / 范围 | 技能入口与行为 |
|---|---|---|
| `volume` | 整数 0–100，默认 50 | 原生音量 |
| `pitch` | 数值 0.5–2，默认 1 | 原生音调倍率，与豆包音高范围不同 |
| `seed` | 整数 0–65535，默认 0 | 平台随机种子，不同于本地缓存版本 take |
| `language_hints` | 字符串数组 | 当前仅处理首项，技能限制传一个代码；音色须支持目标语种 |
| `enable_ssml` | 布尔 | 也可通过输入格式选择器设置 |
| `word_timestamp_enabled` | 布尔，默认 false | 自动启用 SSE，接收官方字级时间 |
| `stream` | 布尔，技能传输选项 | 请求头 `X-DashScope-SSE: enable`，不发送 JSON stream 字段 |
| `enable_markdown_filter` | 布尔，默认 false | 朗读前过滤 Markdown |
| `hot_fix` | 对象 | pronunciation / replace：单词映射对象的数组 |
| `enable_aigc_tag` | 布尔，默认 false | 接口原始音频的隐性标识，支持 wav/mp3/opus |
| `aigc_propagator` | 字符串 | 仅 enable_aigc_tag 开启时设置 |
| `aigc_propagate_id` | 字符串 | 同上 |
| `format` | wav / mp3 / pcm / opus | 技能默认 wav，官方默认 mp3 |
| `sample_rate` | 8000 / 12000 / 16000 / 22050 / 24000 / 44100 / 48000 | 技能默认 24000；opus 不支持 22050 / 44100 |
| `bit_rate` | 整数 6–510 kbps | 仅 opus 支持，与豆包码率单位不同 |

百炼没有独立的 `pause_after` / `silence_duration` 请求字段。句中精确停顿可使用
所选音色支持的 SSML，例如：

```xml
<speak>先读第一段。<break time="500ms"/>再读第二段。</speak>
```

这是 SSML 里的停顿，不是把本地追加静音参数传给模型。

## 使用示例

豆包参数文件：

```json
{
  "language_code": "zh",
  "voice_settings": {"volume": 1.1, "pitch": 0},
  "silence_duration": 500,
  "enable_subtitle": true
}
```

百炼参数文件：

```json
{
  "volume": 60,
  "pitch": 1.0,
  "seed": 123,
  "language_hints": ["zh"],
  "word_timestamp_enabled": true
}
```

先用相同参数检查，去掉 `--dry-run` 才生成：

```powershell
python <sanbao-audio-gen>/scripts/voice_bridge.py preview --provider doubao --model-params-file <params.json> --dry-run
python <sanbao-audio-gen>/scripts/voice_bridge.py synthesize --provider bailian --text-file <ssml.txt> --input-mode ssml --model-params-file <params.json> --output <output-directory> --dry-run
```

## 本地处理与输出

- `pause_after` 仍是 0–60 秒本地尾部静音。网页位于“本地处理”，不冒充模型字段。
- `take` 只是缓存版本，不是 seed；fps、视频路径、导出目录、resume 也是本地项。
- 修改模型参数会改变缓存键，可能产生新收费请求；只改变本地静音可复用基础语音。
- 缓存包含文本与显式参数，但不证明服务端会话历史一致；有 session_id 的新上下文
  应使用新 ID，重新生成用新 take。
- 视频统一使用 mono PCM16、24000Hz 的 WAV。接口请求格式/采样率可选，
  需要解码或重采样时先检查 FFmpeg；接口原始文件另存，网页可下载。
- 规范化导出的 WAV 不保证保留接口文件的 AIGC 容器元数据。需要这类标识时，
  使用保留的接口原始音频，勿把重新封装的 WAV 当作原始文件。
- 平台实际返回字词时间戳时，记录和 manifest 保存 `words`；正式配音以真实音频
  时长和本地静音计算分镜偏移。没有返回时保留空数组，不伪造对齐。
- 完成了离线请求、流式响应、缓存和音频导出的验证；这不等于已对全部新增组合
  做真实收费接口验证。模型权限与实际表达效果仍须在用户生成时确认。
