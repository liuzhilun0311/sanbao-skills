# 运行配置

界面确认后，在会话临时目录创建 `run.json`：

```json
{
  "module": "模块页面实际名称",
  "outputRoot": "/path/to/output",
  "limit": null,
  "entries": [
    {
      "path": ["模块页面实际名称", "子模块", "学科", "年级册别"],
      "navigation": ["模块页面实际名称", "页面原始子模块", "页面原始入口"],
      "listUrl": "https://站点/app/index.php?i=1&c=entry&do=search&m=fy_lessonv2&cat_id=页面值&pid=页面值"
    },
    {
      "path": ["模块页面实际名称", "子模块", "学科", "年级册别"],
      "navigation": ["模块页面实际名称", "页面原始子模块", "页面原始分组", "页面原始入口"],
      "lessons": [
        { "url": "https://站点/app/index.php?i=1&c=entry&do=lesson&m=fy_lessonv2&id=页面值", "name": "页面入口名称" }
      ]
    }
  ]
}
```

- `module` 必须与当前小程序一级模块名称一致。
- `outputRoot` 未指定时使用当前工作区绝对路径。
- `limit` 为 `null` 或省略时全量；正整数表示本次最多处理的唯一资料页数量。
- `entries` 只写当前界面已经暴露并确认属于采集范围的入口。
- `path` 首段必须等于 `module`，后续段是归一化本地目录。
- `navigation` 保留页面原始名称，用于追溯，不增加 Excel 字段。
- `listUrl` 必须来自页面实际入口，不枚举相邻编号，不带个人 `uid`。
- 每个入口在 `listUrl` 与 `lessons` 中二选一。图形分组页直接公开课件地址时使用 `lessons`，其中的 URL 同样必须来自当前页面，不枚举或猜测 ID。

