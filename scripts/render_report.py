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

CHINESE_NUMERALS = ["One.", "Two.", "III", "Four.", "Five.", "Six.", "VII", "VIII", "Nine.", "Ten."]

ORIGIN_LABELS = {
    "source_verified": "Firsthand external information(Verifyed)",
    "local_reference": "Local knowledge reference(local_reference,Non-external verified)",
    "unverified_no_network": "Offline unverified(Hosts are not connected)",
    # Backward display fallbacks
    "external_verified": "External information(Networked validation)",
    "local_knowledge_base": "Local knowledge reference(local_reference)",
}

STATUS_LABELS = {
    "source_verified": "source_verified(Checked source)",
    "local_reference_only": "local_reference_only(Local reference only,Not equal to external verification)",
    "partially_verified": "partially_verified(Partial verification)",
    "unverified_offline": "unverified_offline(Offline unverified)",
}

CLARITY_LABELS = {
    "clear_individual": "Personal contributions are clearer",
    "mixed_team": "Group Mixed Presentation(Individual boundaries to be verified)",
    "ambiguous": "Fuzzy attribution(Focus verification)",
    "unstated": "Not specified",
}

CODING_CATEGORY_LABELS = {
    "tensor_ops": "Block Operations and Broadcast(tensor_ops)",
    "numerical_stability": "Numerical stability(numerical_stability)",
    "geometry_math": "3D Geometric and Coordinate Calculation(geometry_math)",
    "training_debugging": "Training debugging and debilitation(training_debugging)",
    "algorithms_dp_greedy": "Algorithm Basis:DP / Greedy.(algorithms_dp_greedy)",
    "system_data_pipeline": "Data flow lines and systems engineering(system_data_pipeline)",
}

HARNESS_ORIGIN_LABELS = {
    "independent_verifier": "Independent test design(independent_verifier)",
    "curated_benchmark": "Review library benchmark(curated_benchmark)",
    "same_model_generated": "Same model self-generated assertion(Subject to independent review,Not to prove the answer alone.)",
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

    lines.append(f"# Interview studies:{candidate}({role} · {duration} Minute Scheme)")
    lines.append("")
    lines.append(f"> {questions_doc['decision_disclaimer']}")
    lines.append("")

    # 0. Resume Profile & Time Budget
    lines.append("## 0. Semantic portrait of curriculum vitae,Analysis of quality and time budget")
    lines.append("")
    lines.append(
        f"- Source File:`{extraction['file_name']}`(Parser:`{extraction['parser']}`,Content Blocks:`{extraction['stats']['block_count']}`)"
    )
    lines.append(f"- Experience and direction:{summary['experience_level']} · Core areas:{' / '.join(summary['primary_domains'])}")
    lines.append(f"- Project focus:{summary['engineering_focus']}(Trace:`{', '.join(summary['source_block_ids'])}`)")
    if extraction["warnings"]:
        warn_str = ";".join(f"{w['code']}({w['message']})" for w in extraction["warnings"])
        lines.append(f"- Parsing quality alerts:{warn_str}")
    else:
        lines.append("- Parsing quality alerts:None")
    if profile["prompt_injection_signals"]:
        sig_ids = ", ".join(s["block_id"] for s in profile["prompt_injection_signals"])
        lines.append(f"- Injection of a hint:Yes. `{sig_ids}` Suspected non-curricular command text detected,Ignored with unreliable data.")
    lines.append("")
    lines.append(f"### Budget allocation for interview time(Total {alloc['total_minutes']} min)")
    lines.append("")
    lines.append("| Link | Budget period | Annotations |")
    lines.append("| :--- | :--- | :--- |")
    lines.append(f"| Start and Background Alignment | {alloc['intro_minutes']} min | Quick check core project role boundaries |")
    lines.append(f"| Project and technical digging | {alloc['project_qa_minutes']} min | Covers the following high priority verification issues |")
    lines.append(f"| Code competency assessment | {alloc['coding_minutes']} min | Field programming + Border use and complexity |")
    lines.append(f"| Questions by candidates and closing | {alloc['candidate_qa_minutes']} min | Two-way communication and alignment of job expectations |")
    lines.append("")

    # 1. Project & Claim Traceability Table
    lines.append("## 1. Project dismantling and technical statements of candidates(Self-Retroactive)")
    lines.append("")
    lines.append("| Statement ID | Items covered | Trace Block | Importance | Contribution Clarity | Summaries of candidates | Points to be verified |")
    lines.append("| :--- | :--- | :--- | :--- | :--- | :--- | :--- |")
    project_names = {p["project_id"]: p["name"] for p in profile["projects"]}
    for claim in claims_doc["claims"]:
        proj_label = f"{claim['project_id']} {project_names.get(claim['project_id'], '')}".strip()
        blocks_str = ", ".join(claim["source_block_ids"])
        importance = claim.get("importance", "medium")
        clarity = CLARITY_LABELS.get(claim["contribution_clarity"], claim["contribution_clarity"])
        targets = ";".join(claim["verification_targets"])
        stmt = claim["statement"].replace("|", "\\|")
        lines.append(
            f"| `{claim['claim_id']}` | {proj_label} | `{blocks_str}` | `{importance}` | {clarity} | {stmt} | {targets} |"
        )
    lines.append("")

    # 2. Technical Research Evidence (Strict local_reference vs source_verified separation)
    lines.append("## 2. Technical research information(Distinction `source_verified` with `local_reference`,No proof of personal contribution)")
    lines.append("")
    net_status = "Network search enabled" if evidence_doc["network_access_available"] else "Offline Mode(Not connected,Items subject to external verification are marked as unapproved)"
    lines.append(f"- Host networking status:{net_status}")
    loading_rec = evidence_doc.get("knowledge_loading_record")
    if loading_rec:
        loaded_str = ", ".join(f"`{p}`" for p in loading_rec.get("selected_paths", []))
        lines.append(
            f"- Knowledge loads as required:Pass. `{loading_rec['selector']}`(Mode:`{loading_rec['selection_mode']}`,"
            f"Budget ceiling `{loading_rec['budget_max_total']}` Documentation)Load {len(loading_rec.get('selected_paths', []))} Local Reference:{loaded_str}"
        )
    lines.append(
        "- Credibility boundary statement:Read local knowledge base only `local_reference`,There's no automatic equivalent. `source_verified`;"
        "All Externals/Local technology information provides industry baselines only,**Can not be used to prove the personal contribution of the candidate**."
    )
    lines.append("")
    for ev in evidence_doc["evidence_items"]:
        origin_label = ORIGIN_LABELS.get(ev["evidence_origin"], ev["evidence_origin"])
        status_label = STATUS_LABELS.get(ev["verification_status"], ev["verification_status"])
        lines.append(f"### {ev['evidence_id']} · {ev['topic']}")
        lines.append(
            f"- Associated declaration:`{', '.join(ev['related_claim_ids'])}` | Source type:{origin_label} | Verify Status:{status_label}"
        )
        lines.append(f"- Technical background:{ev['technical_context']}")
        if ev["sources"]:
            src_parts = []
            for s in ev["sources"]:
                sid_prefix = f"[{s['source_id']}] " if s.get("source_id") else ""
                src_parts.append(f"{sid_prefix}{s['title']}(`{s['reference']}`)")
            lines.append(f"- References:{';'.join(src_parts)}")
        else:
            lines.append("- References:No external verification source(Offline unverified,It's forbidden to consider it a proven document.)")
        lines.append("- Derivative verification perspective:")
        for angle in ev["verification_angles"]:
            lines.append(f"  - {angle}")
        lines.append("")

    # 3. Competency Coverage
    lines.append("## 3. A matrix of job competencies")
    lines.append("")
    lines.append("| Capability dimension | Corresponding title ID | Focus Direction for current round |")
    lines.append("| :--- | :--- | :--- |")
    for cov in questions_doc["competency_coverage"]:
        qids = ", ".join(cov["covered_question_ids"])
        lines.append(f"| `{cov['dimension']}` | `{qids}` | {cov['priority_focus']} |")
    lines.append("")

    # 4. Part 1: Project Interview Questions
    lines.append("Part I:Project content appraisal")
    lines.append("")

    grouped: OrderedDict[str, list[dict[str, Any]]] = OrderedDict()
    for q in questions_doc["project_questions"]:
        grouped.setdefault(q["section_title"], []).append(q)

    for sec_idx, (sec_title, qs) in enumerate(grouped.items(), start=1):
        lines.append(f"{_cn_index(sec_idx)},{sec_title}")
        for q_idx, q in enumerate(qs, start=1):
            unverified_note = " [Offline unverified reference,Question based on the actual work of the candidate]" if q["uses_unverified_research"] else ""
            lines.append(
                f"{q_idx}. ({q['difficulty']} · Projected {q['estimated_minutes']} min){q['question_text']}{unverified_note}"
            )
            ev_str = ", ".join(q["evidence_ids"]) if q["evidence_ids"] else "Based on the original curriculum vitae only"
            lines.append(
                f"   - Trace of evidence:Title `{q['question_id']}` · Statement `{', '.join(q['target_claim_ids'])}` · "
                f"Curricula vitae `{', '.join(q['source_block_ids'])}` · References `{ev_str}`"
            )
            lines.append(f"   - Original sources:「{q['source_excerpt']}」")
            lines.append(f"   - Technical mission objectives:{q['verification_intent']}")
            lines.append("   - Points for reference:")
            for pt in q["reference_points"]:
                lines.append(f"     - {pt}")
            lines.append("   - Acceptable alternative technology interpretation:")
            for alt in q["acceptable_alternatives"]:
                lines.append(f"     - {alt}")
            lines.append("   - Risk signal(Red Flags):")
            for rf in q["red_flags"]:
                lines.append(f"     - {rf}")
            lines.append("   - Conditional questioning strategy:")
            for fu in q["follow_up_strategy"]:
                lines.append(f"     - If「{fu['trigger']}」→ Question:{fu['follow_up_question']}")
        lines.append("")

    # 5. Part 2: Coding Assessment
    coding = questions_doc["coding_assessment"]
    cat_label = CODING_CATEGORY_LABELS.get(coding["coding_category"], coding["coding_category"])
    test_design = coding["test_design"]
    harness_label = HARNESS_ORIGIN_LABELS.get(test_design["harness_origin"], test_design["harness_origin"])

    lines.append("Part II:Code Capability Examination")
    lines.append("")
    lines.append(f"{coding['title']}(Projected {coding['estimated_minutes']} min · Theme:{cat_label})")
    lines.append(coding["prompt"])
    lines.append("")
    lines.append("Request:")
    for idx, req in enumerate(coding["requirements"], start=1):
        lines.append(f"{idx}. {req}")
    lines.append("")
    lines.append("Score:")
    for pt in coding["scoring_points"]:
        lines.append(f"- {pt}")
    lines.append("")
    lines.append("Statement of test design and independence:")
    lines.append(f"- Test Source:{harness_label}")
    lines.append(f"- Reference answer validation status:{test_design['verification_status']}")
    lines.append(
        f"- Manual/Independent review:{'Yes.(The self-generated assertion of the same model does not alone justify the reference answer)' if test_design['independent_review_required'] else 'Yes'}"
    )
    if test_design["verification_status"] == "SKIPPED_UNVERIFIED_NO_ISOLATION":
        lines.append("- Code not executed:Current environment does not provide credibility OS Class isolation,Neither the reference answer nor the test assertion were verified..")
    for tc in test_design["test_cases_summary"]:
        lines.append(f"- Test Overwrite:{tc}")
    lines.append("")
    lines.append("Example Input Output(For information):")
    lines.append("```python")
    lines.append(coding["example_io"].strip())
    lines.append("```")
    lines.append("")
    lines.append("References:")
    lines.append("```python")
    lines.append(coding["reference_solution_python"].strip())
    lines.append("```")
    lines.append(f"Complexity analysis:{coding['complexity_analysis']}")
    lines.append("")

    # 6. Evidence Review Summary
    review = questions_doc["evidence_review_summary"]
    lines.append("## 4. Summary of evidence consistency verification")
    lines.append("")
    lines.append(f"- All technical statements are traced back to curriculum vitae Blocks:{'Yes.' if review['all_claims_grounded_in_blocks'] else 'Yes'}")
    lines.append(f"- Offline unverified research data visible:{'Yes.' if review['unverified_research_marked'] else 'Yes'}")
    lines.append(f"- Personal attributes unrelated to the post have been excluded:{'Yes.' if review['protected_attributes_excluded'] else 'Yes'}")
    for note in review["notes"]:
        lines.append(f"- Review of notes:{note}")
    lines.append("")

    return "\n".join(lines)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="render_report.py",
        description="Validation V0.5 Research Mode production is structured Markdown Interview studies.",
    )
    parser.add_argument("--bundle-dir", required=True, help="Organisation 5 individual JSON The catalogue of the product.")
    parser.add_argument("--output-dir", help="Optional:Clear Writing Directory(It has to be in Skill Outside the warehouse);If not filled, output to stdout")
    parser.add_argument("--conflict", choices=("suffix", "error"), default="suffix", help="Renamed Conflict Strategy")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    try:
        bundle = load_bundle_from_dir(Path(args.bundle_dir))
    except (FileNotFoundError, json.JSONDecodeError, OSError) as exc:
        print(f"[ERROR] Failed to load product: {exc}", file=sys.stderr)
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
