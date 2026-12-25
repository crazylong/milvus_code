# experiments/

每篇博客对应一个可复跑脚本。远程运行方式：通过 `scripts/sync.sh` 同步到 `/opt/code/milvus_code`，用 `/opt/envs/milvus/bin/python` 执行；输出写入 `evidence/NN/`，并生成 `SHA256SUMS`。

| Script | Article | Evidence | Instance |
| --- | --- | --- | --- |
| `01_hello_milvus.py` | 01（H1 版本对照） | `evidence/00-env/version-compare/` | `probe-v304` + main `v3.0.7` |
| `01_article_summary.py` | 01 全景与证据索引 | `evidence/01/` | 本地/远程均可，无需连接 Milvus |
| `02_env_connect.py` | 02 环境与连接排障 | `evidence/02/` | main `v3.0.7` + 只读 Docker 检查 |
| `03_minimal_crud.py` | 03 最小闭环 | `evidence/03/` | main `v3.0.7`, db `demo_blog` |
| `04_schema_types.py` | 04 字段类型与动态 Schema | `evidence/04/` | main `v3.0.7`, db `demo_blog` |
| `05_index_benchmark.py` | 05 索引选型 benchmark | `evidence/05/` | main `v3.0.7`, db `demo_blog` |
| `05_probe_flat_top10.py` | 05 Top10 距离分布补测（固定种子重放 10 万 FLAT） | `evidence/05/flat-top10-probe.json` | main `v3.0.7`, db `demo_blog` |
| `06_filter_hybrid.py` | 06 过滤与混合检索 | `evidence/06/` | main `v3.0.7`, db `demo_blog` |
| `06_probe_negatives.py` | 06 三条负例报错补测（多向量/BM25 analyzer/metric） | `evidence/06/negative-probes.json` | main `v3.0.7`, db `demo_blog` |
| `07_architecture.py` | 07 架构全景与组件标识 | `evidence/07/` | main `v3.0.7` 只读采集（进程/日志/metrics/端口） |
| `08_write_consistency.py` | 08 写入链路与一致性 | `evidence/08/` | main `v3.0.7`, db `demo_blog` |
| `09_config_tuning.py` | 09 参数调优与 user.yaml 覆盖 | `evidence/09/` | main 只读 + `probe-cfg`（`--mode main\|probe\|merge`） |
| `10_delete_compaction.py` | 10 删除、Compaction 与 Time Travel | `evidence/10/` | `probe-cfg`（默认配置，MinIO 对象清单） |
| `11_external_collection.py` | 11 External Collection | `evidence/11/` | `probe-storage` (Storage V3), bucket `demo-ext-parquet` |
| `12_storage_snapshot.py` | 12 Storage V3 与 Snapshot | `evidence/12/` | `probe-storage` (`--mode storage`) + `probe-snap` (`--mode snap`)，再 `--mode merge` |
| `13_flexible_schema.py` | 13 Flexible Schema | `evidence/13/` | main `v3.0.7`, db `demo_blog` |
| `14_text_lob.py` | 14 TEXT 与 LOB | `evidence/14/` | `probe-storage` (Storage V3) |
| `15_order_by_aggregation.py` | 15 ORDER BY 与聚合分面 | `evidence/15/` | main `v3.0.7`, db `demo_blog` |
| `15_probe_desc_upper.py` | 15 大写 `"DESC"` 识别补测 | `evidence/15/desc-upper-probe.json` | main `v3.0.7`, db `demo_blog` |
| `16_retrieval_enhancements.py` | 16 四项检索增强 | `evidence/16/` | main `v3.0.7`, db `demo_blog` |
| `17_graphrag.py` | 17 GraphRAG 双写 | `evidence/17/` | main `v3.0.7` + `db-neo4j`（`/opt/envs/milvus-eval`） |
| `18_multimodal_rag.py` | 18 多模态三场景 | `evidence/18/` | main `v3.0.7` + DashScope `qwen3-vl-embedding` |
| `19_ragas_eval.py` | 19 RAGAS 四指标评估 | `evidence/19/` | main `v3.0.7` + DashScope judge（`milvus-eval`） |
| `20_upgrade_drill.py` | 20 2.6→3.0.7 升级演练 | `evidence/20/` | `probe-upgrade26`（`--stage before\|after`，再 `--merge`） |
| `21_production_checklist.py` | 21 生产化清单 | `evidence/21/` | `probe-rbac`（`--stage rbac\|quota`，再 `--merge`；口令仅环境变量注入） |
| `22_case_patterns.py` | 22 案例模式三项实测 | `evidence/22/` | `probe-cfg`（Storage V3） |
| `23_summary_table.py` | 23 全系列总表与哈希校验 | `evidence/23/` | 纯标准库，本地/远程均可，无需连接 Milvus |
| `24_milvus_lite.py` | 24 Milvus Lite 本地原型与迁移 Standalone | `evidence/24/` | `/opt/envs/milvus-lite`（文件模式）+ main `v3.0.7` 对照 |
| `25_restful_api.py` | 25 RESTful API 全流程与错误示例 | `evidence/25/` | main `v3.0.7`（19530 REST + 9091 指标，仅 `demo_25_rest`） |
| `26_embedding_selection.py` | 26 三种 Embedding 选型实测 | `evidence/26/` | `--stage embed`（`milvus-embed`）+ `--stage search`（`milvus`）+ main |
| `27_troubleshooting.py` | 27 四类症状最小复现 | `evidence/27/` | main `v3.0.7`（仅 `demo_27_*`） |
| `28_langchain_integration.py` | 28 LangChain 集成实测 | `evidence/28/` | main `v3.0.7` + `milvus-eval`（langchain-milvus 0.4.0） |
| `29_backup_migration.py` | 29 milvus-backup 0.6.0 备份恢复 | `evidence/29/` | `probe-backup29` 临时实例 + `milvus-backup 0.6.0` |

公共件在 `app/`（`config.py`、`client.py`、`data.py`、`evidence.py`）。脚本会自行清理 `demo_*` 集合；涉及临时实例的脚本需先用 `scripts/probe_instance.sh up TAG`（TAG 为实例标签）启动，结束后用 `CONFIRM_CLEAN=1 bash scripts/probe_instance.sh clean TAG` 清理。

高风险探针脚本另见 `scripts/probes/`，结论文档归档于 `evidence/s1-probes/`。
