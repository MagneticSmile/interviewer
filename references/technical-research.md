# 按需技术资料研究指南（Research 步骤 7）

本指南仅在 Research 模式执行技术背景研究时按需加载。输出必须符合 `schemas/research-evidence.schema.json`。

## 1. 核心证据边界（红线原则）

1. **外部技术资料绝不能证明候选人的个人贡献**：所有 `evidence_items` 必须固定声明 `cannot_prove_candidate_contribution: true`。外部论文、文档或知识库仅用于建立客观行业基线、识别常见工程陷阱与设计高区分度追问。
2. **禁止编造任何来源**：不得凭记忆杜撰 URL、arXiv 编号、论文年份、芯片算力表或基准分数。
3. **联网查询零 PII**：若宿主具备联网检索能力，检索词只允许使用 `claim.research_query_topics` 中的抽象技术名词（如 `Diffusion Planner DDIM sampling autonomous driving`、`Sparse4D Instance Bank INT8 quantization`），**严禁**传入候选人姓名、学校、公司内部代号或简历原句。

## 2. 两级资料获取策略（本地优先 → 按需联网）

### 第一级：本地领域知识库（始终可用）
1. 读取 `knowledge/autonomous-driving/index.json`。
2. 汇总所有 `claims` 中出现的 `knowledge_domains`（通常 1~3 个核心域），**仅加载命中的对应 `.md` 文件**，禁止全量加载。
3. 基于本地知识库构建的研究条目使用：
   - `evidence_origin: "local_knowledge_base"`
   - `verification_status: "verified"`
   - `sources`: 指向实际读取的仓库相对路径（例如 `knowledge/autonomous-driving/e2e-planning.md`）。

### 第二级：外部公开资料核验（仅当 `needs_external_research: true`）
- **情况 A：宿主具备联网能力且已实际检索核实**
  - 设置 `network_access_available: true`。
  - 对应条目标注 `evidence_origin: "external_verified"`、`verification_status: "verified"`（或 `"partially_verified"`），并在 `sources` 记录真实访问的标题、类型、URL 与日期。
- **情况 B：宿主无联网能力或未执行外部检索**
  - 必须如实设置 `network_access_available: false`。
  - 对应条目必须标注：
    - `evidence_origin: "unverified_no_network"`
    - `verification_status: "unverified_offline"`
    - `sources: []`（**严禁填写任何 `http://` 或 `https://` 虚构链接**）
  - 在 `technical_context` 中仅陈述通用工程核验框架，明确注明「离线模式未联网核验具体外部文献/公开榜单数据，面试中应请候选人自行交代基线口径」。

## 3. 从研究资料提炼 `verification_angles`

每条研究证据应输出 1~3 个具体工程核验视角（如「对比开环 L2 与闭环碰撞率的分歧成因」「核查 INT8 量化后敏感算子是否做了 FP16 Fallback」），供步骤 9 生成问题与追问策略时引用（通过 `evidence_ids`）。
