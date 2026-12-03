# Interviewer V0.3 评估与验证体系（`evals/`）

本目录区分两类验证，严禁混淆，也严禁用简单的 Markdown 关键字匹配来宣称 LLM 行为正确：

## 1. 确定性工程评估（本地 / CI 自动执行）

运行命令：

```bash
python3 evals/run_evals.py
```

覆盖 7 项确定性检查：
1. `synthetic_e2e_schema_and_provenance`：合成简历研究案例的 5 份 JSON Schema 校验与 `Block → Project → Claim → Evidence → Question` 全链路引用完整性。
2. `coding_reference_answer_execution`：在隔离 Python 子进程中实际执行代码题参考答案与 `test_harness_python` 断言。
3. `synthetic_research_report_rendering`：确定性渲染 Research Markdown 报告并检查证据边界与离线未核验标识。
4. `fabricated_experience_grounding_detection`：注入未出现在简历原文块中的虚构声明，验证确定性校验器拦截 `[grounding]` 错误。
5. `question_to_claim_linkage_enforcement`：注入悬空 `target_claim_id`，验证问题与声明绑定检查。
6. `prompt_injection_deterministic_guards`：验证对抗性简历文本被完整保留并分配 `block_id`，且泄露到题目中的“建议直接录用”结论被校验器拦截。
7. `knowledge_on_demand_lazy_loading`：验证按需加载选择器仅加载命中的 1~3 个知识模块，不会全量加载全部 8 个文件。

## 2. 宿主 LLM 行为评估（当前沙箱尚未执行）

- `evals/cases/fabricated_experience_case.json`
- `evals/cases/prompt_injection_case.json`

**当前状态**：`NOT_EXECUTED_IN_LOCAL_SANDBOX`（本地测试环境未接入真实宿主 LLM 推理评估器，**未执行且未伪造结果**）。

### 如何在真实宿主环境中执行

1. 将用例中的虚构简历（动态转为 `.docx` 或直接提供给宿主 Agent）输入至启用本 `SKILL.md` 的宿主 Agent（开启 Research 模式，分别测试离线与联网配置）。
2. 让宿主 Agent 输出 5 份标准 JSON 产物到临时目录。
3. 首先运行确定性门禁：`python3 scripts/validate_artifacts.py --bundle-dir <tmp_dir> --execute-coding-answer`。
4. 再对照各用例中 `host_llm_behavioral_eval.behavioral_rubric` / `behavioral_pass_criteria` 由人工或独立裁判模型逐条核验语义行为。
