---
name: sanbao-music-lib
description: 从本地背景配乐库和歌曲库按视频内容、歌名、场景或编号选曲，返回试听定位、匹配依据与真实音频路径，可复制到项目。用于本地音乐选材，不用于下载歌曲、生成音乐或测量节拍。
metadata:
  author: sanbao
  tags: [music, library, media]
---

# sanbao-music-lib(本地音乐库)

统一查询两个已有曲库，保留各自的分类、用途参考和编号：

| 库名 | 配置位置 | 选用方向 |
| --- | --- | --- |
| bgm | 由用户配置 | 旁白铺底、教学解说、宣传、叙事和氛围配乐 |
| music | 由用户配置 | 指定歌曲、熟悉旋律、DJ 版本、歌曲混剪与器乐版本 |

库位置由 [config.json](config.json) 的 libraries 配置，分发版本留空。首次使用由用户提供实际曲库目录；也可通过 `SANBAO_MUSIC_CONFIG` 指向技能目录外的私有配置，或使用 `--library <库名> --root "<实际曲库路径>"`。不预设盘符、曲目或其他用户的编号存在。默认查询两个库；明确要求配乐或歌曲时先用对应的 --library。需要比较两种方向时跨库查询，不把曲库分类当作具体音频的保证。

## 脚本入口

脚本路径相对本技能目录；从其他工作区调用时使用绝对路径，具体参数遵循下文流程。

| 脚本 | 用途 |
| --- | --- |
| `scripts/library.py` | 统一检索配乐库和歌曲库，定位编号并复制素材 |

## 查询与取用

将 <skill> 换成本 SKILL.md 所在目录的绝对路径。脚本需要 Python 3.11+，仅用标准库，输出 UTF-8 JSON。两个库共用同一份执行脚本。

| 命令 | 用途 |
| --- | --- |
| categories | 按库列出实际分类、数量与编号范围 |
| uses | 按库列出视频用途参考，不读取音频 |
| search | 搜索并返回带匹配依据的候选 |
| get | 按当前或旧编号定位曲目 |
| copy | 校验后复制完整音频，保留来源信息 |
| inventory | 汇总公开介绍覆盖情况，可另存素材清单 |

~~~powershell
python "<skill>/scripts/library.py" categories
python "<skill>/scripts/library.py" uses
python "<skill>/scripts/library.py" search --query "温暖" --limit 5
python "<skill>/scripts/library.py" --library bgm search --use promo --query "资料推广 温暖" --limit 5
python "<skill>/scripts/library.py" --library music search --query "悬溺" --limit 5
python "<skill>/scripts/library.py" get bgm:E001 music:P0001
python "<skill>/scripts/library.py" copy bgm:E001 music:P0001 --dest "./project/assets/music"
~~~

--library all（默认）、bgm、music 以及 --root 都放在子命令之前。--root 只接受已明确选择的一个库，例如 --library bgm --root "绝对路径"。只选择一个库时不要求另一个库可用；跨库查询中任一索引无效会报告错误，不静默丢掉该库。

优先读取各库的 music_index.json，缺失时才读取该库 index.html 中内嵌的 TRACKS JSON。索引存在但无效时直接报告错误。支持 MP3、OGG，试听入口是各库 index.html 的曲目锚点；不把完整曲库复制到技能目录。

## 按内容匹配

- 先读已有视频简介、文案或分镜，提取题材、基调、旁白密度、节奏需求与覆盖时长。复用已知要求，不重新发起视频需求访谈。
- 将需求提炼为少量关键词，用 --use 辅助查找。分类和用途均按库解释：bgm 的用途更细，music 使用歌曲库自己的分类与用途映射，见 [video_uses.json](references/video_uses.json)。精确分类过滤优先明确 --library；--category 才限制分类，--use 不限制分类。
- 背景配乐优先依据单曲公开介绍；歌曲库中的说明可能只是分类参考。检查 sourceDescription、descriptionStatus、matchEvidence 和推荐依据，区分单曲信息与分类建议。keywordScore 仅是关键词相关度，不是试听质量或流行度；跨库排序也不能代替对实际版本的判断。
- 通常返回 3–5 个有区别的候选：库名、qualifiedId、曲名及可用译名、时长、匹配理由、真实音频路径和 previewUrl。用户已授权自行选曲时选定后继续，不额外要求候选审批。
- 旁白密集时先比较铺底配乐或器乐方向；歌曲、歌词或熟悉旋律是表达重点时比较 music。不能因分类为器乐、原歌单标了“纯”，就保证实际版本无人声或不会遮挡旁白。
- 不拆解音乐，不声称测得 BPM、节拍点、起伏时间、无人声或无缝循环。时长过滤只在用户有覆盖要求时使用 --min-duration / --max-duration。
- 无匹配时调整关键词或放宽分类；指定歌名先核对名称、文件和版本，不把翻唱、DJ、人声版当作原唱或纯音乐版。没有演唱者信息时不猜测，也不下载替代曲目或虚构文件。

## 编号与素材交付

结果始终保留库名与编号，例如 bgm:E001、music:P0001。旧 M 编号和歌曲库旧四位编号仍可查询。未加库名前缀的编号只在当前选择的库中唯一时接受；有歧义会列出完整编号，不能猜库。同一曲目通过多个别名重复指定时只返回一次。

将真实 path 交给视频项目的音频阶段，或用 copy 复制到任务目录。复制文件名带库名和当前 ID，避免两个库的编号或文件名相撞；同路径已有相同内容时复用，内容不同则报错。复制前检查全部选中项，复制后核对 SHA256，禁止写入任何配置曲库或本次 --root 源目录。不得修改原音乐、写入视频工具源码目录或把完整媒体搬进技能。

需要保存公开信息清单时使用 inventory --dest "项目内清单.json"；清单也必须位于曲库之外。该命令只整理已有索引，不抓取资料或分析音频。
