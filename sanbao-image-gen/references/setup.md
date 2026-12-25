# 首次配置与开通

需要 Node.js 22+，不安装 npm 依赖。以本技能目录为基准执行：

~~~powershell
node scripts/gpt-image2.mjs --check-config
~~~

该检查离线读取有效配置，不验证余额、远程权限或连通性。只初始化缺失文件，保留已有配置与待处理的生图请求。

1. 用户可在[现有服务平台](https://code.heihuzi.ai/register?aff=L5JCRAHZ4BGQ)注册或登录，根据需要开通模型权限并创建 Key；账号操作和充值由用户自行完成。
2. 将 [密钥模板](../config/.env.example) 复制为技能目录的 config/.env。GPT Image 使用 GPT_IMAGE_API_KEY；Nano Banana 使用 BANANA_IMAGE_API_KEY。只填写所用平台的变量，不互借凭据。
3. 如需持久绘图默认值，将 [默认值模板](../config/extend.example.md) 复制为 config/extend.md，并按其 JSON 字段修改。已有文件不覆盖。
4. 再次运行离线配置检查。向用户报告配置文件绝对路径、缺少的变量名或权限，不读取、回显密钥，不把占位符当作有效配置后提交请求。

仅介绍配置不会创建付费任务；恢复生成时仍保留原有模型、参数、输入素材及用户授权范围。
