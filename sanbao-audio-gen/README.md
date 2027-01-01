# sanbao-audio-gen(语音生成)

通过豆包或阿里云百炼，将文字生成为本地配音。支持音色、语速、情绪、分段和停顿，导出 WAV、实际时长清单及 Remotion / Hyperframes 接入片段。不提供声音克隆或语音识别。

适合视频旁白、课程讲解和分镜配音。可以在对话中直接提出要求，也可以使用命令行生成音频。情绪效果取决于平台、模型和音色，旧版百炼 Qwen3 Flash 不支持情绪指令。

## 安装

需要 Python 3.10 或更新版本，运行脚本仅使用 Python 标准库。使用旧版百炼 Qwen3 模型的数值变速，或选择需要解码、重采样的音频格式时，另需安装 FFmpeg 并将其加入 PATH。

安装位置由所用智能体的技能发现配置决定。移动技能不改变独立保存的凭据、试听缓存和偏好数据目录。
下列配置检查可从技能目录执行；正式任务从外部项目目录通过脚本绝对路径调用，
文案和成品均放在该项目中。

## 首次配置

1. 运行本地检查：

   ```powershell
   python scripts/voice_bridge.py status
   ```

   此命令不发送生成请求，不验证远程密钥或模型权限。只配置需要使用的平台。

2. 准备所选平台的凭据：

   豆包需要在语音控制台获取 API Key 并开通对应模型权限，详见 [豆包配置](references/doubao.md)。百炼需要对应地域的 API Key 和工作空间 ID，详见 [百炼配置](references/bailian.md)。

3. Windows 用户可在本机交互终端保存凭据，密钥输入隐藏：

   ```powershell
   python scripts/voice_bridge.py configure doubao --save-key
   # 使用百炼时执行下面的命令；缺少工作空间 ID 时会先询问。
   python scripts/voice_bridge.py configure bailian --save-key
   ```

   Windows 使用当前用户 DPAPI 加密保存密钥。其他系统通过进程环境提供 `DOUBAO_TTS_API_KEY` 或 `DASHSCOPE_API_KEY`；脚本不会自动加载 `.env` 文件。环境变量优先于已保存密钥。

默认配置位于 `$XDG_CONFIG_HOME/sanbao-audio-gen/config.json`（默认 `~/.config/sanbao-audio-gen/config.json`）；Windows 使用 `%APPDATA%/sanbao-audio-gen/config.json`。配置由 `configure` 创建，不需要复制到技能目录。`VOICE_BRIDGE_CONFIG` 可指定其他本机配置文件。

[配置示例](config/config.example.json) 仅展示字段，不含凭据，也不会被自动加载。工作空间占位符需要替换成自己的值。更详细的设置和模型切换见 [配置说明](references/configuration.md)。

长期默认值可这样设置：

```powershell
python scripts/voice_bridge.py configure doubao --voice multi_female_tuanzi_v3_uranus_bigtts
python scripts/voice_bridge.py configure bailian --voice longanhuan_v3.1 --workspace "你的工作空间ID" --region china
```

## 对话使用

在对话中仅调用 `$sanbao-audio-gen` 时，直接打开内置音色库；
也可明确要求选音色或试听。需要正式配音时，说明原文、平台和所需音色等参数：

```text
$sanbao-audio-gen 用豆包生成配音，音色团子，语速 1.05，原文：欢迎来到今天的分享。
$sanbao-audio-gen 用百炼生成温暖自然的配音，原文使用我提供的 UTF-8 文本文件。
$sanbao-audio-gen 将这份文案分成两段配音，段间停顿 0.5 秒，保存到我指定的目录。
```

单次要求直接写在请求中，不会更改已保存的默认设置。音色、模型等可明确要求“设为默认”；
正式配音未指定语速时为 1.0，未指定表达指令时为空，当前不支持保存这两项默认值。
音色库会独立记住上次的选择，但不会自动更改正式配音配置；需要沿用时明确说明。

网页选音和组合试听已内置，无需安装其他技能。仅打开网页不调用付费生成，
缺少凭据时仍可浏览。命令行可运行 `python library/scripts/library_server.py --open`。
详细行为见[音色库使用说明](references/voice-library.md)。

## 命令行使用

把文案保存到外部项目的 UTF-8 文件，用实际绝对路径替换以下占位符：

```powershell
python <absolute-voice_bridge.py-path> synthesize --provider bailian --text-file <absolute-text-path> --voice longanhuan_v3.1 --output <absolute-external-output-directory> --dry-run
```

此示例仅检查参数，不生成音频、不收费。正式生成时移除 `--dry-run`，结果保存到指定的外部目录。正式生成会调用所选平台的付费接口，需有可用额度和模型权限。

不要把密钥写入命令参数或文案文件。生成失败后先核对原因与平台记录，超时请求可能已计费；分段任务可使用原参数加 `--resume` 复用已成功的音频。

完整参数运行 `python scripts/voice_bridge.py --help` 查看；分段输入与高级模型参数见 [SKILL.md](SKILL.md) 和 [参数说明](references/model-inputs.md)。

## 生成结果

| 文件 | 用途 |
| --- | --- |
| `audio.wav` | 合并后的完整配音，包含指定的停顿 |
| `clips/` | 每段独立音频 |
| `manifest.json` | 实际时长、分段位置和生成参数 |
| `remotion.tsx` / `hyperframes.html` | 仅用 `--handoff remotion`、`hyperframes` 或 `all` 时生成的可选视频接入片段 |
| `checkpoint.json` | 分段任务恢复信息 |

详细用法见 [视频接入说明](references/video-handoff.md)。时长来自实际音频；逐字时间数据取决于平台是否返回，不会自动估算字幕。

试听缓存默认保存在 `<语音数据目录>/samples`；数据目录由 `VOICE_BRIDGE_DATA` 覆盖，否则为 `$XDG_DATA_HOME/sanbao-audio-gen`（默认 `~/.local/share/sanbao-audio-gen`）；Windows 使用 `%LOCALAPPDATA%/sanbao-audio-gen`。
