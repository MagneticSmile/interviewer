# 面试题、参考要点与追问策略生成指南（Research 步骤 9）

本指南仅在 Research 模式生成结构化面试问题与代码考核题时按需加载。输出必须符合 `schemas/question.schema.json`，并继承 `prompt-template.md` 的难度分布与代码题基本规范。

## 1. 第一部分：项目内容考核题设计

- **按核心项目分节**：每节 1~4 题，宁精勿多；难度使用 `基础` / `中等` / `深入`（以 `中等` 为主，`基础` 与 `深入` 点缀）。
- **强制证据绑定**：
  - 每道题必须填写 `project_id`、`target_claim_ids`、`source_block_ids`。
  - 如引用了研究资料，填写 `evidence_ids`；若任一引用的证据为 `unverified_offline`，**必须**设置 `uses_unverified_research: true`。
- **结构化面试官辅助字段**：
  - `verification_intent`：明确这道题到底要证实或证伪哪一项技术声明或个人贡献。
  - `reference_points`（2~4 条）：真正做过该工程的人能够说出的关键机制、权衡或排障细节（并非死记硬背的教科书定义）。
  - `red_flags`（1~3 条）：表明候选人仅停留在概念层面、混淆口径或未亲自落地的高信号特征。
  - `follow_up_strategy`（1~3 组 `{trigger, follow_up_question}`）：给出条件触发式追问（例如「若候选人只答了开环 L2 下降」→ 追问闭环碰撞率与协变量偏移案例）。

## 2. 第二部分：代码能力考核题设计（含可执行验证）

- 使用 Python 编写，紧扣候选人简历中的项目背景，并融合 LeetCode 常见的**动态规划（DP）或贪心算法**（`algorithm_paradigm`：`dp` / `greedy` / `dp_and_greedy`）。
- 仅使用 Python 标准库或通用基础数值/PyTorch 概念（避免依赖 ROS、CUDA 等重型专用环境），其中 `reference_solution_python` 与 `test_harness_python` 必须能在标准 Python 3.10+ 环境下独立运行通过！
- 必须包含：
  - `related_project_ids` 与 `related_claim_ids`
  - `requirements`（清晰函数签名、输入输出与边界要求）
  - `scoring_points`（至少 2 条，短横线评分点）
  - `example_io`（可直接阅读的示例输入输出）
  - `reference_solution_python`（完整、干净、带类型注解的标准答案）
  - `complexity_analysis`（明确时间与空间复杂度）
  - `test_harness_python`（覆盖常规样例与空输入/单元素等边界情况的 `assert` 断言脚本，供 `validate_artifacts.py --execute-coding-answer` 真实执行验证）。

## 3. 公平性与非决策声明

- 严禁出现任何与岗位无关的个人属性问题。
- `decision_disclaimer` 必须明确声明：「本报告仅作为技术面试核验参考材料，不构成自动化录用或淘汰决策，最终评估须由面试官结合现场作答综合判断。」
