# 21 篇证据摘要：生产化清单验证

- 实例：`probe-rbac`（v3.0.7，临时端口 29530/29091，未触碰 `/opt/db`）。
- 无凭据连接：`error` — `MilvusException: <MilvusException: (code=2, message=Fail connecting to server on 127.0.0.1:29530, illegal connection params or server unavailable)>`。
- root 凭据连接：`server_version=3.0.7`。
- 受限用户 `demo_writer` 仅授 `Collection/Search`：Search `ok`；CreateCollection `_MultiThreadedRendezvous: <_MultiThreadedRendezvous of RPC that terminated with:
	status = StatusCode.PERMISSION_DENIED
	details = "PrivilegeCreateCollection: permission deny to demo_writer in the `default` database"
	debug_error_string = "PERMISSION_DENIED:PrivilegeCreateCollection: permission deny to demo_writer in the `default` database"
>`。
- 限流（`quotaAndLimits.forceDenyAllDDL: true`）：`MilvusException: <MilvusException: (code=9, message=quota exceeded[reason=rate type: DDLCollection])>`。
- `/healthz`：RBAC 阶段 `OK`；限流阶段 `OK`。
- `/metrics` 行数：RBAC 阶段 `13701`；限流阶段 `12639`（9091 端口无需鉴权）。
- 恢复校验（Snapshot）：源 `[0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10]` → 恢复 `[0, 1, 2, 3, 4, 5, 6, 7]`。
- 备份工具证据：`milvus-backup 0.6.0` 的 `create --format snapshot --strategy skip_flush` 与 `restore -s _recover` 见 `evidence/s1-probes/backup-restore/backup-restore.md`（源与恢复均 5 行 `[0..4]`）。
- 管理端点配置：`{"configs":[{"key":"quotaAndLimits.forceDenyAllDDL","value":"true","source":"FileSource"},{"key":"common.security.authorizationEnabled","value":"true","source":"FileSource"}]}`。
- 部署坑：`user.yaml` 挂载到容器内 `/milvus/configs/user.yaml` 后须对容器内 milvus 用户可读（宿主 644）；若设 600，日志出现 `init baseTable with file failed`，配置回落默认值，MixCoord 占用 19530 导致 Proxy `bind: address already in use`，健康端口无法就绪。

## 复算命令

```bash
# 口令由远端生成并注入环境变量，仅写入 /opt/tmp/milvus-probe/rbac/user.yaml（不入库）
bash scripts/probe_instance.sh up rbac v3.0.7
MILVUS_PROBE_ROOT_PW=... MILVUS_PROBE_WRITER_PW=... /opt/envs/milvus/bin/python experiments/21_production_checklist.py --stage rbac
# 追加 quotaAndLimits.forceDenyAllDDL: true 并 docker restart probe-rbac-standalone
MILVUS_PROBE_ROOT_PW=... /opt/envs/milvus/bin/python experiments/21_production_checklist.py --stage quota
MILVUS_PROBE_ROOT_PW=... /opt/envs/milvus/bin/python experiments/21_production_checklist.py --merge
```
