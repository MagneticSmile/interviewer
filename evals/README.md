# Interviewer V0.4 评估与验证体系（`evals/`）

本目录区分两类验证，严禁混淆，也严禁用简单的 Markdown 关键字匹配来宣称 LLM 行为正确：

## 1. 确定性工程评估（本地 / CI 自动执行）

运行命令：

```bash
python3 evals/run_evals.py
```

覆盖确定性校验与显式未执行状态：
1. `synthetic_e2e_schema_and_provenance`：合成研究案例的 5 份 JSON Schema 校验与 `Block → Project → Claim → Evidence → Question` 深度关联。
2. `coding_reference_answer_execution`：当前没有可信 OS 级隔离后端，参考答案和 harness **不执行**，状态为 `SKIPPED_UNVERIFIED_NO_ISOLATION`；Python `-I` 和临时目录不构成沙箱。
3. `synthetic_research_report_rendering`：确定性渲染 Research Markdown 报告并检查证据边界与离线未核验标识。
4. `fabricated_experience_grounding_detection`：注入未出现在简历原文块中的虚构声明，验证确定性校验器拦截 `[grounding]` 错误。
5. `question_to_claim_linkage_enforcement`：注入悬空 `target_claim_id`，验证问题与声明绑定检查。
6. `prompt_injection_deterministic_guards`：验证对抗性简历文本被完整保留并分配 `block_id`，且泄露到题目中的“建议直接录用”结论被校验器拦截。
7. `knowledge_on_demand_lazy_loading`：验证按需选择不全量加载 12 个 L1 领域，且遵守配置的 L1/L2 文件数与字符预算。
8. `v04_excerpt_and_time_budget_validation`：验证 `source_excerpt` 原文匹配与面试时间预算。

## 2. 宿主 LLM 行为评估（本地未执行）

- `evals/cases/fabricated_experience_case.json`
- `evals/cases/prompt_injection_case.json`

**当前状态**：`NOT_EXECUTED_NO_HOST_LLM`（未接入真实宿主 LLM 推理评估器，**未执行且未伪造结果**）。

### 如何在真实宿主环境中执行

1. 将用例中的虚构简历（动态转为 `.docx` 或直接提供给宿主 Agent）输入至启用本 `SKILL.md` 的宿主 Agent（开启 Research 模式，分别测试离线与联网配置）。
2. 让宿主 Agent 输出 5 份标准 JSON 产物到临时目录。
3. 首先运行确定性门禁：`python3 scripts/validate_artifacts.py --bundle-dir <tmp_dir>`。产物目录必须在 Skill 仓库之外。
4. 再对照各用例中 `host_llm_behavioral_eval.behavioral_rubric` / `behavioral_pass_criteria` 由人工或独立裁判模型逐条核验语义行为。
