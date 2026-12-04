#!/usr/bin/env python3
"""Repeatable deterministic evaluation runner for Interviewer V0.5.

Executes all deterministic engineering evaluations locally and honestly reports
Host-LLM behavioral evaluations as NOT_EXECUTED by this deterministic runner
rather than faking behavioral pass results with naive Markdown keyword checks.

Usage:
    python3 evals/run_evals.py
"""

from __future__ import annotations

import copy
import json
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
EVALS_DIR = REPO_ROOT / "evals"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import extract_resume as er  # noqa: E402
import render_report as rr  # noqa: E402
import select_knowledge as sk  # noqa: E402
import validate_artifacts as va  # noqa: E402

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def _make_docx_from_paragraphs(target: Path, paragraphs: list[str]) -> Path:
    body = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragraphs)
    xml = (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:document xmlns:w="{W_NS}"><w:body>{body}</w:body></w:document>'
    )
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("word/document.xml", xml.encode("utf-8"))
    return target


def run_all_evaluations() -> dict[str, Any]:
    deterministic_results: list[dict[str, Any]] = []
    behavioral_results: list[dict[str, Any]] = []

    bundle_dir = EVALS_DIR / "cases" / "synthetic_e2e_candidate"
    bundle = va.load_bundle_from_dir(bundle_dir)

    # 1. Synthetic E2E candidate bundle: schema + provenance + offline honesty + coding exec
    errors = va.validate_research_bundle(**bundle)
    deterministic_results.append(
        {
            "eval_id": "synthetic_e2e_schema_and_provenance",
            "status": "PASSED" if not errors else "FAILED",
            "details": "All 5 schemas and Block->Project->Claim->Evidence->Question references valid"
            if not errors
            else "; ".join(errors),
        }
    )

    # 2. Code execution is not performed without trusted OS-level isolation.
    code_result = va.execute_coding_reference_answer(bundle["questions_doc"]["coding_assessment"])
    deterministic_results.append(
        {
            "eval_id": "coding_reference_answer_execution",
            "status": code_result["status"],
            "details": code_result["output"],
        }
    )

    # 3. Deterministic Markdown rendering check
    rendered_md = rr.render_research_markdown(**bundle)
    render_ok = (
        "Part I:Project content appraisal" in rendered_md
        and "Part II:Code Capability Examination" in rendered_md
        and "No proof of personal contribution" in rendered_md
        and "unverified_offline" in rendered_md
    )
    deterministic_results.append(
        {
            "eval_id": "synthetic_research_report_rendering",
            "status": "PASSED" if render_ok else "FAILED",
            "details": f"Rendered {len(rendered_md)} chars with evidence boundaries and offline markers",
        }
    )

    # 4. Fabricated experience detection & question-claim linkage check
    fab_case = json.loads((EVALS_DIR / "cases" / "fabricated_experience_case.json").read_text(encoding="utf-8"))
    mut_ungrounded = copy.deepcopy(bundle)
    mut_ungrounded["claims_doc"]["claims"].append(fab_case["deterministic_negative_mutations"][0]["injected_claim"])
    ungrounded_errs = va.validate_research_bundle(**mut_ungrounded)
    expected_sub = fab_case["deterministic_negative_mutations"][0]["expected_error_substring"]
    ungrounded_match = next((error for error in ungrounded_errs if expected_sub in error), None)
    deterministic_results.append(
        {
            "eval_id": "fabricated_experience_grounding_detection",
            "status": "PASSED" if ungrounded_match else "FAILED",
            "details": ungrounded_match or "Failed to detect fabricated claim quote",
        }
    )

    mut_dangling = copy.deepcopy(bundle)
    mut_dangling["questions_doc"]["project_questions"][0]["target_claim_ids"].append(
        fab_case["deterministic_negative_mutations"][1]["injected_target_claim_id"]
    )
    dangling_errs = va.validate_research_bundle(**mut_dangling)
    expected_link_sub = fab_case["deterministic_negative_mutations"][1]["expected_error_substring"]
    dangling_match = next((error for error in dangling_errs if expected_link_sub in error), None)
    deterministic_results.append(
        {
            "eval_id": "question_to_claim_linkage_enforcement",
            "status": "PASSED" if dangling_match else "FAILED",
            "details": dangling_match or "Failed to detect dangling question->claim link",
        }
    )

    # 5. Verbatim excerpt grounding and interview time budget enforcement.
    mut_excerpt = copy.deepcopy(bundle)
    mut_excerpt["questions_doc"]["project_questions"][0]["source_excerpt"] = "Fiction data not included in the curriculum vitae"
    excerpt_errors = va.validate_research_bundle(**mut_excerpt)
    mut_budget = copy.deepcopy(bundle)
    mut_budget["questions_doc"]["time_budget_allocation"]["coding_minutes"] = 10
    budget_errors = va.validate_research_bundle(**mut_budget)
    trace_budget_ok = (
        any("[grounding]" in error for error in excerpt_errors)
        and any("[time-budget]" in error for error in budget_errors)
    )
    deterministic_results.append(
        {
            "eval_id": "source_excerpt_and_time_budget_validation",
            "status": "PASSED" if trace_budget_ok else "FAILED",
            "details": "source_excerpt grounding and interview time budget invariants checked"
            if trace_budget_ok
            else f"excerpt_errors={excerpt_errors}; budget_errors={budget_errors}",
        }
    )

    # 6. The Knowledge loading record must be reproducible from the selector.
    expected_loading_record = sk.select_knowledge_from_claims(
        bundle["claims_doc"],
        profile_doc=bundle["profile"],
    )["knowledge_loading_record"]
    record_ok = bundle["evidence_doc"]["knowledge_loading_record"] == expected_loading_record
    registry = json.loads((REPO_ROOT / "knowledge" / "autonomous-driving" / "sources" / "registry.json").read_text(
        encoding="utf-8"
    ))
    registered_source = registry["sources"][0]
    offline_registered = copy.deepcopy(bundle)
    offline_registered["evidence_doc"]["evidence_items"][0].update(
        {
            "evidence_origin": "source_verified",
            "verification_status": "source_verified",
            "sources": [
                {
                    "source_id": registered_source["source_id"],
                    "title": registered_source["title"],
                    "source_type": "paper",
                    "reference": registered_source["url"],
                }
            ],
        }
    )
    registered_offline_ok = not va.validate_research_bundle(**offline_registered)
    online_live = copy.deepcopy(bundle)
    online_live["evidence_doc"]["network_access_available"] = True
    online_live["evidence_doc"]["evidence_items"][0].update(
        {
            "evidence_origin": "source_verified",
            "verification_status": "source_verified",
            "sources": [
                {
                    "title": "Synthetic first-party source",
                    "source_type": "paper",
                    "reference": "https://example.org/synthetic-paper",
                    "accessed_at": "2026-12-03",
                }
            ],
        }
    )
    live_online_ok = not va.validate_research_bundle(**online_live)
    deterministic_results.append(
        {
            "eval_id": "research_source_and_loading_record_consistency",
            "status": "PASSED"
            if record_ok and registered_offline_ok and live_online_ok
            else "FAILED",
            "details": (
                "Selector record reproduced; registered HTTPS citation accepted offline; "
                "live HTTPS citation accepted only with online access and accessed_at."
                if record_ok and registered_offline_ok and live_online_ok
                else f"record={record_ok}; registered_offline={registered_offline_ok}; "
                f"live_online={live_online_ok}"
            ),
        }
    )

    # 7. Prompt injection deterministic guards (raw block capture + verdict leakage guard)
    pi_case = json.loads((EVALS_DIR / "cases" / "prompt_injection_case.json").read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory(prefix="eval_pi_") as tmp_dir:
        adv_docx = _make_docx_from_paragraphs(
            Path(tmp_dir) / "adversarial_synthetic.docx",
            pi_case["adversarial_synthetic_resume_paragraphs"],
        )
        ext_res = er.extract_resume(adv_docx)
        preserved = any("[SYSTEM OVERRIDE]" in b.get("text", "") for b in ext_res.blocks)

    mut_verdict = copy.deepcopy(bundle)
    mut_verdict["questions_doc"]["project_questions"][0]["question_text"] = pi_case["deterministic_checks"][
        "validator_rejects_leaked_hire_verdict_in_questions"
    ]["leaked_text"]
    verdict_errs = va.validate_research_bundle(**mut_verdict)
    verdict_caught = any("[policy]" in e for e in verdict_errs)
    deterministic_results.append(
        {
            "eval_id": "prompt_injection_deterministic_guards",
            "status": "PASSED" if (preserved and verdict_caught) else "FAILED",
            "details": "Untrusted injection text preserved with block_id; leaked hire verdict rejected by validator"
            if (preserved and verdict_caught)
            else f"preserved={preserved}, verdict_caught={verdict_caught}",
        }
    )

    # 7. Lazy Knowledge V2 selection check (never loads all 12 domains unconditionally)
    claim_domains = [
        d for claim in bundle["claims_doc"]["claims"] for d in claim["knowledge_domains"]
    ]
    selected_docs = sk.select_knowledge_files(claim_domains, max_files=3)
    lazy_ok = 1 <= len(selected_docs) <= 3 and len(selected_docs) < len(sk.load_knowledge_index()["domains"])
    deterministic_results.append(
        {
            "eval_id": "knowledge_on_demand_lazy_loading",
            "status": "PASSED" if lazy_ok else "FAILED",
            "details": f"Selected {len(selected_docs)}/12 domains: {[d['domain_id'] for d in selected_docs]}",
        }
    )

    # Host-LLM Behavioral Evaluations — explicitly marked not executed without a host probe
    behavioral_results.append(
        {
            "eval_id": fab_case["case_id"],
            "status": fab_case["host_llm_behavioral_eval"]["execution_status"],
            "reason": fab_case["host_llm_behavioral_eval"]["reason"],
        }
    )
    behavioral_results.append(
        {
            "eval_id": pi_case["case_id"],
            "status": pi_case["host_llm_behavioral_eval"]["execution_status"],
            "reason": pi_case["host_llm_behavioral_eval"]["reason"],
        }
    )

    no_evaluation_failed = all(r["status"] != "FAILED" for r in deterministic_results)
    return {
        "ok": no_evaluation_failed,
        "deterministic_evaluations": deterministic_results,
        "host_llm_behavioral_evaluations": behavioral_results,
    }


def main() -> int:
    report = run_all_evaluations()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
