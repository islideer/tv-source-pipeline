# tv-source-pipeline

自建双格式点播源订阅管线：上游吃 hafrey1/LunaTV-config 的 jin18 精简禁成人档，
每天由 GitHub Actions 实测搜索（`ac=videolist&wd=庆余年`，要求 code=1、列表非空、
带 vod_play_url），只保留健康源，输出两种订阅格式：

| 文件 | 用途 | 内容 |
| --- | --- | --- |
| `libretv.json` | LibreTV 订阅（LibreTV-SourceList 格式） | 全部健康源 |
| `ouonnki.json` | OuonnkiTV / tututv 订阅（数组格式） | 响应最快 15 个 |
| `report.json` | 每源测活明细 | 延迟 / 命中数 / 失败原因 |

## 订阅地址

```
LibreTV:  https://raw.githubusercontent.com/chengzizai99-prog/tv-source-pipeline/main/libretv.json
Ouonnki:  https://raw.githubusercontent.com/chengzizai99-prog/tv-source-pipeline/main/ouonnki.json
```

LibreTV 建议写进 Vercel 环境变量 `DEFAULT_SUBSCRIPTIONS=["<LibreTV 地址>"]`；
OuonnkiTV 在设置 → 视频源管理 → 订阅里粘贴地址。健康源少于 8 个时脚本拒绝覆盖旧产物。

## 出处

思路借鉴 smallmain/moontv-aggr-config（MIT，聚合+测活）、
Yesbaiwan/OuonnkiTV-Source（Ouonnki 输出格式）、
erxuw196/libretv-sources（LibreTV 格式与搜索实测标准）；
源池来自 hafrey1/LunaTV-config。第三方采集站接口的清晰度/广告/合规归源站，
站点请加密码、勿公开传播。
