# 按需技术资料研究指南（Research 步骤 7 · Knowledge V2）

本指南仅在 Research 模式执行技术背景研究时按需加载。输出必须符合 `schemas/research-evidence.schema.json`（`schema_version: "0.5.0"`）。

## 1. 核心可信度红线

1. **严格区分 `local_reference` 与 `source_verified`**：
   - 读取本仓库 `knowledge/autonomous-driving/` 下的 L1 领域文档或 L2 模型/基准卡片，只能产出 `evidence_origin: "local_reference"` 且 `verification_status: "local_reference_only"`。
   - **严禁**因为读了本地 `.md` 文档就把技术事实标为 `source_verified`。
   - 只有引用了 `knowledge/autonomous-driving/sources/registry.json` 中具备 `verified_date` 且 URL 精确匹配的一手来源（或当前会话真实联网检索并核验的一手出处）时，才可使用 `evidence_origin: "source_verified"`。
2. **外部技术资料绝不能证明候选人的个人贡献**：所有 `evidence_items` 必须固定声明 `cannot_prove_candidate_contribution: true`。
3. **禁止编造任何来源**：不得凭记忆杜撰 URL、arXiv 编号、论文年份或基准分数。
4. **联网查询零 PII**：若宿主具备联网检索能力，检索词只允许使用 `claim.research_query_topics` 中的抽象技术名词，严禁传入候选人姓名、学校、公司内部代号或简历原句。

## 2. 强制按需知识加载流程（禁止全量读取）

1. 完成 `claims.json` 与 `resume-profile.json` 后，**必须**调用确定性选择器：
   ```bash
   python3 "<skill_dir>/scripts/select_knowledge.py" \
     --claims-file "<tmp_bundle_dir>/claims.json" \
     --profile-file "<tmp_bundle_dir>/resume-profile.json" \
     --output-manifest "<tmp_bundle_dir>/knowledge-manifest.json"
   ```
   - 选择器会根据命中频率、声明重要度、待核验缺口与目标岗位相关性，在默认预算（`max_l1=3, max_l2=3, max_total=5, max_chars=18000`，可通过 CLI 参数覆盖）内返回应加载的 L1 与 L2 文件清单。
2. **仅读取**选择器返回的 `selected_l1` 与 `selected_l2` 文件，并将加载摘要写入 `research-evidence.json` 的 `knowledge_loading_record` 字段。

## 3. 四类来源状态的准确标注规范

| 场景 | `evidence_origin` | `verification_status` | `sources` 要求 |
| :--- | :--- | :--- | :--- |
| 仅参考本地 L1/L2 知识库 | `local_reference` | `local_reference_only` | 指向真实存在的仓库相对路径（`source_type: "local_knowledge_base"`） |
| 引用 `sources/registry.json` 中已核验登记来源（离线或在线） | `source_verified` | `source_verified` 或 `partially_verified` | 必须填写匹配登记记录的 `source_id`、规范标题及 HTTPS URL |
| 本次联网核验了尚未登记的一手来源 | `source_verified` | `source_verified` 或 `partially_verified` | 仅在线模式可用；需 HTTPS URL 与 `accessed_at` 日期。不得冒用已有 `source_id` |
| 需外部查证但宿主离线且来源未登记 | `unverified_no_network` | `unverified_offline` | `sources: []`；不得用未登记 URL 暗示已核验 |

`network_access_available` 记录当前宿主是否能够联网；它不抹去注册表中此前已核验的来源。在线模式不代表所有来源自动核验，离线模式也不得把未登记资料标为已核验。`local_reference` 只能引用实际存在的 Knowledge 文件，不能混入外部 URL。

## 4. 提炼 `verification_angles`

每条研究证据应输出 1~3 个具体工程核验视角（如「区分 NAVSIM 非反应式伪仿真与 CARLA/实车交互闭环的评测边界」「辨析 PETR 3D 位置编码与 BEVFormer 稠密 BEV 采样的架构及部署差异」），供步骤 9 生成高区分度问题与追问策略时引用。
