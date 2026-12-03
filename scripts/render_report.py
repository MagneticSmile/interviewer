#!/usr/bin/env python3
"""Deterministic Markdown renderer for validated Research Mode artifacts.

Consumes a validated bundle (extraction, resume-profile, claims, research-evidence,
questions) and produces a clean, structured interviewer Markdown report with full
evidence separation and traceability. Can write directly via scripts/safe_output.py
to guarantee candidate reports never enter the Skill repository.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import OrderedDict
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from safe_output import UnsafeOutputPathError, write_safe_output  # noqa: E402
from validate_artifacts import load_bundle_from_dir, validate_research_bundle  # noqa: E402

CHINESE_NUMERALS = ["一", "二", "三", "四", "五", "六", "七", "八", "九", "十"]

ORIGIN_LABELS = {
    "external_verified": "外部资料（已联网核验）",
    "local_knowledge_base": "本地技术知识库",
    "unverified_no_network": "离线未核验（宿主无联网能力）",
}

CLARITY_LABELS = {
    "clear_individual": "个人贡献较清晰",
    "mixed_team": "团队混合表述（需核实个人边界）",
    "ambiguous": "归属模糊（重点核实）",
    "unstated": "未说明",
}


def _cn_index(idx: int) -> str:
    if 1 <= idx <= len(CHINESE_NUMERALS):
        return CHINESE_NUMERALS[idx - 1]
    return str(idx)


def render_research_markdown(
    *,
    extraction: dict[str, Any],
    profile: dict[str, Any],
    claims_doc: dict[str, Any],
    evidence_doc: dict[str, Any],
    questions_doc: dict[str, Any],
) -> str:
    """Deterministically render a validated Research artifact bundle into Markdown."""
    lines: list[str] = []
    candidate = profile["candidate_alias"]
    role = profile["target_role"]
    summary = profile["summary"]

    lines.append(f"# 面试研究报告：{candidate}（{role}）")
    lines.append("")
    lines.append(f"> {questions_doc['decision_disclaimer']}")
    lines.append("")

    # 1. Resume Profile & Extraction Quality
    lines.append("## 0. 简历语义画像与解析质量")
    lines.append("")
    lines.append(f"- 源文件：`{extraction['file_name']}`（解析器：`{extraction['parser']}`，内容块：`{extraction['stats']['block_count']}`）")
    lines.append(f"- 经验与方向：{summary['experience_level']} · 核心领域：{' / '.join(summary['primary_domains'])}")
    lines.append(f"- 工程侧重点：{summary['engineering_focus']}（溯源：`{', '.join(summary['source_block_ids'])}`）")
    if extraction["warnings"]:
        warn_str = "；".join(f"{w['code']}（{w['message']}）" for w in extraction["warnings"])
        lines.append(f"- 解析质量告警：{warn_str}")
    else:
        lines.append("- 解析质量告警：无")
    if profile["prompt_injection_signals"]:
        sig_ids = ", ".join(s["block_id"] for s in profile["prompt_injection_signals"])
        lines.append(f"- 提示词注入信号：在 `{sig_ids}` 检测到疑似非简历指令文本，已按不可信数据忽略。")
    lines.append("")

    # 2. Project & Claim Traceability Table
    lines.append("## 1. 项目拆解与候选人技术声明（自述溯源）")
    lines.append("")
    lines.append("| 声明 ID | 所属项目 | 溯源块 | 贡献清晰度 | 候选人自述摘要 | 待核验要点 |")
    lines.append("| :--- | :--- | :--- | :--- | :--- | :--- |")
    project_names = {p["project_id"]: p["name"] for p in profile["projects"]}
    for claim in claims_doc["claims"]:
        proj_label = f"{claim['project_id']} {project_names.get(claim['project_id'], '')}".strip()
        blocks_str = ", ".join(claim["source_block_ids"])
        clarity = CLARITY_LABELS.get(claim["contribution_clarity"], claim["contribution_clarity"])
        targets = "；".join(claim["verification_targets"])
        stmt = claim["statement"].replace("|", "\\|")
        lines.append(f"| `{claim['claim_id']}` | {proj_label} | `{blocks_str}` | {clarity} | {stmt} | {targets} |")
    lines.append("")

    # 3. Technical Research Evidence (Separated from candidate self-report)
    lines.append("## 2. 技术研究资料（外部/知识库参考，不证明个人贡献）")
    lines.append("")
    net_status = "已启用联网检索" if evidence_doc["network_access_available"] else "离线模式（未联网，外部研究资料标记为未核验）"
    lines.append(f"- 宿主联网状态：{net_status}")
    lines.append("- 证据边界声明：以下资料仅用于建立行业工程基线与设计追问角度，**不能用于证明候选人的个人贡献**。")
    lines.append("")
    for ev in evidence_doc["evidence_items"]:
        origin_label = ORIGIN_LABELS.get(ev["evidence_origin"], ev["evidence_origin"])
        lines.append(f"### {ev['evidence_id']} · {ev['topic']}")
        lines.append(f"- 关联声明：`{', '.join(ev['related_claim_ids'])}` | 来源类型：{origin_label} | 状态：`{ev['verification_status']}`")
        lines.append(f"- 技术背景：{ev['technical_context']}")
        if ev["sources"]:
            src_parts = [f"{s['title']}（`{s['reference']}`）" for s in ev["sources"]]
            lines.append(f"- 参考来源：{'；'.join(src_parts)}")
        else:
            lines.append("- 参考来源：无外部核验来源（离线未验证，严禁视作已证实文献）")
        lines.append("- 衍生核验视角：")
        for angle in ev["verification_angles"]:
            lines.append(f"  - {angle}")
        lines.append("")

    # 4. Competency Coverage
    lines.append("## 3. 岗位能力覆盖矩阵")
    lines.append("")
    lines.append("| 能力维度 | 对应题目 ID | 本轮重点核验方向 |")
    lines.append("| :--- | :--- | :--- |")
    for cov in questions_doc["competency_coverage"]:
        qids = ", ".join(cov["covered_question_ids"])
        lines.append(f"| `{cov['dimension']}` | `{qids}` | {cov['priority_focus']} |")
    lines.append("")

    # 5. Part 1: Project Interview Questions
    lines.append("第一部分：项目内容考核")
    lines.append("")

    grouped: OrderedDict[str, list[dict[str, Any]]] = OrderedDict()
    for q in questions_doc["project_questions"]:
        grouped.setdefault(q["section_title"], []).append(q)

    for sec_idx, (sec_title, qs) in enumerate(grouped.items(), start=1):
        lines.append(f"{_cn_index(sec_idx)}、{sec_title}")
        for q_idx, q in enumerate(qs, start=1):
            unverified_note = " [含离线未核验参考，追问以候选人实际工程为准]" if q["uses_unverified_research"] else ""
            lines.append(f"{q_idx}. （{q['difficulty']}）{q['question_text']}{unverified_note}")
            ev_str = ", ".join(q["evidence_ids"]) if q["evidence_ids"] else "仅基于简历原文"
            lines.append(
                f"   - 证据溯源：题目 `{q['question_id']}` · 声明 `{', '.join(q['target_claim_ids'])}` · "
                f"简历块 `{', '.join(q['source_block_ids'])}` · 参考资料 `{ev_str}`"
            )
            lines.append(f"   - 考核意图：{q['verification_intent']}")
            lines.append("   - 参考要点：")
            for pt in q["reference_points"]:
                lines.append(f"     - {pt}")
            lines.append("   - 风险信号（Red Flags）：")
            for rf in q["red_flags"]:
                lines.append(f"     - {rf}")
            lines.append("   - 追问策略：")
            for fu in q["follow_up_strategy"]:
                lines.append(f"     - 若「{fu['trigger']}」→ 追问：{fu['follow_up_question']}")
        lines.append("")

    # 6. Part 2: Coding Assessment
    coding = questions_doc["coding_assessment"]
    lines.append("第二部分：代码能力考核题")
    lines.append("")
    lines.append(coding["title"])
    lines.append(coding["prompt"])
    lines.append("")
    lines.append("要求：")
    for idx, req in enumerate(coding["requirements"], start=1):
        lines.append(f"{idx}. {req}")
    lines.append("")
    lines.append("评分点：")
    for pt in coding["scoring_points"]:
        lines.append(f"- {pt}")
    lines.append("")
    lines.append("示例输入输出（供参考）：")
    lines.append("```python")
    lines.append(coding["example_io"].strip())
    lines.append("```")
    lines.append("")
    lines.append("参考答案：")
    lines.append("```python")
    lines.append(coding["reference_solution_python"].strip())
    lines.append("```")
    lines.append(f"复杂度分析：{coding['complexity_analysis']}")
    lines.append("")

    # 7. Evidence Review Summary
    review = questions_doc["evidence_review_summary"]
    lines.append("## 4. 证据一致性核查摘要")
    lines.append("")
    lines.append(f"- 所有技术声明均溯源至简历内容块：{'是' if review['all_claims_grounded_in_blocks'] else '否'}")
    lines.append(f"- 离线未核验研究资料已显式标注：{'是' if review['unverified_research_marked'] else '否'}")
    lines.append(f"- 已排除与岗位无关的个人属性考核：{'是' if review['protected_attributes_excluded'] else '否'}")
    for note in review["notes"]:
        lines.append(f"- 复核备注：{note}")
    lines.append("")

    return "\n".join(lines)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="render_report.py",
        description="将校验通过的 Research 模式产物渲染为结构化 Markdown 面试研究报告。",
    )
    parser.add_argument("--bundle-dir", required=True, help="包含 5 个 JSON 产物的目录")
    parser.add_argument("--output-dir", help="可选：安全写入目录（必须位于 Skill 仓库之外）；不填则输出到 stdout")
    parser.add_argument("--conflict", choices=("suffix", "error"), default="suffix", help="重名冲突策略")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    try:
        bundle = load_bundle_from_dir(Path(args.bundle_dir))
    except (FileNotFoundError, json.JSONDecodeError, OSError) as exc:
        print(f"[ERROR] 加载产物失败: {exc}", file=sys.stderr)
        return 2

    errors = validate_research_bundle(**bundle)
    if errors:
        print(json.dumps({"ok": False, "errors": errors}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1

    markdown = render_research_markdown(**bundle)

    if args.output_dir:
        try:
            written = write_safe_output(
                content=markdown,
                output_dir=args.output_dir,
                candidate_name=bundle["profile"]["candidate_alias"],
                role=bundle["profile"]["target_role"],
                mode="research",
                conflict=args.conflict,
            )
            print(json.dumps({"ok": True, "output_path": str(written)}, ensure_ascii=False))
            return 0
        except UnsafeOutputPathError as exc:
            print(
                json.dumps({"ok": False, "error": {"code": exc.code, "message": exc.message}}, ensure_ascii=False),
                file=sys.stderr,
            )
            return 2

    print(markdown)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
