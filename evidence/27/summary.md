# 27 evidence: four symptoms

## recall@10 (baseline FLAT exact)
- IVF_FLAT nprobe_1: 1.0
- IVF_FLAT nprobe_4: 1.0
- IVF_FLAT nprobe_16: 1.0
- HNSW ef_10: 1.0
- HNSW ef_32: 1.0
- HNSW ef_128: 1.0
- partition scoped (p_storage rows 800, p_other rows 3200): recall 0.2033 vs full 1.0

## latency (30 queries)
- FLAT: P50 6.76 ms, P95 7.64 ms
- IVF_FLAT_nprobe_1: P50 6.76 ms, P95 7.51 ms
- IVF_FLAT_nprobe_4: P50 6.53 ms, P95 7.82 ms
- IVF_FLAT_nprobe_16: P50 8.81 ms, P95 11.35 ms
- HNSW_ef_10: P50 6.39 ms, P95 8.36 ms
- HNSW_ef_32: P50 6.42 ms, P95 7.66 ms
- HNSW_ef_128: P50 8.31 ms, P95 12.06 ms

## visibility
- count before / immediate / after flush: 100 / 100 / 98
- search after release: {'status': 'error', 'error': 'MilvusException: <MilvusException: (code=101, message=failed to search: collection not loaded[collection=471307337647263587])>'}
- search after reload: {'status': 'ok', 'result': [9]}

## memory (single observation on shared instance)
- RSS MB before / after insert / after drop: 1067.13 / 1121.24 / 1123.11, delta 54.11
- leftovers: []
