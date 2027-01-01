# 输出结构

采集器在临时工作目录生成 `records.json`：

```json
{
  "module": "模块页面实际名称",
  "rows": [
    {
      "path": ["模块", "一级目录", "二级目录", "三级目录"],
      "name": "资料完整标题",
      "source": "不含个人 uid 的标准资料页",
      "pan": "https://pan.baidu.com/s/share-id?pwd=abcd",
      "imageDir": "/path/to/output/模块/.../展示图/资料名称",
      "images": [
        {"type": "封面", "source": "https://图片地址", "localPath": "/path/to/output/.../封面.png"}
      ],
      "navigation": ["模块", "页面原始子模块", "页面原始入口"]
    }
  ],
  "coverage": [
    {"path": ["模块", "一级目录"], "state": "已完成，共10个资料页、10条网盘链接、30张图片"}
  ],
  "failures": []
}
```

同页多个网盘链接分别生成行，图片数组可以重复引用同一资料的本地展示图目录。去重键为 `path + source + pan`。

`checkpoint.json` 保存 `entries`、`lessons`、`results`、`downloadedImages`、`coverage` 和 `failures`。恢复时不重复请求已经完成且文件仍存在的项目。

