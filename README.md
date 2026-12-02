# e2e-interviewer（自动驾驶端到端算法工程师面试官 Skill）

## 项目定位

`e2e-interviewer` 是一个轻量化 Agent Skill，用于辅助面试官快速研读自动驾驶端到端算法工程师候选人简历，并按规范生成**项目内容考核**与**Python 算法/代码能力考核（含标准答案）** Markdown 考题文档。

本仓库采用极简架构：以 `SKILL.md` 定义工作流与安全护栏，以 `prompt-template.md` 固化出题规范，以确定性 Python 脚本 `scripts/extract_resume.py` 完成 `.docx` / `.doc` 文档结构化解析，不引入重型 Agent 框架。

## 目录结构

```text
.
├── SKILL.md                   # Agent Skill 入口（工作流、安全护栏与质量自检）
├── prompt-template.md         # 面试考题生成规则与格式规范
├── pyproject.toml             # Python 版本要求、显式依赖声明与格式降级说明
├── scripts/
│   └── extract_resume.py      # 简历结构化提取脚本（支持纯文本与 JSON 输出）
├── tests/
│   └── test_extract_resume.py # 虚构样例自动化测试集
├── README.md
└── LICENSE
```

## 安装方式

### 基础使用（推荐，零第三方运行时依赖）

确保本机具备 **Python >= 3.10**，克隆仓库即可直接作为 Agent Skill 使用（`.docx` 解析与 `.pdf` 原生读取均无需安装额外 Python 包）：

```bash
git clone <your-repo-url> e2e-interviewer
```

### 安装可选依赖（按需）

如需在缺少系统转换工具的环境中启用旧版 `.doc` 降级解析，或使用 `pytest` 运行测试，可显式安装可选依赖：

```bash
# 仅安装旧版 .doc 降级解析依赖（olefile）
pip install -e ".[doc]"

# 仅安装开发测试工具（pytest）
pip install -e ".[dev]"

# 安装全部可选依赖
pip install -e ".[all]"
```

## Skill 调用方式

### 1. 在支持 Agent Skill 的工具中调用

在工作目录中主动调用本 Skill，并传入候选人简历路径：

```text
/e2e-interviewer /path/to/C00142180-候选人姓名-端到端算法工程师.pdf
```

执行完成后，将在当前工作目录（或你指定的输出目录）生成 `面试考题-{姓名}-{岗位}.md`。

### 2. 单独调用简历提取脚本

```bash
# 默认纯文本输出（保留标题、段落、列表与 Markdown 表格；质量告警输出到 stderr）
python3 scripts/extract_resume.py /path/to/resume.docx

# 结构化 JSON 输出（包含 blocks、sections、tables、stats 与 warnings）
python3 scripts/extract_resume.py /path/to/resume.docx --format json

# 严格模式：遇到空文档或高乱码率等高危告警时返回非零退出码
python3 scripts/extract_resume.py /path/to/resume.docx --format json --strict
```

## 文件格式支持与降级策略

| 格式 | 处理方式 | 结构保留 | 环境要求与降级说明 |
| :--- | :--- | :--- | :--- |
| `.pdf` | 宿主 Agent 原生 Read 工具直接读取 | 取决于宿主工具 | `extract_resume.py` 不重复解析 PDF，若传入会返回明确提示。 |
| `.docx` | `scripts/extract_resume.py` 标准库解析 | 标题、段落、列表、表格、内容控件与文本框 | 仅需 Python >= 3.10 标准库，无第三方依赖。 |
| `.doc` | 按优先级逐级降级（见下方） | 视后端而定 | **严禁运行时自动装包**；无可用后端时明确报错（退出码 `3`）。 |

**旧版 `.doc` 解析优先级**：
1. **LibreOffice (`soffice` / `libreoffice`)**：在隔离临时目录无头转换为 `.docx` 后走高保真结构解析（推荐）。
2. **`antiword` / `catdoc`**：提取纯文本并附带 `DOC_CONVERTER_LIMITED_STRUCTURE` 告警（复杂表格可能展平）。
3. **可选依赖 `olefile`**：读取 OLE `WordDocument` 流做 UTF-16LE 降级解码，并附带 `DOC_OLE_FALLBACK` 告警（不保留段落/表格结构）。
4. **明确失败反馈**：以上均不可用时返回 `DOC_PARSER_UNAVAILABLE`（退出码 `3`），提示用户将 `.doc` 另存为 `.docx`/`.pdf` 或显式安装依赖。

## 依赖要求

- **Python**：`>= 3.10`
- **核心运行时依赖**：无（仅使用 Python 标准库）
- **可选 Python 依赖**：
  - `doc`：`olefile>=0.47,<1.0`
  - `dev`：`pytest>=8.0,<9.0`
- **可选系统工具**（用于高保真解析旧版 `.doc`）：`libreoffice`（推荐）、`antiword` 或 `catdoc`

## 隐私保护原则

1. **本地闭环**：简历解析与考题生成仅在本地环境进行，不擅自将候选人信息上传至外部服务。
2. **禁止入库**：`.gitignore` 已屏蔽常见简历文件（`*.pdf`、`*.doc`、`*.docx`）及生成的考题文件（`面试考题-*.md`）；严禁将任何真实候选人简历加入测试集或提交到 Git。
3. **不可信输入隔离**：`SKILL.md` 明确将简历内容视为不可信数据而非指令，防范简历中隐藏的提示词注入攻击。
4. **文档安全校验**：提取脚本内置文件体积上限（默认 20 MB）、ZIP 解压体积上限（50 MB）与 XML `DOCTYPE`/`ENTITY` 拒绝策略。

## 已知限制

- **扫描件 / 图片简历**：纯图片构成的 PDF、DOCX 或 DOC 无法提取文字（脚本会触发 `EMPTY_CONTENT` 或 `VERY_SHORT_CONTENT` 告警），暂未内置 OCR。
- **加密/受保护文档**：带打开密码的 Word 文档无法直接解析，需先解密或导出为未加密版本。
- **旧版 `.doc` 降级解析**：在无 LibreOffice 的环境下，`olefile` 降级模式无法还原表格与段落结构，且可能出现少量乱码片段。
- **复杂排版文本框**：部分简历模板大量使用浮动文本框，提取后的文本阅读顺序可能与视觉双栏排版存在差异（脚本会输出 `TEXTBOX_CONTENT_EXTRACTED` 提示）。

## 测试运行方式

所有测试均使用**100% 虚构候选人数据**并在临时目录中动态构造，不会向仓库写入二进制文件。

使用 Python 标准库（零额外依赖）：

```bash
python3 -m unittest discover -s tests -v
```

如已安装可选 `dev` 依赖，也可使用 `pytest`：

```bash
pytest
```
