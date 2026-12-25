# 多模态 RAG 三场景实测汇总

模型：`qwen3-vl-embedding`，实测维度 `1024`（自造 6 张 PNG，无外部版权素材）

| 场景 | Top1 | Top2 | Top3 |
| --- | --- | --- | --- |
| text_to_image | blue_lake (1.0) | green_mountain (0.3941) | red_sun (0.3676) |
| image_to_text | green_mountain (1.0) | blue_lake (0.5028) | red_sun (0.4364) |
| hybrid:rrf_k60 | green_mountain (0.032787) | blue_lake (0.032258) | red_sun (0.031498) |
| hybrid:weighted_0.7_text | green_mountain (1.0) | blue_lake (0.713358) | yellow_stars (0.699376) |
| hybrid:weighted_0.3_text | green_mountain (1.0) | blue_lake (0.735107) | red_sun (0.706549) |

调用次数：21；total_tokens=733（input_tokens=681，image_tokens=52）
