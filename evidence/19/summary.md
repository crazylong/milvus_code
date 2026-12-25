# RAGAS 四指标对照（20 题自造评测集）

| 指标 | 纯向量 | 混合检索/RRF | 差值 |
| --- | ---: | ---: | ---: |
| `context_precision` | `0.975` | `0.975` | `0.0` |
| `context_recall` | `1.0` | `1.0` | `0.0` |
| `faithfulness` | `0.9233` | `0.9333` | `0.01` |
| `answer_relevancy` | `0.7518` | `0.733` | `-0.0188` |

judge：`qwen-plus`（temperature=0）；embedding：`text-embedding-v3`；RAGAS 0.4.4；固定回答 prompt `ragas-s4-v1`；top_k=3。
