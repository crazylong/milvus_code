# 26 篇证据摘要：三种 Embedding 选型实测

| 模型 | 维度 | 加载 ms | 批量编码 20 条 ms | 单条查询 ms | Hit@1 | Hit@3 |
| --- | --- | --- | --- | --- | --- | --- |
| `BAAI/bge-small-zh-v1.5` | 512 | 68634.66 | 85.58 | 15.68 | 5/5 | 5/5 |
| `text-embedding-v3` | 1024 | - | 1163.95 | 314.25 | 5/5 | 5/5 |
| `sentence-transformers/all-MiniLM-L6-v2` | 384 | 2664.36 | 131.4 | 15.26 | 1/5 | 2/5 |

## bge_small_zh
- 查询「HNSW 索引的 ef 参数如何平衡召回和延迟」期望 [4]，Top3 ID [4, 5, 7]，Hit@1=True，Hit@3=True
- 查询「文本字段和稀疏倒排索引做全文检索」期望 [5]，Top3 ID [5, 6, 8]，Hit@1=True，Hit@3=True
- 查询「开启鉴权后普通用户建表被拒绝」期望 [12]，Top3 ID [12, 19, 0]，Hit@1=True，Hit@3=True
- 查询「升级前为什么要在临时实例演练」期望 [16]，Top3 ID [16, 17, 19]，Hit@1=True，Hit@3=True
- 查询「快照和备份到底有什么区别」期望 [2]，Top3 ID [2, 15, 19]，Hit@1=True，Hit@3=True

## dashscope_v3
- 查询「HNSW 索引的 ef 参数如何平衡召回和延迟」期望 [4]，Top3 ID [4, 6, 17]，Hit@1=True，Hit@3=True
- 查询「文本字段和稀疏倒排索引做全文检索」期望 [5]，Top3 ID [5, 6, 4]，Hit@1=True，Hit@3=True
- 查询「开启鉴权后普通用户建表被拒绝」期望 [12]，Top3 ID [12, 13, 11]，Hit@1=True，Hit@3=True
- 查询「升级前为什么要在临时实例演练」期望 [16]，Top3 ID [16, 19, 17]，Hit@1=True，Hit@3=True
- 查询「快照和备份到底有什么区别」期望 [2]，Top3 ID [2, 15, 3]，Hit@1=True，Hit@3=True

## minilm
- 查询「HNSW 索引的 ef 参数如何平衡召回和延迟」期望 [4]，Top3 ID [4, 8, 18]，Hit@1=True，Hit@3=True
- 查询「文本字段和稀疏倒排索引做全文检索」期望 [5]，Top3 ID [17, 5, 1]，Hit@1=False，Hit@3=True
- 查询「开启鉴权后普通用户建表被拒绝」期望 [12]，Top3 ID [18, 11, 8]，Hit@1=False，Hit@3=False
- 查询「升级前为什么要在临时实例演练」期望 [16]，Top3 ID [17, 18, 11]，Hit@1=False，Hit@3=False
- 查询「快照和备份到底有什么区别」期望 [2]，Top3 ID [3, 18, 11]，Hit@1=False，Hit@3=False

- 清理后残留集合：[]
- 边界说明：['BGE-M3 (2.27GB) not downloaded: disk free ~7.4GB and mirror speed ~1MB/s; used BAAI/bge-small-zh-v1.5 (95MB) instead.']
