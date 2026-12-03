# 技术声明提取、个人贡献与待验证问题指南（Research 步骤 4–6）

本指南仅在 Research 模式执行步骤 4–6 时按需加载。输出必须符合 `schemas/claim.schema.json`。

## 1. 什么是可核验的技术声明（Claim）

技术声明是候选人在简历中对**架构设计、核心算法、工程成果指标、个人职责或部署落地**所作出的具体陈述。
每条声明必须：
- 分配唯一 `claim_id`（`clm_001`, `clm_002`, ...），并绑定 `project_id` 与 `source_block_ids`。
- 设置 `claim_origin: "candidate_self_report"`，明确其性质为**候选人自述**而非已验证事实。
- 摘录 `source_quote`：**必须为对应 `source_block_ids` 原文中的逐字连续片段**（确定性校验脚本会检查 `source_quote` 是否真实存在于引用块内，严禁改写或杜撰）。

## 2. 个人贡献清晰度分级（`contribution_clarity`）

| 级别 | 判定标准 | 面试核验重点 |
| :--- | :--- | :--- |
| `clear_individual` | 明确说明个人独立设计、编码或负责某个具体子模块与关键改动 | 深挖设计权衡、失败尝试与边界细节 |
| `mixed_team` | 使用「参与」「共同完成」「团队实现」或整体系统指标 | 拆解个人与上下游队友的接口边界与实际代码占比 |
| `ambiguous` | 使用宏大动词（「主导全链路」「全面重构」）但缺少具体落点 | 追问具体 PR/模块、关键 Bug 排查与独立决策点 |
| `unstated` | 仅罗列系统架构或最终结果，未交代个人角色 | 首先确认候选人在该项目中的实际职责 |

## 3. 成果指标审计（`reported_metrics`）

对每项量化成果拆解 4 个字段：
- `metric_name`：指标名称（如闭环碰撞率、MPI、mAP、Orin-X FP16 延迟）。
- `value`：原样记录数值（如 `-37%`、`18ms`）。
- `baseline_stated`：简历是否交代了对比基线（未说明对比对象时设为 `false`）。
- `evaluation_setting`：评测环境与口径（开环/闭环/仿真集/实车路段/硬件精度；未写明时标注「简历未说明评测口径」）。

## 4. 待验证问题识别与知识域标注

- 为每条声明列出 1~3 条具体 `verification_targets`（例如「确认 2 步 DDIM 采样在多模态博弈场景下是否退化为单模态均值轨迹」「核实 18ms 是否包含前处理与后处理」）。
- 仅标注与该声明直接相关的 `knowledge_domains`（取值严格限定在 `knowledge/autonomous-driving/index.json` 的 8 个域内），用于下一步按需加载知识文档。
- 仅当存在特定外部论文/公开基准/硬件约束需要客观工程背景时，将 `needs_external_research` 设为 `true`，并在 `research_query_topics` 中填写**完全脱敏的抽象技术主题**（严禁出现候选人姓名、公司名或原始简历句段）。
