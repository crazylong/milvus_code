# T1.1 Storage V3 探针结论

- 日期：2026-12-23；临时实例 tag：`probe-storage`（镜像 `milvusdb/milvus:v3.0.7`，独立端口 `29530/29091/22379/29000`）
- 对应 needs §11：#2（Storage V3 默认/开启/回退边界）
- 最小复现脚本：`scripts/probes/storage_v3_probe.py`、`experiments/01_hello_milvus.py`
- 原始输出与配置摘录：本目录 `config-default.txt`、`run-default.json`、`run-enabled.json`、`minio-*.txt`、`text-after-enable.json`、`text-after-disable.json`

## 结论：**支持（有限定的开关行为）**

1. 镜像内默认配置（`docker run --rm ... grep useLoonFFI /milvus/configs/milvus.yaml`）：`common.storage.useLoonFFI: false`。
2. 默认配置（空 `user.yaml`）：
   - 普通集合建表 / 100 向量写入 / flush / 搜索 top3 正常（`run-default.json`）。
   - 含 `DataType.TEXT` 字段的建表失败：`MilvusException code=1100: TEXT field requires StorageV3; enable common.storage.useLoonFFI`。
3. 在临时实例写入 `user.yaml`：

   ```yaml
   common:
     storage:
       useLoonFFI: true
   ```

   重启后 healthy；同一脚本通过：`DataType.TEXT` 建表、写入 176 字符文本、query 回读 `roundtrip_equal=true`（`text-after-enable.json`）。
4. MinIO 卷结构：开启前后 `a-bucket` 顶层均为 `files/insert_log/<...>`、`files/stats_log/<...>`，底层对象为 `xl.meta`（`minio-default-tree.txt` / `minio-enabled-tree.txt` / `minio-file-types-enabled.txt`）。仅看浅层目录**看不出**独立的 manifest 前缀，不能据此声称「目录结构发生可见变化」。
5. 回退测试：清空 `user.yaml` 后在同一卷重启——healthy，既有普通集合可读可搜索（`run-disabled.json`）；再建 TEXT 集合仍报同一 `code=1100`（`text-after-disable.json`）。说明开关可逆地控制 TEXT 能力。

## 限制与未验证

- 未验证「V3 写入的 TEXT 集合数据」在关闭开关后是否仍可查询（脚本在切换前已 drop 集合）；12 篇写作不得超出此证据。
- 未验证官方所称「开启后不能回滚」的边界：本次只验证了同一卷在仅有兼容数据时可正常关闭开关启动。
- 未定位 V3 manifest 在 MinIO 中的具体路径（需更深层对象清单或服务日志才能断言）。

## 对写作的影响

- 12 篇（Storage V3）：可实测开启/关闭 + TEXT 行为差异，但「三层结构 Manifest/列组/Delta Log 在 MinIO 的实际落盘」需补一次带对象清单的探针（列为待办）或改以官方口径标注。
- 14 篇（TEXT）：**必须**先在测试环境开启 `common.storage.useLoonFFI: true`，否则建表报 `code=1100`；单机默认配置不支持 TEXT。若 14 篇在 `demo_blog`（主实例默认未开启）写，需先决定是否走临时实例或调整范围（回写 14 篇断言与 plan T1.4）。
