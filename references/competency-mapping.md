# 岗位能力映射指南（Research 步骤 8）

本指南仅在 Research 模式执行岗位能力映射时按需加载，用于将候选人的技术声明与待核验缺口映射到自动驾驶端到端算法工程师的核心胜任力维度，避免重复出题或盲区遗漏。

## 1. 标准能力维度词表

对应 `schemas/question.schema.json` 中的枚举：

| 维度 ID | 核心考察内容 |
| :--- | :--- |
| `system_architecture` | 端到端/感知/规控模块边界、输入输出表征、坐标系与安全护栏耦合设计 |
| `algorithm_depth` | 模型结构选型、损失函数、多模态建模、轨迹优化（如 iLQR/DP/QP）的数学与工程权衡 |
| `data_and_training` | 数据清洗、困难样本挖掘、类别不平衡、协变量偏移与闭环微调策略 |
| `experimental_rigor` | 基线设定、控制变量消融、数据泄露排查、负向回归分析 |
| `evaluation_methodology` | 开环与闭环指标口径、仿真与实车一致性、长尾安全评测 |
| `deployment_engineering` | ONNX/TensorRT 导出、FP16/INT8 量化精度恢复、算子融合、延迟与显存预算控制 |
| `individual_ownership` | 真实个人代码与决策边界、关键故障排查经历、跨模块协作接口 |
| `coding_algorithms` | 结合自动驾驶场景的 Python 编码、动态规划/贪心算法建模与边界健壮性 |

## 2. 优先级排序规则

按以下顺序分配有限的面试题配额（宁精勿多）：
1. **高风险核心声明**：高权重指标未交代基线/评测口径，或个人贡献归属模糊（`ambiguous` / `mixed_team`）。
2. **核心岗位能力主干**：与 `target_role` 直接绑定的 3~4 个核心维度（例如端到端规划岗位优先覆盖 `system_architecture`、`algorithm_depth`、`evaluation_methodology`、`deployment_engineering`）。
3. **验证缺口覆盖**：确保每个 `priority: "high"` 的 `verification_gap` 至少被 1 道题或追问分支覆盖。

## 3. 去重与均衡约束

- 同一项目下同一能力维度不重复出同类基础题。
- 每道项目题标注 1~2 个最核心的 `competency_dimensions`，不堆砌全部维度。
- 最终汇总写入 `competency_coverage`，确保每个被覆盖维度的 `covered_question_ids` 均真实存在于题目列表中。
