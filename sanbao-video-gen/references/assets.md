# Seedance 素材管理

依据 [官网素材管理](https://docs.heihuzi.ai/cn/api-reference/videos/seedance/assets)，
2026-11-27 打开核对。所有操作使用 Seedance 分组 Key，以 Bearer 鉴权；
本技能不实现另一种火山签名方式。

统一命令：

```text
node <script> asset <Action> --body-file <UTF8.json> --dry-run
```

dry-run 校验本机 JSON，不联网；正式执行移除 `--dry-run`。
请求均为 `POST /?Action=<Action>&Version=2024-01-01`。
读取 `Result`，即便 HTTP 200 也检查 `ResponseMetadata.Error`。
素材管理本身不收费，但引用素材生成视频会收费。

## 操作与字段

| Action | 请求正文 |
| --- | --- |
| CreateAssetGroup | 可选 Name、GroupType=AIGC、Description |
| GetAssetGroup | Id |
| ListAssetGroups | 可选 Filter.Name、MaxResults、NextToken |
| UpdateAssetGroup | Id，及要改的 Name / Description |
| DeleteAssetGroup | Id |
| CreateAsset | GroupId、URL、AssetType=Image，可选 Name |
| GetAsset | Id |
| ListAssets | 可选 Filter.GroupIds、Filter.Statuses、MaxResults、NextToken |
| UpdateAsset | Id、Name |
| DeleteAsset | Id |

名称最多 64 字，说明最多 300 字；ProjectName 只可省略或填 default。
只允许表中字段和对应类型，拒绝未知字段。MaxResults 使用正整数。
素材组 ID 为 group-…，素材 ID 为 asset-…。
列表按 NextToken 分页，下一页保持上一页筛选条件；不会自动遍历或删除全部数据。

创建组的 JSON：

```json
{"Name":"虚拟角色","GroupType":"AIGC","Description":"短片中重复使用的角色"}
```

将返回的 `Id` 记为组 ID，创建素材：

```json
{"GroupId":"group-实际ID","URL":"https://example.com/character.png","AssetType":"Image","Name":"角色正面"}
```

该接口仅接收公网 HTTP/HTTPS 图片链接，不支持本机路径或 Base64。
本技能不代找图床或自动上传。素材 ID 只能访问自己的账号数据。

## 状态和复用

用 `GetAsset` 查询：

```json
{"Id":"asset-实际ID"}
```

`Status=Active` 才可使用；Failed 表示审核失败，其他状态稍后再查。
把已审核素材传给视频请求：

```text
node <script> create --model seedance-2.0-mini --prompt "图片1的虚拟角色在花园中行走" --reference asset://asset-ID --no-generate-audio --dry-run
```

素材 ID 仅用于参考图，不能用作首帧或尾帧。视频正式提交前会再查一次审核状态。
素材临时 URL 会过期，不当作长期地址；只记录 ID 和必要的本机业务信息。

## 幂等、限流与删除

账号大约每 20 秒可创建一个素材，超频返回 429 和 `Retry-After`。
脚本不自动重发 POST；根据服务提示等待后再处理同一次操作。
`CreateAsset` 支持 `--idempotency-key <稳定键>`，长度 1–128 个可打印 ASCII 字符。
网络中断后的同次重试复用原键，不换键重新创建；其他动作不接受此参数。
创建素材组没有这里的幂等支持，结果不明时先查询或列表核对。

最多 10 个素材组。被未完成视频引用的素材不能删除，返回 ResourceInUse；
不用删除素材来尝试停止视频。修改、删除仅在用户要求时执行。

## 有效期与审核

- 用过的素材自最后一次用于生成视频起保留 7 天。
- 没用过的素材创建后保留 24 小时。
- 素材组自最后一次添加素材起计时 24 小时；还有素材时不会删除，清空且已到期才删除。

到期后无法恢复，需要保留原图再创建。服务未开放真人身份认证；
直接含真人人脸的图片或视频可能被拒绝，不承诺通过审核，也不绕过服务限制。
