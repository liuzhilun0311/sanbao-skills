# 其他技能调用契约

调用方通过 `--execution-config <绝对JSON路径>` 提供单次任务快照。普通独立调用不需要快照。

## 快照字段

`schema_version` 为 `1`，`request_defaults` 必须包含下列全部字段：

```text
GPT_IMAGE2_MODEL
GPT_IMAGE2_N
GPT_IMAGE2_MODE
GPT_IMAGE2_RESOLUTION
GPT_IMAGE2_ASPECT_RATIO
GPT_IMAGE2_QUALITY
GPT_IMAGE2_BACKGROUND
GPT_IMAGE2_OUTPUT_FORMAT
GPT_IMAGE2_OUTPUT_COMPRESSION
GPT_IMAGE2_MODERATION
GPT_IMAGE2_SHOW_INFO
```

可选绘图字段为 `GPT_IMAGE2_SIZE`、`GPT_IMAGE2_COMPLEXITY`、`GPT_IMAGE2_FRAME_COUNT`、`GPT_IMAGE2_FRAME_DURATION_MS`、`GPT_IMAGE2_THINKING_LEVEL`。未提供时按空值处理，不继承本机对应默认。

值仅允许字符串、数字或布尔值。可选项使用空字符串清除配置默认。快照覆盖绘图环境默认，冲突的命令行绘图参数在提交前被拒绝。

顶层还可提供 `prompt_settings`、`prompt_supplements`、`references`、`scheduling`、`storage`、`limits` 作为调用方任务元数据。提示词、实际参考图路径和输出目录仍由对应命令行参数提供，不从任务元数据推断。

## 凭据与执行范围

快照及其元数据不得包含密钥、认证信息、服务地址、端点、超时或重试配置。使用 sanbao-image-gen 自己的本机配置或进程环境，不导入其他技能的凭据。请求使用 `code.heihuzi.ai` 的 HTTPS 服务，本机回环 HTTP 仅用于测试。

调用方负责内容规划、专业审核、任务证据、预算和额外生成授权。快照不授权增加图片数量或额外重试。完整快照调用不展示普通用户调用的参数提示。

## 返回结果

从 `result = {...}` 取得 `status`、`images[i].path`、`metadata_path`、`errors`、`warnings` 及可选的 `info_summary`。部分失败时保留成功图片；`metadata_path` 为空不代表图片未生成。

接口成功或文件校验通过不等于专业内容审核通过。将真实结果交还调用方，由其按任务要求完成审核和交付。
