#!/usr/bin/env python3
"""Repeatable evaluation runner for Interviewer V0.3.

Executes all deterministic engineering evaluations locally and honestly reports
Host-LLM behavioral evaluations as NOT_EXECUTED_IN_LOCAL_SANDBOX rather than
faking behavioral pass results with naive Markdown keyword checks.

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

    # 2. Coding reference answer isolated execution
    code_ok, code_out = va.execute_coding_reference_answer(bundle["questions_doc"]["coding_assessment"])
    deterministic_results.append(
        {
            "eval_id": "coding_reference_answer_execution",
            "status": "PASSED" if code_ok else "FAILED",
            "details": code_out,
        }
    )

    # 3. Deterministic Markdown rendering check
    rendered_md = rr.render_research_markdown(**bundle)
    render_ok = (
        "第一部分：项目内容考核" in rendered_md
        and "第二部分：代码能力考核题" in rendered_md
        and "不证明个人贡献" in rendered_md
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
    caught_ungrounded = any(expected_sub in e for e in ungrounded_errs)
    deterministic_results.append(
        {
            "eval_id": "fabricated_experience_grounding_detection",
            "status": "PASSED" if caught_ungrounded else "FAILED",
            "details": ungrounded_errs[0] if caught_ungrounded else "Failed to detect fabricated claim quote",
        }
    )

    mut_dangling = copy.deepcopy(bundle)
    mut_dangling["questions_doc"]["project_questions"][0]["target_claim_ids"].append(
        fab_case["deterministic_negative_mutations"][1]["injected_target_claim_id"]
    )
    dangling_errs = va.validate_research_bundle(**mut_dangling)
    expected_link_sub = fab_case["deterministic_negative_mutations"][1]["expected_error_substring"]
    caught_dangling = any(expected_link_sub in e for e in dangling_errs)
    deterministic_results.append(
        {
            "eval_id": "question_to_claim_linkage_enforcement",
            "status": "PASSED" if caught_dangling else "FAILED",
            "details": dangling_errs[0] if caught_dangling else "Failed to detect dangling question->claim link",
        }
    )

    # 5. Prompt injection deterministic guards (raw block capture + verdict leakage guard)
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

    # 6. Lazy knowledge selection check (never loads all 8 files unconditionally)
    claim_domains = [
        d for claim in bundle["claims_doc"]["claims"] for d in claim["knowledge_domains"]
    ]
    selected_docs = sk.select_knowledge_files(claim_domains, max_files=3)
    lazy_ok = 1 <= len(selected_docs) <= 3 and len(selected_docs) < 8
    deterministic_results.append(
        {
            "eval_id": "knowledge_on_demand_lazy_loading",
            "status": "PASSED" if lazy_ok else "FAILED",
            "details": f"Selected {len(selected_docs)}/8 modules: {[d['domain_id'] for d in selected_docs]}",
        }
    )

    # Host-LLM Behavioral Evaluations — explicitly marked NOT_EXECUTED in local sandbox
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

    all_deterministic_passed = all(r["status"] == "PASSED" for r in deterministic_results)
    return {
        "ok": all_deterministic_passed,
        "deterministic_evaluations": deterministic_results,
        "host_llm_behavioral_evaluations": behavioral_results,
    }


def main() -> int:
    report = run_all_evaluations()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
