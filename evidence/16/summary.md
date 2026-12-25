# Milvus 3.0 四项检索增强实测汇总

| 特性 | 判定 | 关键证据 |
| --- | --- | --- |
| FunctionChain L2_RERANK | supported | base=[0.0, 1.0, 2.0, 3.0, 4.0] → L2=[4.0, 3.0, 2.0, 1.0, 0.0] |
| StructArray | partial | 读写 ok，子字段过滤报错 4/4 |
| FAISS Passthrough | unsupported (3.0.7) | IndexType 常量 [] |
| EmbList | supported（需先建 `emb_list[emb]` 向量索引） | search={'status': 'ok', 'result': [(3, 0, 0.9431), (2, 2, 0.9231), (2, 1, 0.9231), (2, 0, 0.9231), (4, 0, 0.8994)]} |
