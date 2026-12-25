# 22 篇证据摘要：三项关键案例模式实测

- 来源标注：来源：公开分享资料（数据截至 2024–2025），非本系列实测；实验数据全自造。
- 实例：`probe-cfg`（v3.0.7 + Storage V3，端口 29530），集合 `demo_22_patterns`，12 行自造数据，3 个租户、5 个文档。
- 模式 A（精确关键词 + BM25）：`TEXT_MATCH(title, "BM25")` 命中 `[0, 3, 7]`；BM25 Top5 `[0, 3, 7]`；两者叠加 `[0, 3, 7]`。
- 模式 B（权限过滤前置）：未过滤 Top5 租户 `['t_alpha', 't_gamma', 't_gamma', 't_beta', 't_alpha']`；`tenant == "t_alpha"` 后 `[(1, 't_alpha'), (9, 't_alpha'), (0, 't_alpha'), (2, 't_alpha')]`；全部授权 `True`；复合表达式全部授权 `True`。
- 模式 C（聚合去重）：`group_by_field="doc"` 得到 `5` 组 `['d2', 'd4', 'd5', 'd3', 'd1']`（去重后 5 个 doc）；`SearchAggregation` 租户分面 `["AggregationBucket(key=[{'field_name': 'tenant', 'field_id': 103, 'value': 't_alpha'}], count=1, metrics={'cnt': 1}, hits=0, sub_groups=0)", "AggregationBucket(key=[{'field_name': 'tenant', 'field_id': 103, 'value': 't_gamma'}], count=1, metrics={'cnt': 1}, hits=0, sub_groups=0)", "AggregationBucket(key=[{'field_name': 'tenant', 'field_id': 103, 'value': 't_beta'}], count=1, metrics={'cnt': 1}, hits=0, sub_groups=0)"]`。

## 复算命令

```bash
bash scripts/probe_instance.sh up cfg v3.0.7   # user.yaml: common.storage.useLoonFFI: true, chmod 644
/opt/envs/milvus/bin/python experiments/22_case_patterns.py
```
