# T1.3 External Collection 探针结论

- 日期：2026-12-23；临时实例 tag：`probe-storage`（`user.yaml` 开启 `common.storage.useLoonFFI: true`；独立 MinIO 桶 `demo-ext-parquet` 位于该临时实例自带 MinIO 卷内，未使用主实例 MinIO）
- 对应 needs §11：#3（External Collection 对 MinIO 的配置与语义）
- 最小复现脚本：`scripts/probes/external_collection_probe.py`
- 原始输出：`run.json`、`run.err`

## 结论：**支持（refresh 后必须 release + load 才能看到新数据）**

### 可用配置（实测）

```json
{
  "external_source": "s3://demo-ext-parquet/data/",
  "external_spec": {
    "format": "parquet",
    "extfs": {
      "cloud_provider": "minio",
      "endpoint_url": "http://minio:9000",
      "region": "us-east-1",
      "access_key_id": "<probe minioadmin>",
      "access_key_value": "<probe minioadmin>",
      "use_ssl": "false"
    }
  }
}
```

- 关键约束（均来自服务端报错原文）：
  1. **不支持用户自定义主键**：`external collection ... does not support user-defined primary key field id: invalid parameter`；服务自动生成 `__virtual_pk__`（`auto_id=true`）。普通字段 `id` 只能作为 `external_field` 映射的标量列。
  2. `extfs` 必须给 `cloud_provider`（支持列表含 `minio`）；`endpoint_url`、`region`、凭据必须齐备。`endpoint_url` 必须是 Milvus 容器可达地址 `http://minio:9000`（非宿主 29000）。
  3. 仅 `storage_type: remote` 不能通过校验（报 `credential mode missing`）；`external_source` 用 `http://` 不被接受（允许 `s3`/`minio`/`aws` 等）。`minio://minio:9000/demo-ext-parquet/data/` 也可建表成功（试过），本脚本采用 `s3://` + `endpoint_url`。

### 生命周期实测

| 步骤 | 结果 |
| --- | --- |
| 创建外部集合（Parquet + 字段映射 id/vec/title） | OK（`describe_collection` 返回 `external_source`/`external_spec`） |
| 第一次 `refresh_external_collection(collection_name=...)` | `job_id=471331938328431053`，轮询到 `RefreshCompleted`，progress=100，耗时约 4.2s |
| `load_collection` | OK |
| 第一次 refresh 后 `query` / `search` | **count=0、search=[]**（待复核异常，见下） |
| 再上传第二个 Parquet（2 行）后第二次 refresh | `job_id=471331938329931098`，`RefreshCompleted`，耗时约 0.19s |
| release 后重新 load 再 query | **count=7，ids=[1..7]**（两个文件都已生效） |
| 只读验证：`insert` | 被拒：`code=1100 insert operation is not supported for external collection` |

### 首刷可见性复核（2026-12-23，已闭环）

最小复现：`scripts/probes/external_refresh_probe.py`（原始输出 `refresh-recheck.json`、`refresh-recheck.err`），清空桶后只放 `part-000.parquet`（ids 1–5）：

| 步骤 | 结果 |
| --- | --- |
| `refresh_external_collection` → `RefreshCompleted` → `load_collection` → `query` | **count=0** |
| 同一次 refresh 后 `release_collection` → `load_collection` → `query` | **count=5，ids=[1..5]** |
| 无新文件再次 refresh → release/load → query | count=5（无重复） |
| 上传 `part-001.parquet`（ids 6–7）→ refresh → release/load → query | **count=7，ids=[1..7]** |
| 等待 5s 后再次 release/load → query | count=7 |

**结论**：不是「需要二次 refresh」，而是 **`refresh` 完成后必须 `release_collection` + `load_collection` 才能让 QueryNode 看到新 segment**；首次 `load_collection` 若与 refresh 同轮执行，仍可能停留在旧视图。因此正确流程为 `refresh → 轮询 RefreshCompleted → release → load → query/search`。

## 对写作的影响

- 11 篇：**可作为 P0 正常撰写**，正文必须显式写出 `refresh → release → load` 三步与「仅 refresh 不 reload 查不到」的实测现象；主键字段按自动 `__virtual_pk__` 说明，不能写用户自定义主键。
- 配置样例必须使用 Milvus 容器内部地址 `http://minio:9000`（不是宿主机 `29000`），并注明 `cloud_provider=minio`、`region` 与凭据为必填。
- `T2.4` 直接复用本探针脚本的配置与桶命名（`demo-ext-parquet`）。
