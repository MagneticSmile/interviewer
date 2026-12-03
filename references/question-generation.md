# 面试题、时间预算与多类型代码题生成指南（Research 步骤 9）

本指南仅在 Research 模式生成结构化面试问题与代码考核题时按需加载。输出必须符合 `schemas/question.schema.json`（`schema_version: "0.5.0"`）。

## 1. 面试时间预算规划（30 / 45 / 60 / 90 分钟）

根据面试时长 `interview_duration_minutes` 设置 `time_budget_allocation`，并确保 `intro + project_qa + coding + candidate_qa == total_minutes`，同时所有项目题 `estimated_minutes` 之和不超过 `project_qa_minutes`，代码题 `estimated_minutes` 不超过 `coding_minutes`：

| 总时长 | 开场对齐 | 项目深挖 (`project_qa_minutes`) | 代码考核 (`coding_minutes`) | 候选人提问 | 建议项目题数量 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **30 分钟** | 2 分钟 | 14 分钟 | 12 分钟 | 2 分钟 | 2 题（高风险核心声明） |
| **45 分钟** | 3 分钟 | 24 分钟 | 15 分钟 | 3 分钟 | 3~4 题 |
| **60 分钟** | 5 分钟 | 30 分钟 | 20 分钟 | 5 分钟 | 4~5 题 |
| **90 分钟** | 5 分钟 | 50 分钟 | 25 分钟 | 10 分钟 | 6~8 题（多项目系统深挖） |

## 2. 第一部分：项目内容考核题设计

- **严格关联校验**：
  - `project_id` 必须与所有 `target_claim_ids` 所属项目完全一致。
  - `source_block_ids` 必须与每条目标声明的块存在交集且不越出项目块范围。
  - 挂接的每条 `evidence_ids` 必须与本题的 `target_claim_ids` 存在共同声明。
  - 若引用了任一 `unverified_offline` 证据，**必须**设 `uses_unverified_research: true`。
- **必备高质量面试官字段**：
  - `source_excerpt`：从 `source_block_ids` 逐字摘录的原文依据（校验器会检查逐字落盘）。
  - `estimated_minutes`：本题预计提问与追问用时（分钟）。
  - `verification_intent`：本题要证实或证伪的核心技术声明或个人贡献边界。
  - `reference_points`（2~4 条）：真实一线工程实践者能讲清的机制、权衡或排障要点。
  - `acceptable_alternatives`（至少 1 条）：**可接受的替代技术解释**（例如团队因车端算力选用锚点回归+打分器而非多步扩散、或用内部成熟框架而非手写通信原语），避免把单一标准答案教条化。
  - `red_flags`（1~3 条）：概念混淆（如把 PETR 混同 BEVFormer、把 NAVSIM 混同交互式闭环）或仅停留在表面调包的高风险信号。
  - `follow_up_strategy`（1~3 组 `{trigger, follow_up_question}`）：条件触发式追问。

## 3. 第二部分：多类型代码能力考核题与独立测试设计

不再强制全部使用 DP 或贪心！根据目标岗位与候选人项目声明，在以下 6 类 `coding_category` 中择优选择：

| `coding_category` | 适用岗位 / 简历方向 | 典型题目方向 |
| :--- | :--- | :--- |
| `tensor_ops` | BEV / Transformer / 感知规划通用 | 掩码聚合、批量索引采样、轨迹张量对齐与广播 |
| `numerical_stability` | 训练优化 / 量化部署 / 概率建模 | LogSumExp/Softmax 稳定实现、混合精度溢出防护、加权平滑 |
| `geometry_math` | BEV / 3D 感知 / 标定与规控 | 3D→2D 针孔投影与视锥掩码、SE(2)/SE(3) 位姿变换、碰撞圆盘/OBB 判定 |
| `training_debugging` | 训练系统 / 多任务 Loss / 数据工程 | 梯度累积与损失归一化、动态样本均衡采样、标签泄露/对齐检查 |
| `algorithms_dp_greedy` | 规划搜索 / 轨迹选择 / 算法基础 | 速度曲线 DP、带代价与安全约束的路径规划、贪心调度 |
| `system_data_pipeline` | 数据闭环 / 推理调度 / 时序缓存 | 滑动窗口时序缓存、多传感器时间戳近似同步 |

**独立测试设计要求（`test_design`）**：
- `reference_solution_python` 与 `test_harness_python` 必须仅使用 Python 3.10+ 标准库（`math`、`collections`、`heapq`、`itertools` 等），不得包含文件/网络/系统命令操作。
- 必须在 `test_design` 中如实声明 `harness_origin`：
  - `independent_verifier` / `curated_benchmark`：由独立验证者或审核基准提供的测试用例。
  - `same_model_generated`：由同一模型与参考答案一同生成的断言；此时必须设 `independent_review_required: true`，**不得仅因自生成断言通过就认定参考答案完全无误**。
- `test_cases_summary` 至少覆盖常规样例、边界/退化输入与数值/不变量检验。
- 生成后须逐项对照题目约束静态复核参考答案，并手工重算示例输入输出；并列规则若针对完整结果（如路径或序列），不得用局部索引比较代替全局规则。自生成样例与断言不能证明答案正确。
- 掩码只决定哪些值参与计算，不豁免输入结构校验；题目要求校验完整张量/序列形状时，必须检查所有帧与候选，包括被掩码排除的元素。

## 4. 公平性与非决策声明

- 严禁出现任何与岗位无关的个人属性问题。
- `decision_disclaimer` 必须明确声明本报告仅作面试核验参考，不构成自动化录用或淘汰决策。
