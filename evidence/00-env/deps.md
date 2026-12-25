# T1.5 依赖隔离记录（进行中）

- 日期：2026-12-23
- 方案：多 conda 环境（各自 `python=3.13.18`、不共用站点包），环境位于 `/opt/envs/`
- 目标环境与清单：
  - `/opt/envs/milvus`：`requirements.txt`（基础环境，已装并 freeze：`milvus-freeze.txt`）
  - `/opt/envs/milvus-lite`：`requirements-lite.txt` — `milvus-lite==3.2.2`、`pymilvus==3.0.5`
  - `/opt/envs/milvus-eval`：`requirements-eval.txt` — `ragas==0.4.4`、`datasets`、`langchain==1.7.1`、`langchain-core==1.9.6`、`langchain-milvus==0.4.0`、`openai==3.74.1`、`pymilvus==3.0.5`
  - `/opt/envs/milvus-embed`：`requirements-embed.txt` — `sentence-transformers==6.3.0`（会拉 torch，正在安装，**未完成**）

## 已完成验证

| 环境 | 安装 | 导入验证 | freeze |
| --- | --- | --- | --- |
| `milvus`（基础） | 成功 | `smoke_connect.py` 连接 v3.0.7 通过 | `milvus-freeze.txt` |
| `milvus-lite` | 成功（2026-12-23） | `milvus-lite 3.2.2` + `pymilvus 3.0.5` 元数据读取成功 | `milvus-lite-freeze.txt` |
| `milvus-eval` | 成功（2026-12-23） | `ragas 0.4.4`、`langchain 1.7.1`、`langchain-core 1.9.6`、`langchain-milvus 0.4.0`、`openai 3.74.1`、`pymilvus 3.0.5` 实际导入成功（`IMPORTS_OK`） | `milvus-eval-freeze.txt` |
| `milvus-embed` | 进行中（`pip install` 自 09:11 UTC 运行中；远程镜像拉取 torch 较慢） | 未验证 | 待生成 `milvus-embed-freeze.txt` |

## 结论

- `milvus-lite` 与 `milvus-eval` 两环境已可用，`ragas/langchain/openai` 在 Python 3.13 下安装并导入无冲突（需在 19 篇写作前再复跑一次实际 `ragas.evaluate` 最小调用）。
- `milvus-embed`（`sentence-transformers 6.3.0`）**尚未完成**；在完成前，05/06/L3 篇不得假设本地 embedding 环境可用。完成后需：验证 `from sentence_transformers import SentenceTransformer`、生成 `milvus-embed-freeze.txt`、把本段结论改为完成状态。
- 本次未发现需要降级锁版本（如 `openai` 或 `langchain-core` 回退）的冲突。
