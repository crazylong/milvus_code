# 九种落地模式对照表（匿名化）

> 来源：公开分享资料（数据截至 2024–2025），非本系列实测。全部使用行业代称，不出现公司名；以下「本系列证据」列指向本系列自造实验的可复算输出。

| # | 模式 | 行业代称 | 关键做法与参数（公开资料整理） | 本系列对应证据 |
| --- | --- | --- | --- | --- |
| 1 | 关键词/模糊 → 稀疏 + BM25 | 某汽车资讯平台、某视频剪辑工具 | `FunctionType.BM25` 生成稀疏向量、`SPARSE_INVERTED_INDEX` + `BM25`；`TEXT_MATCH` 精确过滤 + BM25 排序，禁用停用词 | `evidence/06/report.json`、`evidence/22/report.json#pattern_a` |
| 2 | 按数据量分层索引与成本控制 | 某汽车资讯平台、某自动驾驶数据平台 | 千万级 `IVF_FLAT`（`nprobe` 取 `nlist` 5%–10%）、50 万–500 万 `HNSW`、小体量 `FLAT`；百亿级叠加 `Mmap`/`DiskANN` | `evidence/05/results.json` |
| 3 | 权限过滤 filtered search | 某企业知识平台 | 权限编译为 `document_id in [...]` / `tenant == ...`，在 ANN 前置过滤，业务层二次精筛；权限列表缓存 | `evidence/22/report.json#pattern_b`、`evidence/21/rbac.json` |
| 4 | 聚合去重与分面 | 某在线教育题库、某兴趣内容社区 | `group_by_field` 按文档/题目去重；`SearchAggregation` 做分面统计 | `evidence/15/report.json`、`evidence/22/report.json#pattern_c` |
| 5 | 混合检索 + 精排 | 某在线教育题库、某汽车资讯平台 | 稠密 + `BM25Function` 稀疏双路召回，`RRFRanker` / `WeightedRanker` 融合；Top50 再走 Cross-Encoder 精排 | `evidence/06/report.json`、`evidence/19/metrics-compare.csv` |
| 6 | 多模态 + 标量过滤 | 某舆情监控平台 | 图文/视频统一 embedding，内积度量，叠加时间范围、区域与事件标签标量过滤 | `evidence/18/report.json` |
| 7 | 高并发量化与低延迟 | 某医疗问答平台 | 量化索引压缩 + 私有网络链路与合规隔离；以延迟 P50/P99 与召回率联合调参 | `evidence/05/results.json`（索引延迟基线），量化专项未实测 |
| 8 | CDC 实时写入 | 某汽车资讯平台 | `Flink CDC` 捕获业务库变更 → `Kafka` → 向量化 → 秒级写入，替代 T+1 全量 | `evidence/08/report.json`（写入可见性与 Flush 边界） |
| 9 | 统一底座与原子切换 | 某出行换乘平台、某兴趣内容社区 | 每日全量重建新 Collection 后用 Alias 原子切换；`HNSW(M=16, efConstruction=100)` 与同资源定量压测 | `evidence/13/report.json`（Flexible Schema 演进）、`evidence/20/report.json`（版本升级核对） |
