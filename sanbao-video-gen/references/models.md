# 模型与任务协议

2026-11-27 从官网入口逐项打开以下页面核对；开发验证为离线测试，未提交付费视频。
官网能力描述不等于已验证当前账号的在线权限。

- [Seedance 创建](https://docs.heihuzi.ai/cn/api-reference/videos/seedance/create)
- [Seedance 查询](https://docs.heihuzi.ai/cn/api-reference/videos/seedance/status)
- [Seedance 删除](https://docs.heihuzi.ai/cn/api-reference/videos/seedance/delete)
- [MiniMax 创建](https://docs.heihuzi.ai/cn/api-reference/videos/minimax-v2/create)
- [MiniMax 查询](https://docs.heihuzi.ai/cn/api-reference/videos/minimax-v2/query)
- [MiniMax 删除](https://docs.heihuzi.ai/cn/api-reference/videos/minimax-v2/delete)
- [Seedance 素材管理](https://docs.heihuzi.ai/cn/api-reference/videos/seedance/assets)

## 模型

| 别名 | 官方模型 ID | 清晰度 | 时长 | 参考图 / 视频上限 |
| --- | --- | --- | --- | --- |
| seedance-2.0 | doubao-seedance-2-0-260128 | 480p / 720p / 1080p / 4k | 4–15 秒 | 9 / 3 |
| seedance-2.0-fast | doubao-seedance-2-0-fast-260128 | 480p / 720p | 4–15 秒 | 9 / 3 |
| seedance-2.0-mini | doubao-seedance-2-0-mini-260615 | 480p / 720p | 4–15 秒 | 9 / 3 |
| seedance-2.5 | doubao-seedance-2-5-260628 | 480p / 720p / 1080p | 4–30 秒 | 30 / 10 |
| minimax-h3-max | MiniMax-H3-Max | 480P / 768P | 5–15 秒 | 9 / 3 |
| minimax-h3 | MiniMax-H3 | 768P / 2K | 4–15 秒 | 9 / 3 |

所有模型均支持文生视频、首帧、首尾帧、参考图、参考视频。官方模型 ID 也可直接用作 `--model`。
默认 Fast、480p、5 秒；其他模型默认其清晰度列表第一项。分辨率输入不区分大小写，输出规范化。
Seedance 可用 `duration=-1` 自动决定；其他情况为表中范围内的整数。

## 内容映射

`--prompt` 或 `--prompt-file` 生成一项 `{"type":"text","text":"原文"}`。
图片生成 `{"type":"image_url","image_url":{"url":"…"},"role":"…"}`，
对应 `--first-frame` / `--last-frame` / 重复 `--reference` 的角色为
`first_frame` / `last_frame` / `reference_image`。
重复 `--reference-video` 生成
`{"type":"video_url","video_url":{"url":"…"},"role":"reference_video"}`。

首尾帧与参考素材互斥；参考图和参考视频可以同时使用。只有 MiniMax H3 可以单独给尾帧。
素材 ID 仅 Seedance 的参考图可用，写为 `asset://asset-ID`；首尾帧不接受素材 ID。
正式提交前脚本调用 `GetAsset` 验证 `Active`，dry-run 不联网验证。

六种固定比例为 `16:9`、`4:3`、`1:1`、`3:4`、`9:16`、`21:9`。
Seedance 另支持 `adaptive`，帧模式默认 adaptive，否则默认 16:9；
2.5 帧模式只能 adaptive。MiniMax 帧模式不传比例；纯文字默认 16:9；
参考素材模式省略时由服务自动选择。

## 素材校验

请求体不超过 64 MB，脚本保守按 64,000,000 字节检查 Base64 后的正文。
本机图片由文件头识别格式，`ffprobe` 校验可解码和宽高，原始文件不做压缩或重采样。
公网图片只校验 HTTPS URL，不下载预审；格式、尺寸、真实内容仍以服务端为准。

| 输入要求 | Seedance | MiniMax |
| --- | --- | --- |
| 图片格式 | JPEG、PNG、WebP、BMP、TIFF、GIF、HEIC、HEIF | JPEG、PNG、WebP、HEIC、HEIF |
| 单图大小 | 小于 30 MB | 不超过 30 MB |
| 图片每边像素 | 300–6000 | 256–5760 |
| 图片宽高比 | 0.4–2.5 | 0.4–2.5 |
| 视频 | MP4/MOV，H.264/H.265，音频 AAC/MP3 | 同左，URL 路径必须以 .mp4/.mov 结尾 |
| 单视频大小 | 不超过 200 MB | 不超过 50 MB |
| 视频每边像素 | 300–6000，面积 407696–8295044 | 256–5760 |
| 视频宽高比 | 0.4–2.5 | 0.4–2.5 |
| 视频帧率 | 24–60 | 23.976–60 |

Seedance 2.0 系列及两款 MiniMax：单个参考视频 2–15 秒，总计不超过 15 秒；
Seedance 2.5：单个 2–30 秒，总计不超过 30 秒。
参考视频不接受本机路径或 Base64，仅接受 HTTPS 链接。
可用重复 `--reference-video-duration` 传入已知时长，按相同顺序逐个对应；
脚本校验声明的范围和总长，不声称实测过远程媒体。省略则提示交由服务校验。
远程视频的编码、大小、帧率与尺寸也由服务校验。

## 附加选项

- Seedance：`--generate-audio` / `--no-generate-audio` 映射 `generate_audio`，
  未指定则不发送该字段。此字段见官网素材引用示例。
- MiniMax：`--aigc-watermark` / `--no-aigc-watermark` 映射 `aigc_watermark`。
- 仅 MiniMax H3 Max：`--prompt-expansion-mode balanced` 映射
  `extra.prompt_expansion_mode`。未指定不发送，官网默认也为 balanced。

不接受跨平台字段，不提供任意 JSON 透传来绕过能力校验。
Seedance 的 `portrait`、`tools` 不接入；接口未提供视频任务列表。
2.5 的 1080p 和 2.0 的 4k 成片为 10bit H.265，部分播放器需要额外解码支持。

## 任务接口与恢复

服务根地址默认 `https://code.heihuzi.ai`，鉴权为对应分组的 `Authorization: Bearer`。

| 操作 | Seedance | MiniMax |
| --- | --- | --- |
| 创建 POST | /api/v3/contents/generations/tasks | /v2/video_generation |
| 查询 GET | /api/v3/contents/generations/tasks/{id} | /v2/query/video_generation/{task_id} |
| 删除 DELETE | /api/v3/contents/generations/tasks/{id} | /v2/video_generation/{task_id} |

创建响应读取 Seedance `id` 或 MiniMax `task_id`。查询读取 Seedance 顶层对象、
MiniMax 的 `task` 对象；成功链接分别在 `content.video_url` / `task.content.url`。
保留真实 `usage`：Seedance 为 token，MiniMax 为输出秒数、输入图数及参考视频秒数；
这不是货币价格，不自行换算。

优先用保存记录确定平台，无记录时只识别 `cgt-` / `video_`，未知格式需 `--provider`。
任务号接受字母、数字、下划线、连字符及内部点号，不以点号开头，不接受路径字符。
本机记录保留活动任务及最近 50 条终态任务。记录损坏不自动清空覆盖。
下载失败保留记录，同名文件追加序号；下载不向媒体主机发送 API Key。

Seedance 终态为 succeeded、failed、expired、cancelled；MiniMax 为 succeeded、failed。
仅删除已结束 Seedance 或成功 MiniMax；删除先查询验证，不当作取消接口。
Seedance 视频链接有效期 24 小时，MiniMax 链接也会过期，及时下载。
等待默认 10 / 5 秒轮询，超时后继续查原任务，不重新创建。

## 付费与失败

创建请求只发送一次，不自动重试。两平台合计最多 5 个未完成任务。
文档说明 Seedance 按实际 token，MiniMax 按成片秒数计费；参考视频可能增加费用，
MiniMax 超出免费张数的参考图也会增加费用，价格以平台当前分组和用量记录为准。
脚本沿用累计用量差额查询，可能包含并发任务；未知不当作零费用。

`UpstreamOutcomeUnknown`、`RefundPending`、网络中断或非 JSON 返回时，不盲目重交。
失败、取消和退款按实际服务状态与后台记录报告，不仅凭客户端报错承诺已退款。
