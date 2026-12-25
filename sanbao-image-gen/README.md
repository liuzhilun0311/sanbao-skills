# sanbao-image-gen(图片生成服务)

根据文字生成图片，或根据本地参考图编辑图片，保存到本机并在对话中展示。支持 GPT Image 2.5、2.6 和 Nano Banana 2.1；GPT Image 2.6 还可生成 GIF 动图。GPT Image 2.5 支持单参考图 alpha 遮罩编辑。不支持视频生成或交互画布编辑。

## 配置

需要 Node.js 22+，无需安装 npm 依赖。将整个 `sanbao-image-gen` 放入智能体的技能目录。

首次注册、模型权限、密钥和绘图默认值统一按 [首次配置](references/setup.md) 操作；该说明同时供人工配置和智能体排障使用。只初始化缺失文件，保留已有设置，不把密钥发到对话。

## 使用

在对话中调用 `$sanbao-image-gen`，说明画面要求；编辑图片时同时提供本机图片路径。

| 模型 | 调用名称 |
| --- | --- |
| GPT Image 2.5 Flare / Sunburst | `flare25` / `sunburst25` |
| GPT Image 2.6 Flare / Sunburst | `flare26` / `sunburst26` |
| Nano Banana 2.1 | `banana21`，也可说 `banana` 或“香蕉” |

```text
$sanbao-image-gen 生成一张海边落日图片
$sanbao-image-gen 用 banana21 生成海边落日，2K
$sanbao-image-gen 用 sunburst26 将这张本地图片改成水彩风格：C:/images/beach.png
$sanbao-image-gen 用 flare26 生成海浪 GIF，9 帧，每帧 200 毫秒
```

初始默认为 `flare25`、1K、低质量、1:1、1 张，结果保存在执行目录的 `image_output/`。单次要求直接写在请求中；长期默认值可通过对话修改，或编辑 `config/extend.md`。完整可选参数见[配置模板](config/extend.example.md)。

未指定模型、清晰度或质量时，会提示当前设置和可选项，不另选就按当前值执行。提示默认开启，可说“关闭参数提示”或“开启参数提示”。需要生成后的参数摘要时，可说“显示图片信息”。
