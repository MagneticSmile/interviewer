# interviewer V0.4.0

## 项目定位

`interviewer` 是一个轻量化、证据驱动的 Agent Skill，面向自动驾驶端到端算法工程师招聘场景。项目在保留原有快速出题能力（**Quick 模式**）的基础上，提供结构化、可溯源的深度简历研究流程（**Research 模式**）。

核心分工：
- **LLM（宿主 Agent）**：负责语义画像、技术声明提炼、按需资料研究与深度追问设计。
- **Python 脚本**：负责确定性简历解析、Schema 与证据链校验、Knowledge V2 按需选择、报告渲染及仓库外安全写入（核心零第三方运行时依赖）。没有可信 OS 级隔离时，代码题参考答案默认不执行并标记未验证。
- **JSON Schema**：定义模块间严格数据契约，强制链路 `Resume Block → Project → Claim → Research Evidence → Interview Question`。

## 目录结构

```text
.
├── SKILL.md                         # 主 Skill 编排入口（Quick / Research 双模式）
├── prompt-template.md               # Quick 模式考题规范（向后兼容）
├── pyproject.toml                   # Python 版本、显式依赖与格式降级声明
├── scripts/
│   ├── extract_resume.py            # DOCX/DOC 溯源提取（Expat 安全防御 + 可恢复降级）
│   ├── safe_output.py               # 安全路径校验、防仓库写入与原子写文件
│   ├── validate_artifacts.py        # 5 份 Schema、跨文档证据、知识可信度与时间预算校验
│   ├── restricted_exec.py           # 无可信隔离后端时显式跳过代码执行
│   ├── render_report.py             # Research 产物确定性 Markdown 渲染器
│   └── select_knowledge.py          # 领域知识按需选择器（每次仅加载 1~3 个模块）
├── schemas/
│   ├── extraction.schema.json
│   ├── resume-profile.schema.json
│   ├── claim.schema.json
│   ├── research-evidence.schema.json
│   └── question.schema.json
├── references/                      # Research 模式按需加载的方法论文档（6 份）
├── knowledge/autonomous-driving/    # 12 个 L1 领域、8 个 L2 卡片与来源注册表
├── evals/                           # 合成研究案例、对抗/虚构用例与可重复评估运行器
├── tests/                           # 单元测试、安全测试、降级测试与 Schema 校验测试
└── .github/workflows/ci.yml         # Python 3.10 / 3.11 / 3.12 自动化 CI
```

## 安装方式

要求 **Python >= 3.10**，核心功能无需任何第三方运行时包：

```bash
git clone <your-repo-url> interviewer
```

按需显式安装可选依赖（严禁运行时自动装包）：

```bash
pip install -e ".[doc]"   # 旧版 .doc 的 olefile 降级解析后端
pip install -e ".[dev]"   # pytest 与 jsonschema（开发辅助）
```

## Skill 与脚本调用方式

### 1. Skill 调用

```text
# Quick 模式（默认，生成 面试考题-{姓名}-{岗位}.md）
/interviewer /path/to/candidate.docx

# Research 模式（10 步证据驱动研究，生成 面试研究报告-{姓名}-{岗位}.md）
/interviewer --mode research /path/to/candidate.docx
```

### 2. 常用确定性脚本命令

```bash
# 提取简历纯文本（向后兼容）或结构化 JSON（含稳定 block_id 与 XPath 溯源）
python3 scripts/extract_resume.py /path/to/resume.docx
python3 scripts/extract_resume.py /path/to/resume.docx --format json

# 校验 5 份 Research JSON 产物；代码执行请求在无可信隔离环境时会标记未验证
python3 scripts/validate_artifacts.py --bundle-dir evals/cases/synthetic_e2e_candidate --execute-coding-answer

# 渲染 Research 报告并安全写入仓库外目录
python3 scripts/render_report.py --bundle-dir evals/cases/synthetic_e2e_candidate --output-dir /tmp/reports

# 单独校验输出路径是否安全（自动拒绝写入 Skill 仓库与符号链接穿越）
python3 scripts/safe_output.py --output-dir /tmp/reports --candidate-name 林晓明 --role 端到端算法工程师 --mode quick --dry-run
```

## 文件格式支持与降级策略

- **`.pdf`**：由宿主 Agent 原生 Read 工具读取；`extract_resume.py` 明确提示不重复转换。
- **`.docx`**：基于 Python 标准库解析，使用 `xml.parsers.expat` 跨编码拦截 DTD/ENTITY（含 `word/styles.xml`），保留标题、段落、列表、表格、SDT 与文本框并分配稳定 `blk_XXXX` 编号。
- **`.doc`**：支持可恢复执行失败降级：`libreoffice/soffice`（独立临时 `UserInstallation` 配置 + POSIX 资源限制）→ `antiword` → `catdoc` → 预装可选包 `olefile`。如无任何后端，返回退出码 `3`（`DOC_PARSER_UNAVAILABLE`）；如高优先级后端执行失败，自动降级并记录 `DOC_BACKEND_FALLBACK` 告警。

## 隐私边界与公正性原则

| 处理层 | 运行位置 | 数据与隐私边界 |
| :--- | :--- | :--- |
| 本地脚本层（`scripts/*.py`） | 本机离线 | 零网络请求；候选人中间产物、Manifest 和报告禁止写入 Skill 仓库；安全写入拒绝覆盖并发目标。 |
| 宿主模型层（Host LLM） | 当前宿主 Agent 会话 | 简历正文会进入宿主模型上下文，受宿主平台隐私策略约束；如需更严格脱敏，请先脱敏后输入。 |
| 外部技术检索（可选） | 宿主联网工具 | **严禁发送任何 PII、候选人姓名或简历原句**，仅允许检索脱敏后的通用技术概念/论文/算法名；无联网能力时必须如实标为 `unverified_offline`。 |

- **证据边界**：外部技术资料仅用于构建追问角度，**绝不能证明候选人个人贡献**（Schema 强制 `cannot_prove_candidate_contribution: true`）。
- **公正与非决策**：严禁考察与岗位无关的个人属性；不自动输出录用或淘汰决策。

## 测试与评估运行方式

```bash
# 运行全部单元测试、安全测试、降级测试与 Schema/渲染测试（零第三方依赖）
python3 -m unittest discover -s tests -v

# 运行确定性评估套件（并查看尚未执行的宿主 LLM 行为评估状态）
python3 evals/run_evals.py
```

详见 [`evals/README.md`](evals/README.md)。

## 已知限制

- 不支持纯图片/扫描件简历 OCR（会触发 `EMPTY_CONTENT` 或 `VERY_SHORT_CONTENT` 告警）。
- 加密/带密码 Word 文档无法直接解析。
- 宿主 LLM 行为评估用例（虚构经历拒编、提示词注入对抗）已在 `evals/cases/` 提供可重复评估规范，但无法在无宿主 LLM 探针的纯本地/CI 环境中自动执行，需接入真实宿主模型后运行。
- 代码题参考答案与测试断言不是沙箱；本版本没有可信 OS 隔离后端，确定性评估不会执行这些代码，验证状态保持为未验证。
