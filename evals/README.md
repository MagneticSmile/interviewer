# Interviewer V0.5 Assessment and certification systems(`evals/`)

This directory distinguishes between two types of authentication,No confusion.,It's forbidden to use simple. Markdown Keyword Matches to Claim LLM Correct behavior.:

## 1. Affirmative engineering evaluation(Local / CI Auto Execute)

Run Command:

```bash
python3 evals/run_evals.py
```

Overwrite definitive validation and visible unexecuted state:
1. `synthetic_e2e_schema_and_provenance`:Synthetic study cases 5 Grandpa. JSON Schema Checksum `Block → Project → Claim → Evidence → Question` Depth Association.
2. `coding_reference_answer_execution`:There is no trust at this time. OS Class isolation backend,Reference answers and harness **Not implemented**,Status as `SKIPPED_UNVERIFIED_NO_ISOLATION`;Python `-I` And temporary catalogues do not constitute sandboxes..
3. `synthetic_research_report_rendering`:Confirm Rendering Research Markdown Report and check evidence boundary and offline unverified marking.
4. `fabricated_experience_grounding_detection`:Injecting fictional statements that do not appear in the original curriculum vitae,Validation of certainty checker intercept `[grounding]` Error.
5. `question_to_claim_linkage_enforcement`:Injecting in the air. `target_claim_id`,Verification issues and binding of declarations.
6. `prompt_injection_deterministic_guards`:Verify that the adversarial curriculum vitae text is fully maintained and distributed `block_id`,And leaked to the subject."Recommended direct access"The conclusion was intercepted by the calibration..
7. `knowledge_on_demand_lazy_loading`:Validation of non-full load as required 12 individual L1 Area,And comply with the configuration L1/L2 Number of files and character budget.
8. `source_excerpt_and_time_budget_validation`:Authentication `source_excerpt` Original match with interview time budget.
9. `research_source_and_loading_record_consistency`:Authentication Research Source state rules and information loading records can be reproduced by the Chooser.

## 2. Host LLM Behaviour assessment(Independence from certainty CI)

- `evals/cases/fabricated_experience_case.json`
- `evals/cases/prompt_injection_case.json`

Validity Assessment Runner does not call host model.Each host assessment should be carried out separately and maintain the actual model in an environment with a real model Response,Production and labour/Independent adjudication;Unimplemented projects must be reported `NOT_EXECUTED`,Can't replace it with a local certainty check..

### How to implement in a real host environment

1. A fictional curriculum vitae will be used in the example(Dynamic to `.docx` Or directly to the host. Agent)Enter to Enable `SKILL.md` The host. Agent,Separate Tests Quick,Research Offline and Network Configuration.
2. Let the host Agent Output 5 Copy Standard JSON Production to temporary directory.
3. First run a definitive doorbar:`python3 scripts/validate_artifacts.py --bundle-dir <tmp_dir>`.The product catalogue must be Skill Outside the warehouse.
4. Then we'll cross-reference the cases. `host_llm_behavioral_eval.behavioral_rubric` / `behavioral_pass_criteria` Check semantic behaviour by manual or independent model.
