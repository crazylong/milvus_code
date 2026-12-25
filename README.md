# Milvus 工程实践·演示代码

专栏地址：https://blog.csdn.net/u012470019/category_13232934.html
源码地址：https://github.com/crazylong/milvus_code

配合 CSDN 专栏「Milvus 工程实践」的可复现演示仓库：每篇文章对应 `experiments/NN_*.py` 与 `evidence/NN/`，
所有数字、耗时、召回率与日志片段都可以从 `evidence/` 复算。仓库不是产品，只用于教学演示。

## 运行环境

- 远程服务器：`ssh aliyun`，代码目录 `/opt/code/milvus_code`（本地通过 `scripts/sync.sh` 同步）
- Milvus 服务端：`milvusdb/milvus:v3.0.7`（standalone，19530 / 9091）
- Python：`3.13.18`，基础环境 `/opt/envs/milvus`，已装 `pymilvus==3.0.5`
- 其他环境：`/opt/envs/milvus-embed`、`/opt/envs/milvus-eval`、`/opt/envs/milvus-lite`（按需）
- 隔离探针实例：`/opt/tmp/milvus-probe/storage/` 等（按 tag 区分，`scripts/probe_instance.sh`），不触碰主实例 `/opt/db`

## 快速开始

```bash
cp .env.sample .env            # 填 MILVUS_URI / MILVUS_DB / DASHSCOPE_API_KEY（.env 不入库）
pip install -r requirements.txt
/opt/envs/milvus/bin/python scripts/smoke_connect.py
/opt/envs/milvus/bin/python experiments/01_hello_milvus.py
/opt/envs/milvus/bin/python experiments/01_article_summary.py
/opt/envs/milvus/bin/python experiments/02_env_connect.py
/opt/envs/milvus/bin/python experiments/03_minimal_crud.py
/opt/envs/milvus/bin/python experiments/04_schema_types.py
/opt/envs/milvus/bin/python experiments/05_index_benchmark.py
/opt/envs/milvus/bin/python experiments/06_filter_hybrid.py
/opt/envs/milvus/bin/python experiments/07_architecture.py
/opt/envs/milvus/bin/python experiments/08_write_consistency.py
/opt/envs/milvus/bin/python experiments/13_flexible_schema.py
/opt/envs/milvus/bin/python experiments/15_order_by_aggregation.py
/opt/envs/milvus/bin/python experiments/16_retrieval_enhancements.py
# 17 篇需 /opt/envs/milvus-eval（含 neo4j 驱动）：
/opt/envs/milvus-eval/bin/python experiments/17_graphrag.py
/opt/envs/milvus/bin/python experiments/18_multimodal_rag.py
/opt/envs/milvus-eval/bin/python experiments/19_ragas_eval.py
# 09 / 10 篇需先启动隔离临时实例：bash scripts/probe_instance.sh up cfg
/opt/envs/milvus/bin/python experiments/09_config_tuning.py --mode main
/opt/envs/milvus/bin/python experiments/09_config_tuning.py --mode probe --stage before
/opt/envs/milvus/bin/python experiments/09_config_tuning.py --mode probe --stage after
/opt/envs/milvus/bin/python experiments/09_config_tuning.py --mode merge
/opt/envs/milvus/bin/python experiments/10_delete_compaction.py
# 结束后：CONFIRM_CLEAN=1 bash scripts/probe_instance.sh clean cfg
# 11 / 12 / 14 篇需先启动隔离临时实例：bash scripts/probe_instance.sh up storage
/opt/envs/milvus/bin/python experiments/11_external_collection.py
/opt/envs/milvus/bin/python experiments/14_text_lob.py
/opt/envs/milvus/bin/python experiments/12_storage_snapshot.py --mode storage
# 快照段另起 probe-snap：CONFIRM_CLEAN=1 bash scripts/probe_instance.sh clean storage
# && bash scripts/probe_instance.sh up snap
PROBE_MINIO_CONTAINER=probe-snap-minio /opt/envs/milvus/bin/python experiments/12_storage_snapshot.py --mode snap
/opt/envs/milvus/bin/python experiments/12_storage_snapshot.py --mode merge
# 20 篇：2.6 → 3.0.7 升级演练（probe-upgrade26，同卷换镜像）
bash scripts/probe_instance.sh up upgrade26 v2.6.17
/opt/envs/milvus/bin/python experiments/20_upgrade_drill.py --stage before
bash scripts/probe_instance.sh down upgrade26
bash scripts/probe_instance.sh up upgrade26 v3.0.7
/opt/envs/milvus/bin/python experiments/20_upgrade_drill.py --stage after
/opt/envs/milvus/bin/python experiments/20_upgrade_drill.py --merge
CONFIRM_CLEAN=1 bash scripts/probe_instance.sh clean upgrade26
# 21 篇：生产化清单（probe-rbac，user.yaml 须 chmod 644 且口令仅经环境变量注入）
bash scripts/probe_instance.sh up rbac v3.0.7
MILVUS_PROBE_ROOT_PW=... MILVUS_PROBE_WRITER_PW=... /opt/envs/milvus/bin/python experiments/21_production_checklist.py --stage rbac
# 追加 quotaAndLimits.forceDenyAllDDL: true 并 docker restart probe-rbac-standalone
MILVUS_PROBE_ROOT_PW=... /opt/envs/milvus/bin/python experiments/21_production_checklist.py --stage quota
MILVUS_PROBE_ROOT_PW=... /opt/envs/milvus/bin/python experiments/21_production_checklist.py --merge
CONFIRM_CLEAN=1 bash scripts/probe_instance.sh clean rbac
# 22 篇：案例模式三项实测（probe-cfg，user.yaml 开启 Storage V3）
bash scripts/probe_instance.sh up cfg v3.0.7
/opt/envs/milvus/bin/python experiments/22_case_patterns.py
CONFIRM_CLEAN=1 bash scripts/probe_instance.sh clean cfg
# 23 篇：全系列可复算总表与哈希校验（纯标准库，本地/远程均可）
python3 experiments/23_summary_table.py
# 24 篇：Milvus Lite 本地原型与切主实例对照（使用独立环境 milvus-lite）
/opt/envs/milvus-lite/bin/python experiments/24_milvus_lite.py
# 25 篇：RESTful API 全流程（主实例 19530、管理端点 9091）
/opt/envs/milvus/bin/python experiments/25_restful_api.py
# 26 篇：Embedding 选型（milvus-embed 编码 + milvus 环境入库检索，两步）
HF_ENDPOINT=https://hf-mirror.com /opt/envs/milvus-embed/bin/python experiments/26_embedding_selection.py --stage embed
/opt/envs/milvus/bin/python experiments/26_embedding_selection.py --stage search
# 27 篇：排查手册四类最小复现（主实例，仅操作 demo_27_*）
/opt/envs/milvus/bin/python experiments/27_troubleshooting.py
# 28 篇：LangChain 集成（milvus-eval 环境）
/opt/envs/milvus-eval/bin/python experiments/28_langchain_integration.py
# 29 篇：milvus-backup 0.6.0 备份恢复演练（临时实例 probe-backup29）
bash scripts/probe_instance.sh up backup29 v3.0.7
/opt/envs/milvus/bin/python experiments/29_backup_migration.py
CONFIRM_CLEAN=1 bash scripts/probe_instance.sh clean backup29
```

本地到远程：

```bash
bash scripts/sync.sh           # 本地 -> 远程（排除 .git/.env/__pycache__/evidence）
bash scripts/pull_evidence.sh  # 远程 evidence/ -> 本地 evidence/
```

## 目录结构

```text
milvus_code/
├── app/                 # 公共件：config.py / client.py / data.py / evidence.py
├── deploy/              # docker-compose.yml：v3.0.7 三容器脱敏 Compose（第 02 篇）
├── experiments/         # 每篇一个可复跑脚本（01_hello_milvus.py …）
├── scripts/             # sync.sh / pull_evidence.sh / smoke_connect.py / probe_instance.sh / 探针 compose 模板
├── evidence/            # 原始输出与 SHA256SUMS（00-env/、s1-probes/、NN/）
├── requirements.txt     # 基础依赖（/opt/envs/milvus）
├── requirements-embed.txt  # sentence-transformers（/opt/envs/milvus-embed）
├── requirements-eval.txt   # ragas / langchain（/opt/envs/milvus-eval）
├── requirements-lite.txt   # milvus-lite（/opt/envs/milvus-lite）
├── .env.sample          # 变量名与占位，无真实值
└── README.md
```

## 环境变量（`.env.sample` 占位，真实值只放远程 `.env`，权限 600）

| 变量 | 说明 |
| --- | --- |
| `MILVUS_URI` | 默认 `http://127.0.0.1:19530` |
| `MILVUS_DB` | 默认 `demo_blog`（专栏实验独立库） |
| `DASHSCOPE_API_KEY` | 18 / 19 / 26 / 28 篇需要（百炼多模态与文本 embedding、RAGAS） |

## 证据位置

- `evidence/00-env/`：环境基线（版本、部署与依赖）、各环境 freeze、依赖隔离、资源预算、密钥扫描、临时实例冒烟
- `evidence/s1-probes/`：S1 探针结论（结论 `.md` + 原始输出 + `SHA256SUMS`）
- `evidence/NN/`：第 NN 篇的原始 stdout/stderr、版本信息与 `SHA256SUMS`（已产出 `01/`–`29/` 全部 29 个目录；`23/verify.json` 是 23 篇时点的总表校验，汇总其中 22 个逐篇证据目录共 99 个文件的哈希结果，24–29 篇的哈希以各自目录的 `SHA256SUMS` 为准）

## 语句说明

- 所有实验使用自造数据与固定随机种子；集合 / 数据库 / 桶统一 `demo_*` / `demo_blog` 前缀。
- 不修改、不删除既有业务集合；高风险实验只在临时实例执行。
- 文中未实测的内容会标注「基于文档整理」及版本日期。
