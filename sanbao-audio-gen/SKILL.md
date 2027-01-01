---
name: sanbao-audio-gen
description: "Use for Doubao/Bailian voice selection, audition, and text-to-speech. Opens the voice library without a task; generates WAV narration with saved settings. Not for cloning or transcription."
metadata:
  author: sanbao
  tags: [audio, text-to-speech, voices]
---

# sanbao-audio-gen(语音生成)

## 脚本入口

脚本路径相对本技能目录；从其他工作区调用时使用绝对路径，具体参数遵循下文流程。

| 脚本 | 用途 |
| --- | --- |
| `scripts/voice_bridge.py` | 配置检查、音色目录、试听参数与正式配音 |
| `library/scripts/library_server.py` | 打开本机音色库和组合试听页面 |

## 按意图选择入口

- 仅调用 `$sanbao-audio-gen`、没有任务描述时，直接打开内置音色库，不先索要文案、
  平台或凭据。用户要求选音色、试听或打开音色库时也使用此入口。
  先读 [音色库使用说明](references/voice-library.md)，运行本技能目录下的
  `library/scripts/library_server.py`，按返回的完整 `url` 打开网页。
  缺少凭据时仍可浏览，由网页在对应平台区域提示；打开网页不调用付费生成。
- 用户明确要求按文案生成配音时，执行下文的配音流程，复用已保存配置。
  必要文案缺失时按上下文澄清，不因缺少文案而转去打开音色库。
- 仅询问能力、参数或配置时，回答问题或执行所需配置检查；
  不因没有文案而打开网页或发起生成。

## 配音流程

使用本技能目录下的 `scripts/voice_bridge.py` 执行语音生成。
从本文件位置解析脚本绝对路径，下文 `<script>` 均指该路径，不依赖当前目录。
运行前确认 Python 3.10+ 可用；旧版 Qwen3 数值变速或音频格式转换、
重采样需要 FFmpeg。按 [模型参数说明](references/model-inputs.md) 判断依赖。

按配置检查、参数确定、请求校验、生成和交付的顺序执行。
首次设置与手动调用读取 [配置说明](references/configuration.md)，再按所选平台读取 [豆包](references/doubao.md) 或 [百炼](references/bailian.md)；保留现有凭据位置，不把密钥载入对话。

## 检查配置

先运行 `python <script> status`，读取已保存的默认值和凭据可用状态。
此命令不验证远程密钥和模型权限。配置齐全时直接继续，只补充所选平台缺失的配置。
密钥不得放进聊天回复、脚本、命令行参数、生成文件或技能目录。

- 豆包：读 [references/doubao.md](references/doubao.md)。支持 2.0 / 3.0，默认 3.0，
  需要语音控制台的 API Key 和模型权限；不是任意火山方舟模型的 API Key。
- 百炼：读 [references/bailian.md](references/bailian.md)。默认接
  `qwen-audio-3.1-tts-flash`，需要对应地域的 API Key 和工作空间 ID。
  工作空间 ID 是控制台可查的普通配置，不是密钥。用户只有旧接口权限时，
  可明确选 `qwen3-tts-flash`，但当前旧版不支持情绪指令。

凭据默认从 `DOUBAO_TTS_API_KEY` / `DASHSCOPE_API_KEY` 读取，优先于已保存密钥；
脚本不自动加载 `.env`。缺少凭据时，按 [配置说明](references/configuration.md) 引导用户在本机填写。
Windows 可由用户交互运行 `python <script> configure <provider> --save-key`，
非 Windows 使用环境变量。不要由代理代填密钥或通过聊天索取。
百炼缺少工作空间 ID 时，通过 `configure bailian --workspace <id>` 保存。

配置路径由 `VOICE_BRIDGE_CONFIG` 覆盖，否则为
`$XDG_CONFIG_HOME/sanbao-audio-gen/config.json`（默认 `~/.config/sanbao-audio-gen/config.json`；Windows 使用 `%APPDATA%/sanbao-audio-gen/config.json`）。
已有其他位置的配置用 `VOICE_BRIDGE_CONFIG` 指向原文件，缓存用 `VOICE_BRIDGE_DATA` 或 `--library` 指定，不自动迁移或重置；仅在用户要求长期修改时更新指定默认值。
配置字段和模型切换方法见 [references/configuration.md](references/configuration.md)。

## 默认值与输出位置

正式配音优先采用本次明确参数；平台可由对话上下文确定，否则澄清。
音色、模型、地域和工作空间可复用平台配置。未指定语速时为 `1.0`，
情绪与表达指令为空；当前 `configure` 不提供保存语速、情绪的选项。
网页上次选择只恢复试听界面，不自动成为正式配音默认值。
用户明确要求沿用试听组合时，读取对应平台的 `preferences.json` 草稿，
将可兼容的音色、语速、文案、模型参数等显式传给正式配音；试听标签须按
正式接口支持的方式转换，不能直接复制 `preview` 专用选项或承诺效果完全一致。

输出优先使用用户指定位置；否则在有效的当前项目下创建描述性配音子目录，
视频工程可按 [接入说明](references/video-handoff.md) 放到 `public/voiceover`。
没有有效项目，或当前目录仅为技能、工具源码、临时目录、可视化缓存时，
先询问外部输出位置。中间文案、脚本、日志与结果均留在输出项目中；
试听缓存和服务数据仍沿用音色库的专用数据目录。相对路径按用户项目解析，
写入前核实实际路径及父目录联接，不将生成内容放入技能或工具源码目录。

## 音色目录与组合试听

豆包 3.0 的完整音色、情绪、说话方式、节奏、音高、音量及独立人声见
[references/doubao-3-catalog.md](references/doubao-3-catalog.md)。
百炼当前 Flash 模型的官方目录保存在
[references/bailian-3.1-catalog.json](references/bailian-3.1-catalog.json)。
平台参数不混用，目录不保证账号已经获准使用其中每个音色。

网页选音和组合试听使用内置[音色库](references/voice-library.md)，
它有各平台独立区域，复用这里的配置和缓存。命令行也可以使用：

```powershell
python <script> catalog --provider doubao --kind emotion
python <script> preview --provider doubao --voice 团子 --emotion 开心 --delivery 轻柔 --speed 1.05
python <script> preview --provider bailian --voice longanhuan_v3.1 --instructions "温暖自然"
python <script> samples
```

`preview` 普通文本限 1–150 字符；SSML 源码最多 2000 字符、朗读文本最多 150 字符。
省略文本时使用固定试听句；先加 `--dry-run`
检查不会收费。已有组合复用缓存；`--take 2` 请求另一个可能收费的版本。
音频保存在 `<语音数据目录>/samples`，不放技能目录。
`preview --pause-after 0.5` 可在试听末尾本地追加静音，范围 0–60 秒，
默认 0；下载音频包含此停顿。仅改变停顿时复用基础语音缓存，不再次收费。
豆包的各类分类参数使用官方 inline tags；百炼通过 `--instructions` 表达情绪。
这些试听选项属于 `preview`，正式配音 `synthesize` 的参数保持下述约定。

## 校验模型参数

需要高级参数、SSML、原生字幕或特殊音频格式时，先读
[references/model-inputs.md](references/model-inputs.md)，按所选模型确定字段、
单位、限制和依赖；不能从另一平台或代际推断同名参数。
`preview` 与 `synthesize` 均支持 `--model-params-file <UTF8.json>`、
`--model-params <JSON>` 和 `--input-mode ssml`。文案、模型、音色、
语速和普通指令使用独立入口，不重复覆盖。完整 SSML 不拆开标签；
本地 `pause_after` 与模型原生静音分别处理，具体映射和范围见参数说明。
拒绝跨平台字段和无效范围，网页控件不代表账号已开通能力。
`--dry-run` 展示无凭据的实际请求，不发付费请求。

## 执行配音

从请求中提取平台、可选模型版本、原文、音色、语速倍率、可选情绪及输出位置。
平台别名：豆包 / doubao；百炼 / 阿里 / aliyun / bailian。
按上文确定默认值与输出；仅澄清缺失的必要信息。默认模型音色不能与旧模型混用。
音色须用真实官方 ID，中文名称先查对应平台参考文档，不编造映射。
豆包通过 `synthesize --model 2.0` 或 `--model 3.0` 临时选模型，不改已保存默认值。
切换代际且没有指定音色时，使用目标代际的默认音色；显式音色须与目标模型匹配。

将原文写入 UTF-8 文件，避免命令行转义；不要擅自改稿。
单段运行：

```powershell
python <script> synthesize --provider bailian --text-file <utf8.txt> --voice longanhuan_v3.1 --speed 1.1 --emotion "温暖、自然" --output <absolute-output-directory> --fps 30 --public-prefix voiceover
```

多分镜使用 `--segments-file <json>`，结构为：

```json
{"segments":[
  {"id":"intro","text":"第一段原文。","pause_after":0.3},
  {"id":"explain","text":"第二段原文。","speed":1.1,"emotion":"兴奋"}
]}
```

每段可覆盖 `voice`、`speed`、`emotion`、`instructions`、`pause_after`。
还可覆盖 `model_params` 对象及 `input_mode`；对象是整段覆盖，不隐式合并。
命令行值作为未覆盖字段的默认值。先用相同参数加 `--dry-run` 检查模型、
数值变速方式和分段；这不发请求也不计费。生成命令会调用付费接口，
用户明确要求生成配音时按其请求执行；仅配置、询问能力或测试技能时不调用。

脚本限制语速为 0.5–2.0 倍；豆包和新 Qwen-Audio-TTS 原生传数值，
旧 Qwen3 用 FFmpeg `atempo`，清单中记录实际使用方式。
情绪是表达指令，效果随模型和音色而变；旧模型支持范围见平台参考文档。

## 处理失败

失败不自动重发收费 POST。已成功的分镜保留；检查原因后用原参数及 `--resume`
继续，只有文本、参数及文件校验均匹配的分镜会复用。超时的那一段可能已计费，
不要承诺重试免费；不无限换模型、地域或凭据重试。

官方接口可能更新；出现鉴权、模型权限或参数兼容错误时，查对应参考文档中的
官方链接核实，再做有依据的修改。不得回显完整请求头、密钥或带签名下载 URL。

## 验证与交付

读取 `manifest.json`，验证 WAV 可解码、时长大于零，然后给出主音频、
清单的绝对路径。只有用户需要对应视频框架时才加 `--handoff remotion|hyperframes|all` 并交付接入片段；默认不生成框架专用文件。有必要试听时直接展示本地 `audio.wav`。
交付结构和接入方法见 [references/video-handoff.md](references/video-handoff.md)。

时长来自实际 PCM 采样数。开启官方字幕参数且平台实际返回时，保存真实
`words` 和来源，合并时按音频时长与本地静音调整偏移；未返回时不估算或伪造。
仅有场景时间不能当作逐字对齐；平台无对齐数据时可另走 ASR/强制对齐。
指定原生输出参数时保留接口原始音频，供需要原编码或 AIGC 元数据时使用；
重新封装的统一 WAV 不保证保留原容器元数据。
