# Sanbao Skills

Sanbao 维护的智能体技能集合，覆盖图文创作、图片与音视频处理、本地曲库、资料整理，以及项目和技能解读。

仓库目前包含 **17 个独立技能**，统一使用 `sanbao-` 前缀。可以按需安装单个技能；每个目录中的 `SKILL.md` 是该技能的使用入口，`scripts/`、`references/`、`assets/` 等是配套资源。

## 技能一览

| 技能 | 用途 | 典型任务 |
| --- | --- | --- |
| [sanbao-audio-gen](sanbao-audio-gen/SKILL.md) | 豆包、百炼音色选择与试听，将文字生成 WAV 配音 | 为视频文案选择音色并生成旁白 |
| [sanbao-content-gen](sanbao-content-gen/SKILL.md) | 将课程、技术材料或文章整理成成套图文，并按需导出阅读版和多平台内容 | 将课程资料整理为配图讲义、HTML/EPUB/PDF 和公众号内容 |
| [sanbao-github-trending-guide](sanbao-github-trending-guide/SKILL.md) | 查看和筛选 GitHub Trending，解释项目用途与上手门槛，持续记录导览 | 整理最近一周值得关注的 GitHub 项目 |
| [sanbao-image-deai](sanbao-image-deai/SKILL.md) | 对现有图片做颗粒、颜色、重采样、重压缩及元数据清理 | 批量调整图片质感；不用于判断图片是否由 AI 生成 |
| [sanbao-image-gen](sanbao-image-gen/SKILL.md) | 通过 GPT Image 或 Nano Banana 文生图、参考图编辑，并处理支持的透明图、GIF 和蒙版任务 | 根据描述生成插画，或修改参考图片 |
| [sanbao-image-to-prompt](sanbao-image-to-prompt/SKILL.md) | 从参考图片提炼画风提示词、可替换内容样板和风格卡片 | 保留参考图的画风，为新主题写提示词 |
| [sanbao-music-download](sanbao-music-download/SKILL.md) | 使用 musicdl 下载指定歌曲或 QQ/网易歌单，准备本地或 OneMusic 导入 | 下载用户指定歌单并整理结果 |
| [sanbao-music-lib](sanbao-music-lib/SKILL.md) | 从本地背景音乐库和歌曲库选曲，定位真实文件并按需复制到项目 | 根据视频情绪和使用位置推荐本地配乐 |
| [sanbao-pdf-to-images](sanbao-pdf-to-images/SKILL.md) | 将 PDF 按页导出为编号图片，自动分析清晰度并生成质量报告，可选文字水印 | 批量把讲义 PDF 转成 PNG 图片 |
| [sanbao-poster-gen](sanbao-poster-gen/SKILL.md) | 将标题、价格、日期、Logo、二维码等排成竖版中文海报或社交封面 | 制作课程招生海报、小红书封面 |
| [sanbao-project-explainer](sanbao-project-explainer/SKILL.md) | 解读项目用途、典型场景、部署准备和输入输出，推荐适合智能体的使用入口 | 判断一个项目能帮自己做什么，并把首次任务交给智能体 |
| [sanbao-project-skill-catalog](sanbao-project-skill-catalog/SKILL.md) | 展示指定本地项目或文件夹中的技能、用途和典型任务，默认查看当前工作目录 | 快速了解某个项目提供哪些技能，以及各技能适合处理什么任务 |
| [sanbao-skill-explainer](sanbao-skill-explainer/SKILL.md) | 无参数展示四列部署总览；可单独查看会话可用技能，也可按五节解读指定技能 | 查技能装在哪、当前能不能用，或了解某个技能的能力与调用方法 |
| [sanbao-skill-project-linker](sanbao-skill-project-linker/SKILL.md) | 将项目中的技能链接到智能体发现目录，管理副本替换、链接迁移和备份 | 以本仓库为唯一维护源，安装或更新本地技能入口 |
| [sanbao-video-gen](sanbao-video-gen/SKILL.md) | 使用 Seedance、MiniMax 生成视频片段，查询与下载任务，管理 Seedance 素材 | 根据文字、图片或首尾帧生成短视频片段 |
| [sanbao-watermark-gen](sanbao-watermark-gen/SKILL.md) | 给本地 PDF、HTML 和静态图片添加文字或 Logo 水印，支持预览和批处理 | 给一批课程资料添加统一水印 |
| [sanbao-xuexi-ziliao-baozang](sanbao-xuexi-ziliao-baozang/SKILL.md) | 采集微信“学习资料大宝藏”指定模块的资料页、网盘链接和展示图，生成可点击 Excel | 按模块整理资料清单与全部展示图，不下载网盘内文件 |

`sanbao-music-lib` 已合并原背景音乐库和歌曲库的检索能力。项目解读面向软件仓库；项目技能一览列出目标目录中的技能；技能解读面向已安装技能总览和指定技能的详细说明；实际安装和迁移由技能链接管理负责。

## 安装

将完整技能目录安装到所用智能体明确支持的技能发现目录。具体工具、浏览器和运行环境是否可用，仍需按目标技能检查。

### 方式一：使用宿主安装工具（可选）

若当前智能体提供 `skill-installer`，可给出技能的 GitHub 路径；没有该工具时直接使用下方的链接方式。例如：

```text
$skill-installer 安装这个技能：https://github.com/liuzhilun0311/sanbao-skills/tree/main/sanbao-image-to-prompt
```

也可以一次明确指定多个技能：

```text
$skill-installer 从 liuzhilun0311/sanbao-skills 安装 sanbao-project-explainer 和 sanbao-skill-explainer。
```

安装时保留完整技能目录，不能只复制 `SKILL.md`。这种方式安装的是副本，仓库更新后需另行更新已安装内容。

### 方式二：克隆仓库并建立链接

适合希望通过 Git 更新技能、只维护一份源文件的用户。需要 Git 和 Python 3.10+；Windows 使用目录联接（Junction），macOS/Linux 使用目录符号链接。

```sh
git clone https://github.com/liuzhilun0311/sanbao-skills.git
cd sanbao-skills
```

先预览安装计划。以下命令从仓库根目录运行，只选择两个技能；将 `<技能发现目录绝对路径>` 替换为所用宿主的真实目录：

```sh
python sanbao-skill-project-linker/scripts/link_skills.py link ./sanbao-project-explainer ./sanbao-skill-explainer --skills-dir "<技能发现目录绝对路径>"
```

确认计划后，加上 `--apply` 执行：

```sh
python sanbao-skill-project-linker/scripts/link_skills.py link ./sanbao-project-explainer ./sanbao-skill-explainer --skills-dir "<技能发现目录绝对路径>" --apply
```

将示例中的两个目录替换为需要安装的技能目录即可。macOS/Linux 如果使用 `python3` 命令，请相应替换 `python`。

已有同名副本或不同链接时，脚本默认拒绝覆盖。确实需要替换时，先去掉 `--apply` 并增加 `--replace` 查看计划，再加 `--apply` 执行；旧入口会备份到用户状态目录（macOS/Linux：`~/.local/state/sanbao-skill-project-linker/backups/`；Windows：`~/AppData/Local/sanbao-skill-project-linker/backups/`），也可用 `--backup-root` 指定绝对路径，结果中会给出清单位置。更多客户端、迁移与恢复说明见[技能链接管理](sanbao-skill-project-linker/SKILL.md)。

链接安装后应保留仓库目录。需要更新时在仓库中运行 `git pull --ff-only`；若有本地修改或分支分歧，先处理 Git 提示。移动仓库后需要重新建立链接。

### 确认安装与调用

安装到所用智能体明确支持的技能发现目录；自定义目录可用 `--skills-dir "<绝对路径>"`。`--client codex` 等参数只是对应目录的快捷写法，不代表所有技能对该宿主均已验证。通过宿主技能列表检查是否发现入口；必要时新建会话或重新加载。

调用示例（在智能体对话中输入，不是终端命令）：

```text
$sanbao-project-explainer 解读 <仓库链接或本地路径>，告诉我它能做什么、适合用在哪些场景、怎样交给智能体用，以及需要什么输入、能得到什么结果。

$sanbao-image-to-prompt 提炼这张参考图的画风，并写两段可替换主题的提示词。

$sanbao-music-lib 为这个三分钟的科普视频，从本地曲库选择适合开场和结尾的背景音乐。
```

## 依赖与首次配置

安装技能目录只添加工作流说明和配套文件，**不会自动安装 Python/Node.js、浏览器、软件包或配置 API Key**。只准备所选技能需要的依赖；配置细节以各技能的 `SKILL.md` 为准。

| 场景 | 主要准备 |
| --- | --- |
| 项目解读、技能解读、Trending 导览、图片提示词反推 | 智能体具备相应的文件读取、联网或看图能力；所需能力取决于输入来源 |
| 图片生成 | Node.js 22+，所选模型的服务权限与 API Key；见[首次配置](sanbao-image-gen/references/setup.md) |
| 视频生成 | Node.js 18+，对应模型分组的 API Key；使用本机图片时还需 FFmpeg 的 `ffprobe`；见[准备与安装](sanbao-video-gen/README.md)和[首次配置](sanbao-video-gen/references/setup.md) |
| 语音生成 | Python 3.10+，豆包或百炼配置；部分音频处理另需 FFmpeg；见[安装说明](sanbao-audio-gen/README.md)和[配置说明](sanbao-audio-gen/references/configuration.md) |
| 图片质感处理 | Python 3.10+、Pillow、NumPy；使用技能自带的 `requirements.txt` |
| 海报排版 | Node.js 18+，本机 Chrome、Edge 或兼容 Chromium；见[准备与安装](sanbao-poster-gen/README.md) |
| 音乐下载 | Python 3.11+、musicdl；账号、可选 Cookie 和 FFmpeg 按任务需要配置，见[技能说明](sanbao-music-download/SKILL.md) |
| 本地曲库 | Python 3.11+，已有音频文件及有效曲库索引；在 [config.json](sanbao-music-lib/config.json)、外部 `SANBAO_MUSIC_CONFIG` 或 `--root` 中提供实际曲库路径 |
| PDF 转图片 | Python、pypdf、Pillow，以及 Poppler 的 `pdfinfo` 和 `pdftoppm` |
| 水印 | Python、PyMuPDF；图片需 Pillow，HTML 还需 BeautifulSoup4、Playwright 和本机浏览器 |
| 成套图文 | 根据输出格式和生成服务准备环境，见[内容创作](sanbao-content-gen/SKILL.md) |
| 微信资料采集 | Node.js、微信操作能力；默认工作簿导出需 Python 和 openpyxl，见[资料采集](sanbao-xuexi-ziliao-baozang/SKILL.md) |

图片、视频和语音生成使用各技能配置的服务接口，需要自行准备相应账号和权限，可能产生服务费用。仓库不提供密钥，也不包含本地曲库音频或用户资料。

## 通用性与本地配置

- 技能按需独立安装，不要求使用某个智能体，也不将个人路径、账号、偏好或历史任务作为分发默认。
- 运行时依赖按功能准备；模型接口和专用应用规则属于功能适配，不代表任意服务都可直接互换。
- `agents/openai.yaml` 是可选的宿主界面元数据，不是执行技能的前提。
- 私有配置和缓存留在用户目录或通过环境变量指定；示例中的路径和输入应替换为本次真实材料。

## 仓库维护

- 每个技能独立维护，修改前先阅读对应的 `SKILL.md` 和相关资源。
- 本地凭据、虚拟环境、缓存及 `reports/` 由 Git 忽略；评估报告不随仓库上传。
- 部分技能基于上游工具或资源构建，来源与许可说明保留在对应技能及资源文件中。
