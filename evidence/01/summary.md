# 01 篇证据摘要：H1 版本对照与 01–29 全系列证据索引

## H1 版本对照（同一脚本 experiments/01_hello_milvus.py，pymilvus 3.0.5 / Python 3.13.18）

| 项目 | v3.0.4（probe-v304） | v3.0.7（主实例 demo_blog） |
| --- | --- | --- |
| server_version | `3.0.4` | `3.0.7` |
| databases | `['default']` | `['default', 'demo_blog']` |
| basic_crud | `ok`（100 行，top3 distance 1.0 / 0.796564 / 0.795927） | `ok`（同 top3） |
| TEXT 字段 | `code=1100`（需 StorageV3） | `code=1100`（需 StorageV3） |

- 基本 CRUD 与检索结果一致：`True`
- TEXT 报错原文一致：`True`

## 已归档逐篇证据（01–29）

| 篇号 | 主题 | 证据 | 状态 |
| --- | --- | --- | --- |
| 01 | 新特性全景与 H1 版本对照 | `evidence/01/report.json` | done |
| 02 | 环境与连接排障 | `evidence/02/report.json` | done |
| 03 | 最小闭环 | `evidence/03/report.json` | done |
| 04 | 字段类型与动态 Schema | `evidence/04/report.json` | done |
| 05 | 索引选型 benchmark | `evidence/05/results.json` | done |
| 06 | 过滤与混合检索 | `evidence/06/report.json` | done |
| 07 | 架构全景与组件标识 | `evidence/07/report.json` | done |
| 08 | 写入链路与一致性 | `evidence/08/report.json` | done |
| 09 | 参数调优与配置覆盖 | `evidence/09/report.json` | done |
| 10 | 删除、Compaction 与 Time Travel | `evidence/10/report.json` | done |
| 11 | External Collection | `evidence/11/report.json` | done |
| 12 | Storage V3 与 Snapshot | `evidence/12/report.json` | done |
| 13 | Flexible Schema | `evidence/13/report.json` | done |
| 14 | TEXT 与 LOB | `evidence/14/report.json` | done |
| 15 | ORDER BY 与聚合分面 | `evidence/15/report.json` | done |
| 16 | 检索增强 | `evidence/16/report.json` | done |
| 17 | GraphRAG 双写 | `evidence/17/report.json` | done |
| 18 | 多模态 RAG | `evidence/18/report.json` | done |
| 19 | RAGAS 四指标评估 | `evidence/19/report.json` | done |
| 20 | 2.6→3.0 升级演练 | `evidence/20/report.json` | done |
| 21 | 生产化清单 | `evidence/21/report.json` | done |
| 22 | 案例模式提炼与三项实测 | `evidence/22/report.json` | done |
| 23 | 全系列总表与哈希校验 | `evidence/23/verify.json` | ok |
| 24 | Milvus Lite 本地原型 | `evidence/24/report.json` | done |
| 25 | RESTful API | `evidence/25/report.json` | done |
| 26 | Embedding 选型 | `evidence/26/report.json` | done |
| 27 | 排查手册 | `evidence/27/report.json` | done |
| 28 | LangChain 集成 | `evidence/28/report.json` | done |
| 29 | 备份恢复与迁移 | `evidence/29/report.json` | done |

## S1 探针结论文档

- `evidence/s1-probes/backup-restore/backup-restore.md`
- `evidence/s1-probes/external-collection/external-collection.md`
- `evidence/s1-probes/features-advanced/features-advanced.md`
- `evidence/s1-probes/features/features.md`
- `evidence/s1-probes/neo4j/neo4j.md`
- `evidence/s1-probes/production/production-probe.md`
- `evidence/s1-probes/snapshot/snapshot.md`
- `evidence/s1-probes/storage-v3/storage-v3.md`
