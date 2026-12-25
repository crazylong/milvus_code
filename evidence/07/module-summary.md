# Standalone 单进程日志模块标识（最近 60000 行，过滤周期性 sync/checkpoint 行）

| module | 命中行数 | 样例（截断至 420 字符） |
| --- | ---: | --- |
| `datanode` | 50 | `[2026/12/24 03:35:02.302 +00:00] [INFO] [datanode/services.go:824] ["query slots done"] [module=datanode] [totalSlots=12] [availableSlots=12] [indexStatsUsed=0] [indexStatsQueued=0` |
| `mixcoord` | 277 | `[2026/12/24 03:34:59.930 +00:00] [INFO] [rootcoord/root_coord.go:1011] ["received request to create collection"] [role=rootcoord] [dbName=demo_blog] [collectionName=demo_04_multi_t` |
| `proxy` | 485 | `[2026/12/24 02:51:14.917 +00:00] [INFO] [proxy/impl.go:6139] ["connect received"] [sdk_type=Python] [sdk_version=3.0.2] [local_time="2026-12-24 10:51:14.914190"] [user=] [host=REDA` |
| `querynode` | 367 | `[2026/12/24 03:35:01.058 +00:00] [INFO] [querynodev2/services.go:191] ["received watch channel request"] [collectionID=471307337642812512] [channel=by-dev-rootcoord-dml_11_47130733` |
| `rocksmq` | 28 | `[2026/12/24 02:23:32.376 +00:00] [INFO] [server/rocksmq_impl.go:349] ["Rocksmq stats"] [module=rocksmq] [cache=52680880] ["rockskv memtable "=2048] ["rockskv table readers"=192] ["` |
| `rootcoord` | 17 | `[2026/12/24 03:35:11.634 +00:00] [INFO] [tombstone/scheduler.go:77] ["tombstone added"] [module=rootcoord] [component=tombstone_sweeper] [tombstone=c:471307337642812512]` |
| `streamingcoord` | 1676 | `[2026/12/24 02:17:06.950 +00:00] [INFO] [balancer/balancer_impl.go:584] ["start to balance"] [module=streamingcoord] [component=balancer] [policy=vchannelFair]` |
| `streamingnode` | 330 | `[2026/12/24 03:34:59.935 +00:00] [INFO] [shards/shard_manager_collection.go:108] ["collection created in segment assignment service"] [module=streamingnode] [component=shard-manage` |

## 各模块原始样例行

### datanode
- `[2026/12/24 03:35:02.302 +00:00] [INFO] [datanode/services.go:824] ["query slots done"] [module=datanode] [totalSlots=12] [availableSlots=12] [indexStatsUsed=0] [indexStatsQueued=0] [compactionUsed=0] [importUsed=0] [importV3Used=0] [importV3QueuedSlots=0] [totalResource="cpu=2 memory=8071663616"] [usedResource="cpu=0 memory=0"] [availableResource="cpu=2 memory=8071663616"] [traceID=b79e763a43e764b9342a327faf754fc9] `
- `[2026/12/24 03:35:02.303 +00:00] [INFO] [datanode/services.go:903] ["CreateTask received"] [module=datanode] [properties="{\"cluster_id\":\"by-dev\",\"task_slot\":\"1\",\"task_cpu\":\"1\",\"collection_id\":\"471307337642812512\",\"database_name\":\"demo_blog\",\"task_id\":\"471307337642822555\",\"task_type\":\"Compaction\",\"collection_name\":\"demo_04_multi_types\",\"database_id\":\"471307337634330125\",\"task_memor`
### mixcoord
- `[2026/12/24 03:34:59.930 +00:00] [INFO] [rootcoord/root_coord.go:1011] ["received request to create collection"] [role=rootcoord] [dbName=demo_blog] [collectionName=demo_04_multi_types] [module=mixcoord] [traceID=da66523f553c8edd028f766a790f1b6a] [spanID=d43cb963fd911b87]`
- `[2026/12/24 03:34:59.930 +00:00] [INFO] [rootcoord/create_collection_task.go:793] ["assign partitions when create collection"] [module=mixcoord] [collectionName=demo_04_multi_types] [partitionIds="[471307337642812513]"] [partitionNames="[_default]"] [traceID=da66523f553c8edd028f766a790f1b6a] [spanID=d43cb963fd911b87]`
### proxy
- `[2026/12/24 02:51:14.917 +00:00] [INFO] [proxy/impl.go:6139] ["connect received"] [sdk_type=Python] [sdk_version=3.0.2] [local_time="2026-12-24 10:51:14.914190"] [user=] [host=REDACTED] [db=default] [module=proxy] [traceID=24840a0d9e217b463f192e349b297230] [spanID=316289bb9999d0c9]`
- `[2026/12/24 02:51:14.919 +00:00] [INFO] [connection/manager.go:104] ["client register"] [module=proxy] [sdk_type=Python] [sdk_version=3.0.2] [local_time="2026-12-24 10:51:14.914190"] [user=] [host=REDACTED] [identifier=471356060445704193] [last_active_time=2026/12/24 02:51:14.919 +00:00] [traceID=24840a0d9e217b463f192e349b297230] [spanID=316289bb9999d0c9]`
### querynode
- `[2026/12/24 03:35:01.058 +00:00] [INFO] [querynodev2/services.go:191] ["received watch channel request"] [collectionID=471307337642812512] [channel=by-dev-rootcoord-dml_11_471307337642812512v0] [currentNodeID=4] [module=querynode] [version=1798083301057769833] [traceID=12fef6cedacdf8c62e6e47a498481104] [spanID=12d447c57482502f]`
- `[2026/12/24 03:35:01.058 +00:00] [INFO] [delegator/delegator.go:1580] ["Init delete cache with list delete buffer"] [collectionID=471307337642812512] [replicaID=471307337641492549] [channel=by-dev-rootcoord-dml_11_471307337642812512v0] [version=1798083301057769833] [startTs=471356748534644754] [module=querynode] [sizePerBlock=1048576] [startTime=2026/12/24 03:34:59.769 +00:00] [traceID=12fef6cedacdf8c62e6e47a49848110`
### rocksmq
- `[2026/12/24 02:23:32.376 +00:00] [INFO] [server/rocksmq_impl.go:349] ["Rocksmq stats"] [module=rocksmq] [cache=52680880] ["rockskv memtable "=2048] ["rockskv table readers"=192] ["rockskv pinned"=96] ["store memtable "=2048] ["store table readers"=51072] ["store pinned"=96] ["store l0 file num"=0] ["store l1 file num"=0] ["store l2 file num"=7] ["store l3 file num"=0] ["store l4 file num"=0]`
- `[2026/12/24 02:33:32.377 +00:00] [INFO] [server/rocksmq_impl.go:349] ["Rocksmq stats"] [module=rocksmq] [cache=52680880] ["rockskv memtable "=2048] ["rockskv table readers"=192] ["rockskv pinned"=96] ["store memtable "=2048] ["store table readers"=51072] ["store pinned"=96] ["store l0 file num"=0] ["store l1 file num"=0] ["store l2 file num"=7] ["store l3 file num"=0] ["store l4 file num"=0]`
### rootcoord
- `[2026/12/24 03:35:11.634 +00:00] [INFO] [tombstone/scheduler.go:77] ["tombstone added"] [module=rootcoord] [component=tombstone_sweeper] [tombstone=c:471307337642812512]`
- `[2026/12/24 03:35:12.632 +00:00] [INFO] [tombstone/scheduler.go:77] ["tombstone added"] [module=rootcoord] [component=tombstone_sweeper] [tombstone=c:471307337642882583]`
### streamingcoord
- `[2026/12/24 02:17:06.950 +00:00] [INFO] [balancer/balancer_impl.go:584] ["start to balance"] [module=streamingcoord] [component=balancer] [policy=vchannelFair]`
- `[2026/12/24 02:17:06.950 +00:00] [INFO] [balancer/balancer_impl.go:588] ["collect all status..."] [module=streamingcoord] [component=balancer] [policy=vchannelFair] [resourceGroupHint=]`
### streamingnode
- `[2026/12/24 03:34:59.935 +00:00] [INFO] [shards/shard_manager_collection.go:108] ["collection created in segment assignment service"] [module=streamingnode] [component=shard-manager] [pchannel=by-dev-rootcoord-dml_11:rw@5] [message="{type=CreateCollection,vchannel=by-dev-rootcoord-dml_11_471307337642812512v0,timetick=471356748534644754,messageID=470047628627544441,lastConfirmed=470047628627544439,broadcastID=47130733`
- `[2026/12/24 03:34:59.935 +00:00] [INFO] [metricsutil/wal_write.go:109] ["append message into wal"] [module=streamingnode] [component=wal] [channel=by-dev-rootcoord-dml_0:rw@5] [message="{type=CreateCollection,vchannel=by-dev-rootcoord-dml_0_vcchan,timetick=471356748534644753,broadcastID=471307337634329482,broadcastVChannels=by-dev-rootcoord-dml_11_471307337642812512v0,by-dev-rootcoord-dml_0_vcchan,ackSyncUp=false,siz`
