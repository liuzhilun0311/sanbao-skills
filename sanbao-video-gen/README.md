# sanbao-video-gen(视频生成)

通过黑胡子 AI 服务调用 Seedance 或 MiniMax，将文字、图片或参考视频生成本地 MP4。
适合短片、分镜动画、图片转视频和参考画面的动作生成，支持查询进度、下载成片、
删除已结束任务，以及 Seedance 素材与素材组管理。

| 模型 | 清晰度 | 时长 |
| --- | --- | --- |
| Seedance 2.0 | 480p、720p、1080p、4k | 4–15 秒 |
| Seedance 2.0 Fast / mini | 480p、720p | 4–15 秒 |
| Seedance 2.5 | 480p、720p、1080p | 4–30 秒 |
| MiniMax H3 Max | 480P、768P | 5–15 秒 |
| MiniMax H3 | 768P、2K | 4–15 秒 |

以上模型均支持文字、首尾帧、参考图和参考视频；只有 MiniMax H3 支持单独尾帧。
默认 Seedance 2.0 Fast、480p、5 秒。接口按官网文档接入，实际可用性取决于账号权限和服务状态。

## 准备与安装

需要 Node.js 18+，无需安装 npm 依赖。使用本机图片时还需安装 FFmpeg，
确保 `ffprobe` 在 PATH 中，用于读取图片尺寸；使用公网图片链接不需要此依赖。
正式生成需要对应服务分组的 API Key 和可用余额。

将整个目录以 `sanbao-video-gen` 名称放入所用智能体的技能目录。
本机共享安装位置为 `~/.agents/skills/sanbao-video-gen`。下列配置检查与离线校验可从技能目录执行；
正式任务从外部项目目录通过脚本绝对路径调用。

## 首次配置

凭据分组、配置文件位置、环境变量优先级与离线检查统一见 [首次配置说明](references/setup.md)。只配置需要使用的平台，保留已有设置；完成本机配置后再次运行 `node scripts/video.mjs check`。

## 对话使用

```text
使用 $sanbao-video-gen 做一段海浪拍打沙滩的 5 秒视频。
使用 $sanbao-video-gen 用我提供的两张图片分别作为首帧和尾帧，先告诉我生成设置。
使用 $sanbao-video-gen 用 MiniMax H3 生成 5 秒视频，768P，使用我给的图片作为尾帧。
使用 $sanbao-video-gen 参考这个视频的运镜和这两张图片的角色，生成 10 秒视频。
```

可以指定模型、清晰度、时长、比例、输入素材用途和保存目录。提交前会说明生成设置及付费范围；
已有明确授权时直接执行。正式生成会将文案及指定图片发送至所配置的服务。
参考视频需要公网 HTTPS 链接，本机视频不能直接传入，也不会被自动上传到其他站点。

## 命令行使用

从技能目录运行，先离线检查，再根据需求创建任务：

```text
node scripts/video.mjs check
node scripts/video.mjs models
node scripts/video.mjs create --prompt "海浪拍打沙滩" --dry-run
```

`--dry-run` 仅离线检查参数，不读取密钥、不创建任务。确认后移除此选项正式提交，会调用付费接口，
返回 JSON 中的 `task_id`。用实际任务号替换下面的占位文字：

```text
node scripts/video.mjs status <task_id> --provider seedance
node <absolute-video.mjs-path> wait <task_id> --provider seedance --out <absolute-external-output-directory>
```

MiniMax 任务使用 `--provider minimax`。保存过的任务可以省略平台；
旧任务按已知任务号前缀识别，未知格式需要明确平台。
`wait` 默认 Seedance 每 10 秒、MiniMax 每 5 秒查询，本次最多等待 1800 秒；
超时不取消任务，继续查询原任务即可，不必再次生成。

更多用法：

```text
node scripts/video.mjs create --model seedance-2.5 --prompt "首尾自然过渡" --first-frame ./start.png --last-frame ./end.png --duration 10 --dry-run
node scripts/video.mjs create --model minimax-h3 --prompt "镜头移动到尾帧" --last-frame ./end.jpg --resolution 768P --dry-run
node scripts/video.mjs create --model seedance-2.0-mini --prompt "参考视频的运镜" --reference-video https://example.com/ref.mp4 --reference-video-duration 5 --dry-run
```

首尾帧不能与参考图、参考视频混用。Seedance 2.5 帧模式必须使用 `adaptive` 比例；
MiniMax 帧模式省略比例。文案较长时可用 `--prompt-file ./narration.txt` 读取 UTF-8 文件。
完整字段、图片和视频限制见 [模型与任务协议](references/models.md)。

## 结果与恢复

`wait` 成功后将 MP4 保存到指定目录，返回绝对 `file` 路径及实际模型、清晰度、时长和用量。
下载先写临时文件，同名成品追加序号；下载失败不会替换旧视频。
输出目录需要支持硬链接。Seedance 成片链接有效期为 24 小时，建议完成后及时下载。

任务记录保存在密钥文件同目录的 `video-tasks.json`，保留平台、参数、结果和恢复信息，
不保存密钥或完整文案。活动任务保留，已结束任务保留最近 50 条。
费用查询使用同一 Key 的累计用量差额，可能含并发任务；“暂未查到”不代表免费。
`wait --no-cost` 可关闭费用查询及摘要，创建时仍会记录提交前用量。

网络中断、查询超时或下载失败后，用原任务号继续 `status` 或 `wait`。
提交结果不明确且没有任务号时，先核对后台记录，不要立即重新生成。

## 素材与任务管理

需要在多个视频中复用虚拟人物时，可创建 Seedance 素材组与素材，等待审核为 `Active` 后，
通过 `--reference asset://asset-ID` 引用。素材管理不收费，生成视频另行计费。
素材会到期，请保留原图。操作及 JSON 示例见 [素材管理说明](references/assets.md)。

删除已结束任务前先保存成片：

```text
node scripts/video.mjs delete <task_id> --provider seedance
```

MiniMax 只删除成功任务，Seedance 只删除已结束任务。删除不会停止生成或退还已扣费用，
删除后无法再通过查询取得视频链接。
