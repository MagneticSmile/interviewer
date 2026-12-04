# Technical statement extraction,Guidelines for individual contributions and issues to be validated(Research Steps 4–6)

This guide is only available Research Modalities implementation steps 4–6 Load as required.The output must match `schemas/claim.schema.json`(`schema_version: "0.5.0"`).

## 1. What's a verifiable technical statement?(Claim)

The technical statement is that the candidate is in the curriculum vitae**Structure design,Core algorithm,Engineering indicators of achievement,Individual duties or deployments**Specific statements made.
Every declaration must:
- Distribution of Unique `claim_id`(`clm_001`, `clm_002`, ...),And bind. `project_id` with `source_block_ids`.
- **Block to be bound by**:`source_block_ids` It has to be a project. `project.source_block_ids` Subsets,Do not miss the curriculum vitae item.
- Settings `claim_origin: "candidate_self_report"`,Define its nature as**Self-presentation of candidates**Not verified facts.
- Organisation `importance`(`high` / `medium` / `low`),For next steps `select_knowledge.py` Calculating Knowledge Load Priority.
- Extract `source_quote`:**It has to be matched. `source_block_ids` Word-to-word sequences in the original text**(Validation script will be checked. `source_quote` and `reported_metrics` Whether the values in are actually in the reference box,It's forbidden to rewrite.,Estimates or fabrications).

## 2. Individual contribution clarity rating(`contribution_clarity`)

| Level | Criteria for determination | Interview validation focus |
| :--- | :--- | :--- |
| `clear_individual` | Clearly define individual design,Encoding or responsible for a specific submodule and key changes | Deep-deep design trade-offs,Failed to try and border details |
| `mixed_team` | Use「Participation」「Together.」「Team Achievement」or corporate system indicators | Dismantling the boundaries and actual codes of personal interfaces with up and down teammates That's right. |
| `ambiguous` | Use macro verbs(「Lead the whole chain.」「Full Restructure」)But there are no concrete points. | Ask for specifics. PR/Modules,Chile Bug Checking and independent decision-making points |
| `unstated` | List system architecture or end result only,No personal roles. | First, to confirm the actual responsibilities of candidates in the project |

## 3. Audit of indicators of achievement(`reported_metrics`)

Dismantling each quantitative result 4 Fields:
- `metric_name`:Name of indicator(Like Clock Collision Rate,PDMS,MPI,mAP,Orin-X FP16 Delay).
- `value`:Recording Values in Original(Like `-37%`,`88.2`,`18ms`),**Values must be able to match `source_block_ids` Found in Original**.
- `baseline_stated`:Has the curriculum vitae been submitted to the comparative baseline(Unspecify as `false`).
- `evaluation_setting`:Assessment of environment and calibre(Open/Non-reactive hypocritical/Interactive closed circle/Real sector/Hardware precision;Not specified「The profile does not indicate the calibration.」).

## 4. Identification of issues to be verified Knowledge V2 Field Description

- List for each declaration 1~3 Article `verification_targets`.
- Mark only those directly related to the declaration `knowledge_domains`(Strictly limited to `knowledge/autonomous-driving/index.json` Yes. 12 individual L1 Inner Field:`e2e-planning`,`bev-transformer`,`prediction-planning`,`data-training`,`experiment-ablation`,`open-closed-loop-eval`,`inference-deployment`,`python-pytorch-coding`,`training-systems`,`learning-objectives`,`imitation-learning`,`generative-planning`).
- Only when there is a specific external paper/Open benchmarks/When hardware constraints require objective engineering background,Will `needs_external_research` Set as `true`,And `research_query_topics` in**A completely dissensitized abstract technical theme.**(The name of the candidate is strictly forbidden.,Company name or original curriculum vitae sentence).
