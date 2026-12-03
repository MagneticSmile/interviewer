#!/usr/bin/env python3
"""Deterministic Markdown renderer for validated Research Mode artifacts (Interviewer V0.5).

Consumes a validated bundle (extraction, resume-profile, claims, research-evidence,
questions) and produces a clean, structured interviewer Markdown report with:
- 30/45/60/90 minute interview time budget allocation
- Strict `local_reference` vs `source_verified` vs `unverified_no_network` labeling
- Per-question verbatim `source_excerpt`, `acceptable_alternatives`, conditional follow-ups,
  and `estimated_minutes`
- Multi-category coding assessment with explicit test-harness independence status
- Safe writing via scripts/safe_output.py outside the Skill repository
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
    "source_verified": "一手外部资料（已核验出处）",
    "local_reference": "本地知识参考（local_reference，非外部已核验）",
    "unverified_no_network": "离线未核验（宿主无联网能力）",
    # Backward display fallbacks
    "external_verified": "外部资料（已联网核验）",
    "local_knowledge_base": "本地知识参考（local_reference）",
}

STATUS_LABELS = {
    "source_verified": "source_verified（已核验一手来源）",
    "local_reference_only": "local_reference_only（仅本地参考，不等同外部核验）",
    "partially_verified": "partially_verified（部分核验）",
    "unverified_offline": "unverified_offline（离线未核验）",
}

CLARITY_LABELS = {
    "clear_individual": "个人贡献较清晰",
    "mixed_team": "团队混合表述（需核实个人边界）",
    "ambiguous": "归属模糊（重点核实）",
    "unstated": "未说明",
}

CODING_CATEGORY_LABELS = {
    "tensor_ops": "张量操作与广播（tensor_ops）",
    "numerical_stability": "数值稳定性（numerical_stability）",
    "geometry_math": "3D 几何与坐标计算（geometry_math）",
    "training_debugging": "训练调试与排障（training_debugging）",
    "algorithms_dp_greedy": "算法基础：DP / 贪心（algorithms_dp_greedy）",
    "system_data_pipeline": "数据流水线与系统工程（system_data_pipeline）",
}

HARNESS_ORIGIN_LABELS = {
    "independent_verifier": "独立测试设计（independent_verifier）",
    "curated_benchmark": "审核题库基准（curated_benchmark）",
    "same_model_generated": "同模型自生成断言（需独立复核，不单独证明答案正确）",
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
    """Deterministically render a validated V0.5 Research artifact bundle into Markdown."""
    lines: list[str] = []
    candidate = profile["candidate_alias"]
    role = profile["target_role"]
    summary = profile["summary"]
    duration = questions_doc["interview_duration_minutes"]
    alloc = questions_doc["time_budget_allocation"]

    lines.append(f"# 面试研究报告：{candidate}（{role} · {duration} 分钟方案）")
    lines.append("")
    lines.append(f"> {questions_doc['decision_disclaimer']}")
    lines.append("")

    # 0. Resume Profile & Time Budget
    lines.append("## 0. 简历语义画像、解析质量与时间预算")
    lines.append("")
    lines.append(
        f"- 源文件：`{extraction['file_name']}`（解析器：`{extraction['parser']}`，内容块：`{extraction['stats']['block_count']}`）"
    )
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
    lines.append(f"### 面试时间预算分配（总计 {alloc['total_minutes']} 分钟）")
    lines.append("")
    lines.append("| 环节 | 预算时长 | 说明 |")
    lines.append("| :--- | :--- | :--- |")
    lines.append(f"| 开场与背景对齐 | {alloc['intro_minutes']} 分钟 | 快速核对核心项目角色边界 |")
    lines.append(f"| 项目与技术深挖 | {alloc['project_qa_minutes']} 分钟 | 覆盖以下高优先级核验问题 |")
    lines.append(f"| 代码能力考核 | {alloc['coding_minutes']} 分钟 | 现场编程 + 边界用例与复杂度追问 |")
    lines.append(f"| 候选人提问与收尾 | {alloc['candidate_qa_minutes']} 分钟 | 双向沟通与岗位预期对齐 |")
    lines.append("")

    # 1. Project & Claim Traceability Table
    lines.append("## 1. 项目拆解与候选人技术声明（自述溯源）")
    lines.append("")
    lines.append("| 声明 ID | 所属项目 | 溯源块 | 重要度 | 贡献清晰度 | 候选人自述摘要 | 待核验要点 |")
    lines.append("| :--- | :--- | :--- | :--- | :--- | :--- | :--- |")
    project_names = {p["project_id"]: p["name"] for p in profile["projects"]}
    for claim in claims_doc["claims"]:
        proj_label = f"{claim['project_id']} {project_names.get(claim['project_id'], '')}".strip()
        blocks_str = ", ".join(claim["source_block_ids"])
        importance = claim.get("importance", "medium")
        clarity = CLARITY_LABELS.get(claim["contribution_clarity"], claim["contribution_clarity"])
        targets = "；".join(claim["verification_targets"])
        stmt = claim["statement"].replace("|", "\\|")
        lines.append(
            f"| `{claim['claim_id']}` | {proj_label} | `{blocks_str}` | `{importance}` | {clarity} | {stmt} | {targets} |"
        )
    lines.append("")

    # 2. Technical Research Evidence (Strict local_reference vs source_verified separation)
    lines.append("## 2. 技术研究资料（区分 `source_verified` 与 `local_reference`，不证明个人贡献）")
    lines.append("")
    net_status = "已启用联网检索" if evidence_doc["network_access_available"] else "离线模式（未联网，需外部核验的条目均标为未核验）"
    lines.append(f"- 宿主联网状态：{net_status}")
    loading_rec = evidence_doc.get("knowledge_loading_record")
    if loading_rec:
        loaded_str = ", ".join(f"`{p}`" for p in loading_rec.get("selected_paths", []))
        lines.append(
            f"- 知识按需加载记录：通过 `{loading_rec['selector']}`（模式：`{loading_rec['selection_mode']}`，"
            f"预算上限 `{loading_rec['budget_max_total']}` 文件）加载 {len(loading_rec.get('selected_paths', []))} 份本地参考：{loaded_str}"
        )
    lines.append(
        "- 可信度边界声明：读取本地知识库仅属 `local_reference`，绝不自动等同于 `source_verified`；"
        "所有外部/本地技术资料仅提供行业基线，**不能用于证明候选人的个人贡献**。"
    )
    lines.append("")
    for ev in evidence_doc["evidence_items"]:
        origin_label = ORIGIN_LABELS.get(ev["evidence_origin"], ev["evidence_origin"])
        status_label = STATUS_LABELS.get(ev["verification_status"], ev["verification_status"])
        lines.append(f"### {ev['evidence_id']} · {ev['topic']}")
        lines.append(
            f"- 关联声明：`{', '.join(ev['related_claim_ids'])}` | 来源类型：{origin_label} | 核验状态：{status_label}"
        )
        lines.append(f"- 技术背景：{ev['technical_context']}")
        if ev["sources"]:
            src_parts = []
            for s in ev["sources"]:
                sid_prefix = f"[{s['source_id']}] " if s.get("source_id") else ""
                src_parts.append(f"{sid_prefix}{s['title']}（`{s['reference']}`）")
            lines.append(f"- 参考来源：{'；'.join(src_parts)}")
        else:
            lines.append("- 参考来源：无外部核验来源（离线未验证，严禁视作已证实文献）")
        lines.append("- 衍生核验视角：")
        for angle in ev["verification_angles"]:
            lines.append(f"  - {angle}")
        lines.append("")

    # 3. Competency Coverage
    lines.append("## 3. 岗位能力覆盖矩阵")
    lines.append("")
    lines.append("| 能力维度 | 对应题目 ID | 本轮重点核验方向 |")
    lines.append("| :--- | :--- | :--- |")
    for cov in questions_doc["competency_coverage"]:
        qids = ", ".join(cov["covered_question_ids"])
        lines.append(f"| `{cov['dimension']}` | `{qids}` | {cov['priority_focus']} |")
    lines.append("")

    # 4. Part 1: Project Interview Questions
    lines.append("第一部分：项目内容考核")
    lines.append("")

    grouped: OrderedDict[str, list[dict[str, Any]]] = OrderedDict()
    for q in questions_doc["project_questions"]:
        grouped.setdefault(q["section_title"], []).append(q)

    for sec_idx, (sec_title, qs) in enumerate(grouped.items(), start=1):
        lines.append(f"{_cn_index(sec_idx)}、{sec_title}")
        for q_idx, q in enumerate(qs, start=1):
            unverified_note = " [含离线未核验参考，追问以候选人实际工程为准]" if q["uses_unverified_research"] else ""
            lines.append(
                f"{q_idx}. （{q['difficulty']} · 预计 {q['estimated_minutes']} 分钟）{q['question_text']}{unverified_note}"
            )
            ev_str = ", ".join(q["evidence_ids"]) if q["evidence_ids"] else "仅基于简历原文"
            lines.append(
                f"   - 证据溯源：题目 `{q['question_id']}` · 声明 `{', '.join(q['target_claim_ids'])}` · "
                f"简历块 `{', '.join(q['source_block_ids'])}` · 参考资料 `{ev_str}`"
            )
            lines.append(f"   - 原文依据：「{q['source_excerpt']}」")
            lines.append(f"   - 技术考察目标：{q['verification_intent']}")
            lines.append("   - 参考要点：")
            for pt in q["reference_points"]:
                lines.append(f"     - {pt}")
            lines.append("   - 可接受的替代技术解释：")
            for alt in q["acceptable_alternatives"]:
                lines.append(f"     - {alt}")
            lines.append("   - 风险信号（Red Flags）：")
            for rf in q["red_flags"]:
                lines.append(f"     - {rf}")
            lines.append("   - 条件追问策略：")
            for fu in q["follow_up_strategy"]:
                lines.append(f"     - 若「{fu['trigger']}」→ 追问：{fu['follow_up_question']}")
        lines.append("")

    # 5. Part 2: Coding Assessment
    coding = questions_doc["coding_assessment"]
    cat_label = CODING_CATEGORY_LABELS.get(coding["coding_category"], coding["coding_category"])
    test_design = coding["test_design"]
    harness_label = HARNESS_ORIGIN_LABELS.get(test_design["harness_origin"], test_design["harness_origin"])

    lines.append("第二部分：代码能力考核题")
    lines.append("")
    lines.append(f"{coding['title']}（预计 {coding['estimated_minutes']} 分钟 · 题型：{cat_label}）")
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
    lines.append("测试设计与独立性说明：")
    lines.append(f"- 测试来源：{harness_label}")
    lines.append(f"- 参考答案验证状态：{test_design['verification_status']}")
    lines.append(
        f"- 需人工/独立复核：{'是（同模型自生成断言不单独证明参考答案正确）' if test_design['independent_review_required'] else '否'}"
    )
    if test_design["verification_status"] == "SKIPPED_UNVERIFIED_NO_ISOLATION":
        lines.append("- 代码未执行：当前环境不提供可信 OS 级隔离，参考答案与测试断言均未验证。")
    for tc in test_design["test_cases_summary"]:
        lines.append(f"- 测试覆盖：{tc}")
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

    # 6. Evidence Review Summary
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
        description="将校验通过的 V0.5 Research 模式产物渲染为结构化 Markdown 面试研究报告。",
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
