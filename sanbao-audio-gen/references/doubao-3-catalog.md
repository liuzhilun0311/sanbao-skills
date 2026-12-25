# 豆包 3.0 音色与声音控制目录

核对日期：2026-11-26。由官方文档生成，本地离线可查。

- 音色来源：https://docs.volcengine.com/docs/doubao-voice/voice-list-3-0-1
- 标签来源：https://docs.volcengine.com/docs/doubao-voice/audio-emotion-tag-inline-best-practices

## 使用区别

音色决定基础声音身份；情绪、说话方式、节奏、音高和音量是控制标签，作用于后面的文字。独立人声在指定位置插入真实笑声、叹气等声音，不应再添加重复拟声词。标签用官方英文方括号格式，中文名仅用于选择。

54 个控制标签 + 28 个独立人声标签适用于官方单向流式文本模式，不是双向 WebSocket 或 SSML 模式的通用清单。试听命令自动处理标签并开启 Markdown 过滤，元数据分别保存干净文案和实际请求文本。

数值 `--speed` 控制 0.5–2.0 倍速；节奏标签表达表演方式，不承诺精确时长。同一组合不要叠加相反的标签；微调可用自然语言 `--instructions`。实际效果随音色和文本而变，目录不代表账号对所有音色都已获授权。

## 全部音色

按官方 voice ID 去重，共 68 个。选择时可使用中文名、英文名或完整 ID；名称重名时使用 ID。

| 音色 | 场景 | 语种 / 方言 | Voice ID |
|---|---|---|---|
| 团子 | 通用场景 | 中文 | `multi_female_tuanzi_v3_uranus_bigtts` |
| 小天 | 通用场景 | 中文 | `multi_male_taocheng_v3_uranus_bigtts` |
| 云舟 | 通用场景 | 中文 | `multi_male_m191_v3_uranus_bigtts` |
| 知性女声 | 通用场景 | 中文 | `multi_female_zhixingnv_v3_uranus_bigtts` |
| 心灵鸡汤 | 通用场景 | 中文 | `multi_female_xinlingjitang_v3_uranus_bigtts` |
| Jamie | 通用场景、教学场景 | 英语（美式口音） | `multi_male_jamie_v3_uranus_bigtts` |
| 温柔小雅 | 通用场景 | 中文 | `multi_female_wenrouxiaoya_v3_uranus_bigtts` |
| 悠悠君子 | 通用场景 | 中文 | `multi_male_youyoujunzi_v3_uranus_bigtts` |
| 温柔淑女 | 通用场景 | 中文 | `multi_female_wenroushunv_v3_uranus_bigtts` |
| 阳光青年 | 通用场景 | 中文 | `multi_male_yangguangqingnian_v3_uranus_bigtts` |
| 暖阳女声 | 客服场景 | 中文 | `multi_female_kefunvsheng_v3_uranus_bigtts` |
| 活力小满 | 客服场景 | 中文 | `multi_female_huoliyingxiao_nv_v3_uranus_bigtts` |
| 外呼凌凌 | 客服场景 | 中文 | `multi_female_wenroucuishou_lingling_v3_uranus_bigtts` |
| 客服婉君 | 客服场景 | 中文 | `multi_female_jietingkefu_wanjun_v3_uranus_bigtts` |
| 营销小楠 | 客服场景 | 中文 | `multi_female_yingxiaokefu_xiaonan_v3_uranus_bigtts` |
| Sarah | 客服场景 | 英语（美式口音） | `multi_female_sarah_v3_uranus_bigtts` |
| Megan | 客服场景 | 英语（美式口音） | `multi_female_wenrouzhishijieshuonv_v3_uranus_bigtts` |
| Scarlet | 客服场景 | 英语（美式口音） | `multi_female_scarlet_p1_v3_uranus_bigtts` |
| Ivy | 客服场景 | 英语（美式口音） | `multi_female_lana_del_rey_parky_s_p1_v3_uranus_bigtts` |
| Jenny | 客服场景 | 英语（美式口音） | `multi_female_jenny_v3_uranus_bigtts` |
| Tina老师 | 教学场景 | 中文 | `multi_female_yingyujiaoxue_v3_uranus_bigtts` |
| Zendaya | 教学场景 | 英语（美式口音） | `multi_female_zendaya_p1_v3_uranus_bigtts` |
| Sunny | 教学场景 | 英语（美式口音） | `multi_female_myra_cmb_v3_uranus_bigtts` |
| Myra | 教学场景 | 英语（美式口音） | `multi_female_myra_v3_uranus_bigtts` |
| Michael_Kevin | 教学场景 | 英语（美式口音） | `multi_male_michael_kevin_v3_uranus_bigtts` |
| Hank | 教学场景 | 英语（美式口音） | `multi_male_michael_v3_uranus_bigtts` |
| Mel | 教学场景 | 英语（美式口音） | `multi_female_mel_v3_uranus_bigtts` |
| Kevin | 教学场景 | 英语（美式口音） | `multi_male_kevin_v3_uranus_bigtts` |
| Josiah | 教学场景 | 英语（美式口音） | `multi_male_josh_coery_v3_uranus_bigtts` |
| 儿童绘本 | 有声阅读 | 中文 | `multi_female_xiaoxue_v3_uranus_bigtts` |
| 悬疑解说 | 有声阅读 | 中文 | `multi_male_xuanyijieshuo_v3_uranus_bigtts` |
| 少儿故事 | 有声阅读 | 中文 | `multi_female_shaoergushi_v3_uranus_bigtts` |
| 深夜播客 | 有声阅读 | 中文 | `multi_male_shenyeboke_v3_uranus_bigtts` |
| 擎苍 | 有声阅读 | 中文 | `multi_male_qingcang_v3_uranus_bigtts` |
| Levi | 有声阅读 | 英语（美式口音） | `multi_male_m208_v3_uranus_bigtts` |
| Peter | 有声阅读 | 英语（美式口音） | `multi_male_audiobooknick_v3_uranus_bigtts` |
| Owen | 有声阅读 | 英语（美式口音） | `multi_male_mpho_v3_uranus_bigtts` |
| Tobias | 有声阅读 | 英语（英式口音） | `multi_male_benukaudiobook_v3_uranus_bigtts` |
| Marcus | 有声阅读 | 英语（美式口音） | `multi_male_marcus_v3_uranus_bigtts` |
| TVB女声 | 视频配音 | 中文 | `multi_female_tvbnv_v3_uranus_bigtts` |
| 译制片男 | 视频配音 | 中文 | `multi_male_yizhipiannan_v3_uranus_bigtts` |
| 俏皮女声 | 视频配音 | 中文 | `multi_female_qiaopinv_v3_uranus_bigtts` |
| 猴哥 | 视频配音 | 中文 | `multi_male_sunwukong_v3_uranus_bigtts` |
| 佩奇猪 | 视频配音 | 中文 | `multi_female_peiqi_v3_uranus_bigtts` |
| 儒雅逸辰 | 视频配音 | 中文 | `multi_male_ruyayichen_v3_uranus_bigtts` |
| 黑猫侦探社咪仔 | 视频配音 | 中文 | `multi_female_mizai_v3_uranus_bigtts` |
| 亮嗓萌仔 | 视频配音 | 中文 | `multi_male_liangsangmengzai_v3_uranus_bigtts` |
| 流畅女声 | 视频配音 | 中文 | `multi_female_liuchangnv_v3_uranus_bigtts` |
| 懒音绵宝 | 视频配音 | 中文 | `multi_male_lanyinmianbao_v3_uranus_bigtts` |
| Vivi | 陪聊 | 中文 | `multi_female_vv_xi_v3_uranus_bigtts` |
| 小何 | 陪聊 | 中文 | `multi_female_xiaohe_taiwan_v3_uranus_bigtts` |
| 安逸川妹 | 陪聊,趣味口音,四川口音、趣味口音 | 四川话 | `multi_female_sichuandialectfemalevoicedb_3_v3_uranus_bigtts` |
| Tim | 陪聊,外语音色,美式英语 | 英语（美式口音） | `multi_male_tim_v3_uranus_bigtts` |
| Stokie | 陪聊,外语音色,英式英语 | 英语（英式口音） | `multi_female_stokie_v3_uranus_bigtts` |
| Lisa | 陪聊,外语音色,美式英语 | 英语（美式口音） | `multi_female_lisa_v3_uranus_bigtts` |
| Grace | 陪聊,外语音色,美式英语 | 英语（美式口音） | `multi_female_lisaamused_v3_uranus_bigtts` |
| Dacey | 陪聊,外语音色,美式英语 | 英语（美式口音） | `multi_female_dacey_v3_uranus_bigtts` |
| Mpho | 陪聊 | 英语（美式口音） | `multi_male_emompho_v3_uranus_bigtts` |
| Naomi | 陪聊 | 英语（美式口音） | `multi_female_emosarah_v3_uranus_bigtts` |
| 长沙小湘 | 趣味口音 | 长沙话 | `multi_female_changshadialectfemalevoicedb_1_v3_uranus_bigtts` |
| 粤语小滨 | 趣味口音 | 粤语（香港口音） | `multi_male_cantonesemalevoicedb_3_v3_uranus_bigtts` |
| 豫州小妮 | 趣味口音 | 河南话 | `multi_female_henandialectfemalevoicedb_1_v3_uranus_bigtts` |
| 粤语小洁 | 趣味口音 | 粤语（香港口音） | `multi_female_cantonesefemalevoicedb_4_v3_uranus_bigtts` |
| Sharron | 趣味口音 | 英语（美式口音） | `multi_female_sharron_v3_uranus_bigtts` |
| Rory | 趣味口音 | 英语（美式口音） | `multi_male_motivational-coach_v3_uranus_bigtts` |
| Rachel | 趣味口音 | 英语（美式口音） | `multi_female_rachel_p1_v3_uranus_bigtts` |
| Chip | 趣味口音 | 英语（美式口音） | `multi_male_michael-mouse_v3_uranus_bigtts` |
| Joker | 趣味口音 | 英语（美式口音） | `multi_male_joker_v3_uranus_bigtts` |

## 情绪（28）

| 中文选择名 | 官方标签 |
|---|---|
| 开心 | `[happy]` |
| 兴奋 | `[excited]` |
| 无聊 | `[bored]` |
| 伤心 | `[sad]` |
| 难受 | `[distressed]` |
| 生气 | `[angry]` |
| 紧张 | `[nervous]` |
| 害怕 | `[fearful]` |
| 惊慌 | `[panicked]` |
| 惊讶 | `[surprised]` |
| 厌恶 | `[disgusted]` |
| 好奇 | `[curious]` |
| 疑惑 | `[puzzled]` |
| 自信 | `[confident]` |
| 严肃 | `[serious]` |
| 命令 | `[commanding]` |
| 恳求 | `[pleading]` |
| 安慰 | `[reassuring]` |
| 讽刺 | `[sarcastic]` |
| 失望 | `[disappointed]` |
| 绝望 | `[hopeless]` |
| 急切 | `[desperate]` |
| 懊恼 | `[frustrated]` |
| 担心 | `[worried]` |
| 尴尬 | `[embarrassed]` |
| 内疚 | `[guilty]` |
| 同情 | `[sympathetic]` |
| 冷淡 | `[indifferent]` |

## 说话方式与发声状态（14）

| 中文选择名 | 官方标签 |
|---|---|
| 笑着说 | `[laughing]` |
| 哭着说 | `[crying]` |
| 边想边说 | `[thoughtful]` |
| 匆忙地说 | `[hurried]` |
| 结巴 | `[stammering]` |
| 耳语 | `[whispering]` |
| 轻柔 | `[soft]` |
| 大喊 | `[shouting]` |
| 嘟囔 | `[muttering]` |
| 虚弱 | `[weak]` |
| 疲惫 | `[tired]` |
| 忍痛说 | `[in pain]` |
| 喘着说 | `[panting]` |
| 声音发抖 | `[trembling]` |

## 节奏（4）

| 中文选择名 | 官方标签 |
|---|---|
| 极慢 | `[very slow]` |
| 慢速 | `[slow]` |
| 快速 | `[fast]` |
| 极快 | `[very fast]` |

## 音高（4）

| 中文选择名 | 官方标签 |
|---|---|
| 极低音 | `[very low pitch]` |
| 低音 | `[low pitch]` |
| 高音 | `[high pitch]` |
| 极高音 | `[very high pitch]` |

## 音量（4）

| 中文选择名 | 官方标签 |
|---|---|
| 极小声 | `[very quiet]` |
| 小声 | `[quiet]` |
| 大声 | `[loud]` |
| 极大声 | `[very loud]` |

## 独立人声（副语言）（28）

| 中文选择名 | 官方标签 |
|---|---|
| 笑声 | `[laughs]` |
| 轻笑 | `[chuckles]` |
| 咯咯笑 | `[giggles]` |
| 呜咽 | `[whimpers]` |
| 哭声 | `[cries]` |
| 抽泣 | `[sobs]` |
| 放声哭 | `[wails]` |
| 尖叫 | `[screams]` |
| 嗤笑 | `[scoffs]` |
| 吸气 | `[inhales]` |
| 深吸气 | `[inhales deeply]` |
| 倒吸气 | `[gasps]` |
| 呼气 | `[exhales]` |
| 急呼气 | `[exhales sharply]` |
| 叹气 | `[sighs]` |
| 急喘 | `[pants]` |
| 喘鸣声 | `[wheezing]` |
| 清嗓子 | `[clears throat]` |
| 咳嗽声 | `[coughs]` |
| 哼声 | `[grunts]` |
| 痛哼 | `[groans]` |
| 吸鼻子 | `[sniffs]` |
| 喷嚏声 | `[sneezes]` |
| 咂嘴 | `[smacks lips]` |
| 弹舌 | `[clicks tongue]` |
| 打哈欠 | `[yawns]` |
| 狂笑 | `[laughing hysterically]` |
| 吞咽 | `[swallows]` |
