# 08 写入可见性与四种 consistency_level 对比

单元格格式：`query 行数 / search 命中数`（filter 精确匹配当前批次 tag，limit=10）。

| 阶段 | stats.row_count | Strong | Bounded | Session | Eventually |
| --- | ---: | ---:  | ---:  | ---:  | ---: |
| A 写入后未 flush | 0 | 200 / 10 | 200 / 10 | 200 / 10 | 200 / 10 |
| A flush 后 | 200 | 200 / 10 | 200 / 10 | 200 / 10 | 200 / 10 |
| B 写入后未 flush | 200 | 200 / 10 | 200 / 10 | 200 / 10 | 200 / 10 |
| B flush 后 | 400 | 200 / 10 | 200 / 10 | 200 / 10 | 200 / 10 |

实测结论见 `report.json` 的 `observations` 字段。
