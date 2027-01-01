# 视频服务首次配置

需要 Node.js 18+。从技能目录运行下列离线检查，或从任务目录使用脚本绝对路径：

~~~powershell
node scripts/video.mjs check
~~~

check 不验证远程余额或权限。按返回的配置位置在本机填写需要的 SEEDANCE_API_KEY 或 MINIMAX_API_KEY；两者分别使用对应模型分组权限，不把密钥发到对话或放进命令行参数。

新安装使用 [运行配置模板](../config/runtime.example.json)：凭据默认位于 `~/.config/sanbao-video-gen/.env`，不依赖智能体目录。已有其他位置的凭据用 `HEIHUZI_ENV_FILE` 或运行配置显式指定，不自动迁移或重置。需要改服务地址或密钥文件位置时，复制模板为技能目录 config/runtime.json，只修改对应字段，不覆盖已有文件；相对路径以技能目录为基准。

也可在启动智能体前通过同名环境变量提供分组 Key。HEIHUZI_BASE_URL 和 HEIHUZI_ENV_FILE 分别覆盖服务地址与凭据路径。凭据优先级为分组环境变量、密钥文件内分组变量、通用 HEIHUZI_API_KEY；通用变量只用于用户明确知道所属分组的旧流程，不授权切换平台。

用户可在[现有服务控制台](https://code.heihuzi.ai/register)注册或登录。Seedance Key 使用「Seedance 视频」分组，MiniMax Key 使用「MiniMax 视频」分组。运行配置缺失字段、字段类型错误或未知字段均会报错，不以覆盖现有配置掩盖错误。报告实际缺口和本机配置位置，保留待处理任务；配置后再运行 check。注册、充值与配置说明都不等于提交视频生成任务。
