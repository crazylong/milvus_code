# Resource budget and cleanup policy (T0.12)

Observed on the remote host (2026-12-23):

```text
$ df -h / /opt
Filesystem      Size  Used Avail Use% Mounted on
/dev/vda3        40G   18G   20G  48% /
/dev/vda3        40G   18G   20G  48% /

$ free -g
total        used        free      shared  buff/cache   available
Mem:              30          12           2           0          15          17
Swap:              0           0           0

$ docker images | grep -i milvus
milvusdb/milvus:v2.4.15 1.6GB
milvusdb/milvus:v3.0.4 1.39GB
milvusdb/milvus:v3.0.7 1.42GB
milvusdb/minio:RELEASE.2024-12-18T13-15-44Z 179MB
```

## Budget

| Item | Estimate | Cap / floor | Cleanup |
| --- | --- | --- | --- |
| Existing disk free | ~20G | disk reserve floor >= 5G after any install | — |
| Probe instances | volumes <= 2G each, one at a time | `mem_limit 4g` / 2 CPU; `down` keeps volumes, `clean` removes | pull evidence first, then `CONFIRM_CLEAN=1` `probe_instance.sh clean <tag>` |
| Milvus images | v3.0.4 1.39G + v3.0.7 1.42G already local | not counted twice | keep v3.0.4 for 01 H1; delete extras with `docker rmi` |
| 2.6 image (T1.6 / article 20) | pull + extract ~ +2G | keep only one 2.6 tag | `docker rmi` after the upgrade drill |
| `milvus-embed` env (torch) | ~3-5G | floor: >= 5G disk left after install; clean probe volumes first if below | keep for articles 05/06/L3 |
| Article 05 benchmark | 100k x 128 float32 raw ~51MB, index < 1G | peak memory <= 4G; never concurrent with a probe instance | drop `demo_*` collections after run |

After each cleanup record `df -h /` / `free -g`; if a floor is breached, pause the next probe and record the readings here.
