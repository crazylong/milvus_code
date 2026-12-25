# T1.7 GraphRAG 前置探针（db-neo4j）

- 日期：2026-12-23；主机：`aliyun`；容器：`db-neo4j`（`neo4j:5.26-community`）
- 代码：`scripts/probes/neo4j_probe.py`；原始输出：`run.json`；驱动：`neo4j==5.28.1`（`/opt/envs/milvus-eval`，已登记 `requirements-eval.txt`）
- 凭据：从 `/opt/db/.env` 读取 `NEO4J_USER` / `NEO4J_PASSWORD`，仅注入环境变量，不落盘、不回显

## 结论：supported

- 内核版本：`5.26.32`；Bolt 连接 `bolt://127.0.0.1:7687` 成功。
- 隔离策略：仅使用独立 label `DemoBlogProbe` + `probe_tag=milvus-blog-s1-20261223`，不修改既有 5 个 label（`Ingredient`、`Nutrient`、`Population`、`Symptom`、`Taboo`）。
- 写读：创建 2 个节点 → 按 `probe_tag` 回读得 `[{"name":"milvus-s1-probe","weight":7},{"name":"graphrag-probe","weight":11}]`；聚合 `count=2, sum_weight=18`。
- 清理：`DETACH DELETE` 仅删除本 tag 节点，清理后 `probe_nodes_after_cleanup=0`；既有标签不变，总节点数 `1458 → 1458`。

## 对 17 篇的约束

- 17 篇 GraphRAG 实验直接复用 `db-neo4j`，但必须使用独立 label（建议 `BlogDemo*` 前缀）或独立 database，并在文末清理；禁止改动既有 1458 个节点与 5 个 label。
- Python 侧使用 `/opt/envs/milvus-eval` 的 `neo4j==5.28.1`。
