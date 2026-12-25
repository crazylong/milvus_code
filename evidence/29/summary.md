# 29 evidence: milvus-backup 0.6.0 drill

- source_count: 30
- restored_count: 30, ids_complete: True
- top3 ids/titles equal: True / True
- top3 before: [{"id": 5, "title": "demo-doc-0005", "distance": 0.0}, {"id": 12, "title": "demo-doc-0012", "distance": 0.17422}, {"id": 6, "title": "demo-doc-0006", "distance": 0.204078}]
- top3 after: [{"id": 5, "title": "demo-doc-0005", "distance": 0.0}, {"id": 12, "title": "demo-doc-0012", "distance": 0.17422}, {"id": 6, "title": "demo-doc-0006", "distance": 0.204078}]

- version: rc=0 ms=41.27
- check: rc=0 ms=86.96
- create: rc=0 ms=3134.07
- get: rc=0 ms=54.41
- restore: rc=0 ms=6166.81
- cleanup: {"collections_left": []}
