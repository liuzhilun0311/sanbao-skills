# 默认参数与完整选项

技能：`sanbao-image-gen`

## 参数选择

设置绘图时默认使用的模型、张数、分辨率、比例、质量及保存目录等参数。直接修改下方 JSON 中的对应值，可选项及含义见“参数说明”；`""` 表示不指定。

```json
{
  "version": 1,
  "defaults": {
    "model": "gpt-image-2.5-flare",
    "n": 1,
    "resolution": "1k",
    "aspect_ratio": "1:1",
    "quality": "low",
    "background": "",
    "output_format": "png",
    "output_compression": "",
    "moderation": "",
    "out_dir": "./image_output",
    "show_info": false,
    "show_parameter_notice": true
  }
}
```

## 参数说明

| **参数名称** | **必选/可选** | **当前默认值** | **用户选择** | **参数意义及可选项** |
| -------- | --------- | --------- | -------- | ------------ |
| 模型 `model` | 可选 | `gpt-image-2.5-flare` | | `gpt-image-2.5-flare`：`flare25`，兼容 `flare` / `2.5`。<br>`gpt-image-2.5-sunburst`：`sunburst25`，兼容 `sunburst`。<br>`gpt-image-2.6-flare`：`flare26` / `2.6`。<br>`gpt-image-2.6-sunburst`：`sunburst26`。<br>`gemini-nano-banana-2.1`：`banana21`，兼容 `banana` / `香蕉`。密钥配置见 README。 |
| 生成张数 `n` | 可选 | `1` | | 2.6 支持 `1`～`10`，含参考图编辑。2.5/Banana 保留技能上限 `1`～`4`；带参考图固定 `1`。Banana 多图由独立请求完成。2.5 的服务文档已验证 1、2 张，技能上限不代表服务最大值。 |
| 分辨率档位 `resolution` | 可选 | `1k` | | 控制请求的尺寸等级。<br>`1k`：1K 档。<br>`2k`：2K 档。<br>`4k`：4K 档。<br>实际像素随模型及比例变化，可能取整。 |
| 图片比例 `aspect_ratio` | 可选 | `1:1` | | 使用宽:高格式；未标注模型的选项三模型共用。<br>`1:1`：正方形。<br>`3:2`：横版。<br>`2:3`：竖版。<br>`4:3`：横版。<br>`3:4`：竖版。<br>`5:4`：横版。<br>`4:5`：竖版。<br>`16:9`：宽屏横版。<br>`9:16`：手机竖版。<br>`21:9`：超宽横版。<br>`2:1`：宽横版，仅 GPT。<br>`1:2`：长竖版，仅 GPT。<br>`9:21`：超长竖版，仅 GPT。<br>`1:4`：长条竖版，仅 Banana。<br>`4:1`：长条横版，仅 Banana。<br>`1:8`：极长竖版，仅 Banana。<br>`8:1`：极长横版，仅 Banana。 |
| 质量 `quality` | 可选 | `low` | | GPT 使用图像质量档位。<br>`auto`：自动。<br>`low`：低。<br>`medium`：中。<br>`high`：高。<br>`xhigh`：更高。<br>`max`：最高。<br>Banana 仅将 `low` 映射为最低思考档，其余均为默认思考档。 |
| 背景 `background` | 可选 | `""` | | 控制 GPT 的背景处理。<br>`""`：不指定。<br>`auto`：服务自动决定。<br>`opaque`：不透明。<br>`transparent`：透明，仅 GPT，必须用 PNG/WebP。<br>Banana 不发送该参数，背景写入提示词。 |
| 输出格式 `output_format` | 可选 | `png` | | `""`：不指定。GPT 支持 `png` / `jpeg` / `webp`；2.6 另支持 `gif`。透明底需 PNG/WebP。Banana 接受不指定、`png` 或 `jpeg`，仅为格式预期，不发送编码字段；官方实测返回 JPEG，按实际文件保存。 |
| 输出压缩 `output_compression` | 条件可选 | `""` | | 仅 GPT 的 JPEG/WebP 适用。<br>`""`：不指定，使用服务默认。<br>`0`～`100`：自定义整数，效果由服务决定。<br>其他情况必须留空。 |
| 内容审核模式 `moderation` | 条件可选 | `""` | | 仅 GPT 适用，实际行为由服务决定。<br>`""`：不指定。<br>`auto`：自动审核。<br>`low`：服务支持的较宽松审核设置。<br>Banana 必须留空。 |
| 图片保存目录 `out_dir` | 可选 | `./image_output` | | 图片及生成记录的保存位置。<br>相对路径：例如 `./image_output`，以执行时工作目录为基准。<br>绝对路径：例如 `F:/images`，保存到指定位置。<br>Windows JSON 路径使用 `/` 或 `\\`。 |
| 图片信息展示 `show_info` | 可选 | `false` | | 控制生成后是否显示图片信息，使用 JSON 布尔值。<br>`true`：显示模型、实际分辨率、请求比例、已保存张数、质量、输出格式、背景设置、总耗时、输入/输出 token。<br>`false`：不显示信息摘要。<br>多图显示请求合计 token；服务未返回时标注“未提供”。 |

提示词和参考图路径在本次任务中提供，不作为长期默认。优先级：命令行参数 > 同名进程环境变量 > `.env` 兼容的旧绘图项 > 本文件 > 内置默认。

`show_parameter_notice` 默认 `true`：用户未明确模型、清晰度或质量中的任一项时，生成前提示当前生效值与可选项，未修改就继续执行。改为 `false` 长期关闭；单次开关为 `--show-parameter-notice` / `--no-parameter-notice`，环境变量为 `GPT_IMAGE2_SHOW_PARAMETER_NOTICE`。与生成后的 `show_info` 摘要相互独立。

## 模型专属参数

以下键可按需加入上方 `defaults`；缺省均为 `""`。单次调用可用对应命令行参数覆盖。

| JSON 键 | 命令行参数 | 适用范围与取值 |
| --- | --- | --- |
| `size` | `--size` | 仅 GPT：`auto` 或 `宽x高`，如 `1536x864`。覆盖 resolution 和 aspect_ratio，并据尺寸记录请求比例。静态尺寸须 16 对齐、最长边不超过 3840、比例不超过 3:1、655360～8294400 像素。 |
| `complexity` | `--complexity` | 仅 2.6：`low` / `medium` / `high`，与 quality 独立。 |
| `frame_count` | `--frame-count` | 仅 2.6 GIF：整数 2～16；省略由服务使用 9。 |
| `frame_duration_ms` | `--frame-duration-ms` | 仅 2.6 GIF：至少 20 的整数；服务按 10ms 取整，省略使用 200。 |
| `thinking_level` | `--thinking-level` | 仅 Banana：`minimal` / `medium` / `high`。覆盖 quality 的兼容映射；无显式值时保留旧行为。 |

GIF 固定每帧 512x512、1:1，不使用 1K/2K/4K 换算；可省略 `size` 或设为 `512x512`。显式的其他尺寸、非方形比例和透明 GIF 会在请求前被拒绝。帧参数不能用于静态图。GPT Image 2.5 支持单张参考图的同尺寸 PNG alpha 遮罩编辑（`--mask`），2.6/Banana 不支持；不提供远程 URL 参考图或流式预览。

## 单次任务输入与固定限制

提示词必需，通过 `--prompt` 或位置参数传入；参考图可选，通过重复的 `--image` 传入本机 PNG、JPEG、WebP 路径，不接受远程 URL。GPT 最多 16 张参考图，Banana 最多 14 张，每张不超过 10MB。Banana 编码后的请求体上限为 95,000,000 字节。这些是固定能力限制，不是可调配置。

上述 GPT 16 张是技能沿用的客户端上限；2.5/2.6 服务页实际验证的是 1、2 张，未据此声称服务验证到 16 张。服务验证范围和来源见 [API 模型说明](../references/api-models.md)。

`--check-config`、`models`、`--help`、`--dry-run` 是检查或执行命令；`--execution-config` 是调用方的单次任务快照路径，不保存为默认。完整选项通过脚本 `--help` 查询。

## 覆盖与兼容

通用绘图环境变量：`GPT_IMAGE2_MODEL`、`GPT_IMAGE2_N`、`GPT_IMAGE2_RESOLUTION`、`GPT_IMAGE2_ASPECT_RATIO`、`GPT_IMAGE2_QUALITY`、`GPT_IMAGE2_BACKGROUND`、`GPT_IMAGE2_OUTPUT_FORMAT`、`GPT_IMAGE2_OUTPUT_COMPRESSION`、`GPT_IMAGE2_MODERATION`、`GPT_IMAGE2_OUT_DIR`、`GPT_IMAGE2_SHOW_INFO`。环境变量及 `.env` 中的同名绘图项优先于本文件；明确为空的环境变量可清除对应可选默认。

调用方完整任务快照覆盖绘图环境默认值，冲突的命令行绘图参数会被拒绝；快照不得包含密钥或服务地址等运行配置。

模型专属绘图环境变量：`GPT_IMAGE2_SIZE`、`GPT_IMAGE2_COMPLEXITY`、`GPT_IMAGE2_FRAME_COUNT`、`GPT_IMAGE2_FRAME_DURATION_MS`、`GPT_IMAGE2_THINKING_LEVEL`。完整任务快照未提供这些字段时按空值处理，不继承本机专属默认。
