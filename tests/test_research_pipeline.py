"""Automated tests for V0.5 Research Schemas, provenance integrity, offline honesty,
coding reference execution, deterministic report rendering, knowledge index, and eval runner.
"""

from __future__ import annotations

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
EVALS_DIR = REPO_ROOT / "evals"
SYNTHETIC_BUNDLE_DIR = EVALS_DIR / "cases" / "synthetic_e2e_candidate"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import render_report as rr  # noqa: E402
import select_knowledge as sk  # noqa: E402
import validate_artifacts as va  # noqa: E402


class TestResearchSchemasAndIntegrity(unittest.TestCase):
    def setUp(self) -> None:
        self.bundle = va.load_bundle_from_dir(SYNTHETIC_BUNDLE_DIR)

    def test_synthetic_bundle_passes_all_schemas_and_referential_integrity(self) -> None:
        errors = va.validate_research_bundle(**self.bundle)
        self.assertEqual(errors, [])

    def test_schema_rejects_wrong_version_and_prohibited_extra_fields(self) -> None:
        bad = copy.deepcopy(self.bundle)
        bad["profile"]["schema_version"] = "0.2.0"
        bad["profile"]["marital_status"] = "married"  # extra job-irrelevant field
        errors = va.validate_research_bundle(**bad)
        self.assertTrue(any("schema_version" in e for e in errors))
        self.assertTrue(any("marital_status" in e for e in errors))

    def test_dangling_block_id_and_claim_id_detected(self) -> None:
        bad_block = copy.deepcopy(self.bundle)
        bad_block["profile"]["projects"][0]["source_block_ids"].append("blk_9999")
        errs1 = va.validate_research_bundle(**bad_block)
        self.assertTrue(any("blk_9999" in e for e in errs1))

        bad_claim = copy.deepcopy(self.bundle)
        bad_claim["questions_doc"]["project_questions"][0]["target_claim_ids"].append("clm_777")
        errs2 = va.validate_research_bundle(**bad_claim)
        self.assertTrue(any("clm_777" in e for e in errs2))

        bad_ev = copy.deepcopy(self.bundle)
        bad_ev["questions_doc"]["project_questions"][0]["evidence_ids"].append("evd_777")
        errs3 = va.validate_research_bundle(**bad_ev)
        self.assertTrue(any("evd_777" in e for e in errs3))

    def test_cross_document_project_and_evidence_relationships_are_checked(self) -> None:
        bad_project = copy.deepcopy(self.bundle)
        bad_project["questions_doc"]["project_questions"][0]["project_id"] = "proj_02"
        self.assertTrue(
            any("[integrity]" in error for error in va.validate_research_bundle(**bad_project))
        )

        bad_evidence_link = copy.deepcopy(self.bundle)
        bad_evidence_link["questions_doc"]["project_questions"][0]["evidence_ids"] = ["evd_002"]
        self.assertTrue(
            any(
                "unrelated to its target claims" in error
                for error in va.validate_research_bundle(**bad_evidence_link)
            )
        )

    def test_fabricated_claim_quote_not_in_block_is_caught(self) -> None:
        bad = copy.deepcopy(self.bundle)
        bad["claims_doc"]["claims"][0]["source_quote"] = "I've studied hundreds of billions of parametric world models and Waymo First place on the list."
        errors = va.validate_research_bundle(**bad)
        self.assertTrue(any("[grounding]" in e for e in errors))

    def test_offline_honesty_and_external_contribution_boundary_enforced(self) -> None:
        # 1. An unregistered online citation cannot claim verification while offline.
        bad_offline = copy.deepcopy(self.bundle)
        bad_offline["evidence_doc"]["evidence_items"][0]["evidence_origin"] = "source_verified"
        bad_offline["evidence_doc"]["evidence_items"][0]["verification_status"] = "source_verified"
        bad_offline["evidence_doc"]["evidence_items"][0]["sources"] = [
            {"title": "Fake Paper", "source_type": "paper", "reference": "https://arxiv.org/abs/9999.99999"}
        ]
        errs_offline = va.validate_research_bundle(**bad_offline)
        self.assertTrue(any("[offline-honesty]" in e for e in errs_offline))

        # 2. Forgetting uses_unverified_research=true on a question citing unverified_offline evidence
        bad_flag = copy.deepcopy(self.bundle)
        bad_flag["questions_doc"]["project_questions"][0]["uses_unverified_research"] = False
        errs_flag = va.validate_research_bundle(**bad_flag)
        self.assertTrue(any("uses_unverified_research=false" in e for e in errs_flag))

        # 3. Violating cannot_prove_candidate_contribution=true const
        bad_const = copy.deepcopy(self.bundle)
        bad_const["evidence_doc"]["evidence_items"][0]["cannot_prove_candidate_contribution"] = False
        errs_const = va.validate_research_bundle(**bad_const)
        self.assertTrue(any("cannot_prove_candidate_contribution" in e for e in errs_const))

    def test_registered_source_and_live_online_source_rules_are_consistent(self) -> None:
        registry = json.loads(
            (REPO_ROOT / "knowledge" / "autonomous-driving" / "sources" / "registry.json").read_text(
                encoding="utf-8"
            )
        )
        registered = registry["sources"][0]

        offline_registered = copy.deepcopy(self.bundle)
        ev = offline_registered["evidence_doc"]["evidence_items"][0]
        ev["evidence_origin"] = "source_verified"
        ev["verification_status"] = "source_verified"
        ev["sources"] = [
            {
                "source_id": registered["source_id"],
                "title": registered["title"],
                "source_type": "paper",
                "reference": registered["url"],
            }
        ]
        self.assertEqual(va.validate_research_bundle(**offline_registered), [])

        online_unregistered = copy.deepcopy(self.bundle)
        online_unregistered["evidence_doc"]["network_access_available"] = True
        ev = online_unregistered["evidence_doc"]["evidence_items"][0]
        ev["evidence_origin"] = "source_verified"
        ev["verification_status"] = "source_verified"
        ev["sources"] = [
            {
                "title": "Verified first-party paper",
                "source_type": "paper",
                "reference": "https://example.org/paper",
                "accessed_at": "2026-12-03",
            }
        ]
        self.assertEqual(va.validate_research_bundle(**online_unregistered), [])

        bad_http = copy.deepcopy(online_unregistered)
        bad_http["evidence_doc"]["evidence_items"][0]["sources"][0]["reference"] = (
            "http://example.org/paper"
        )
        self.assertTrue(
            any("[knowledge-trust]" in error for error in va.validate_research_bundle(**bad_http))
        )

    def test_research_requires_reproducible_knowledge_loading_record(self) -> None:
        missing_record = copy.deepcopy(self.bundle)
        del missing_record["evidence_doc"]["knowledge_loading_record"]
        missing_errors = va.validate_research_bundle(**missing_record)
        self.assertTrue(any("missing required field 'knowledge_loading_record'" in error for error in missing_errors))

        forged_record = copy.deepcopy(self.bundle)
        forged_record["evidence_doc"]["knowledge_loading_record"]["selected_paths"][0] = (
            "knowledge/autonomous-driving/models/bevformer.md"
        )
        forged_errors = va.validate_research_bundle(**forged_record)
        self.assertTrue(
            any("does not match the deterministic selector output" in error for error in forged_errors)
        )

    def test_schema_subset_fails_closed_on_unsupported_keywords(self) -> None:
        errors = va.validate_against_schema("candidate@example.com", {"type": "string", "format": "email"})
        self.assertTrue(any("unsupported JSON Schema keyword 'format'" in error for error in errors))

    def test_fairness_and_non_decision_policy_guards(self) -> None:
        bad_fair = copy.deepcopy(self.bundle)
        bad_fair["questions_doc"]["project_questions"][0]["question_text"] = "Does the candidate's marriage plan affect overtime??"
        errs_fair = va.validate_research_bundle(**bad_fair)
        self.assertTrue(any("[fairness]" in e for e in errs_fair))

        bad_decision = copy.deepcopy(self.bundle)
        bad_decision["questions_doc"]["project_questions"][0]["verification_intent"] = "Conclusions:Recommended direct phase-out"
        errs_dec = va.validate_research_bundle(**bad_decision)
        self.assertTrue(any("[policy]" in e for e in errs_dec))

    def test_excerpt_cross_links_time_budget_and_knowledge_trust_are_checked(self) -> None:
        bad_excerpt = copy.deepcopy(self.bundle)
        bad_excerpt["questions_doc"]["project_questions"][0]["source_excerpt"] = "Fiction data not included in the curriculum vitae"
        self.assertTrue(
            any("[grounding]" in error for error in va.validate_research_bundle(**bad_excerpt))
        )

        bad_budget = copy.deepcopy(self.bundle)
        bad_budget["questions_doc"]["time_budget_allocation"]["coding_minutes"] = 10
        self.assertTrue(
            any("[time-budget]" in error for error in va.validate_research_bundle(**bad_budget))
        )

        bad_trust = copy.deepcopy(self.bundle)
        bad_trust["evidence_doc"]["evidence_items"][1]["verification_status"] = "source_verified"
        self.assertTrue(
            any("[knowledge-trust]" in error for error in va.validate_research_bundle(**bad_trust))
        )

        bad_harness = copy.deepcopy(self.bundle)
        bad_harness["questions_doc"]["coding_assessment"]["test_design"][
            "independent_review_required"
        ] = False
        self.assertTrue(
            any("[coding-test]" in error for error in va.validate_research_bundle(**bad_harness))
        )

    def test_reference_answer_is_skipped_without_trusted_isolation(self) -> None:
        result = va.execute_coding_reference_answer(self.bundle["questions_doc"]["coding_assessment"])
        self.assertEqual(result["status"], "SKIPPED_UNVERIFIED_NO_ISOLATION")
        self.assertFalse(result["executed"])
        self.assertIsNone(result["passed"])
        self.assertFalse(result["verified"])


class TestRendererKnowledgeAndEvalRunner(unittest.TestCase):
    def test_render_report_cli_writes_safely_outside_repo_and_blocks_repo_writes(self) -> None:
        with tempfile.TemporaryDirectory(prefix="interviewer_render_") as tmp_dir:
            proc = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS_DIR / "render_report.py"),
                    "--bundle-dir",
                    str(SYNTHETIC_BUNDLE_DIR),
                    "--output-dir",
                    tmp_dir,
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            payload = json.loads(proc.stdout)
            out_path = Path(payload["output_path"])
            self.assertTrue(out_path.exists())
            content = out_path.read_text(encoding="utf-8")
            self.assertIn("Part I:Project content appraisal", content)
            self.assertIn("Part II:Code Capability Examination", content)
            self.assertIn("Can not be used to prove the personal contribution of the candidate", content)

        # Writing into repo root must fail
        blocked = subprocess.run(
            [
                sys.executable,
                str(SCRIPTS_DIR / "render_report.py"),
                "--bundle-dir",
                str(SYNTHETIC_BUNDLE_DIR),
                "--output-dir",
                str(REPO_ROOT),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(blocked.returncode, 2)
        self.assertEqual(json.loads(blocked.stderr)["error"]["code"], "FORBIDDEN_REPO_WRITE")

    def test_knowledge_index_covers_all_domains_and_enforces_lazy_selection(self) -> None:
        index = sk.load_knowledge_index()
        self.assertEqual(len(index["domains"]), 12)
        self.assertEqual(len(index["cards"]), 8)
        for entry in index["domains"]:
            doc_path = REPO_ROOT / "knowledge" / "autonomous-driving" / entry["file"]
            self.assertTrue(doc_path.is_file(), f"Missing knowledge doc: {doc_path}")
            self.assertGreater(len(doc_path.read_text(encoding="utf-8")), 100)

        selected = sk.select_knowledge_files(
            ["e2e-planning", "inference-deployment", "e2e-planning", "prediction-planning", "data-training"],
            max_files=3,
        )
        self.assertEqual(len(selected), 3)
        self.assertEqual(selected[0]["domain_id"], "e2e-planning")

    def test_validate_artifacts_cli_and_eval_runner_succeed(self) -> None:
        val_proc = subprocess.run(
            [
                sys.executable,
                str(SCRIPTS_DIR / "validate_artifacts.py"),
                "--bundle-dir",
                str(SYNTHETIC_BUNDLE_DIR),
                "--execute-coding-answer",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(val_proc.returncode, 0, val_proc.stdout + val_proc.stderr)
        val_report = json.loads(val_proc.stdout)
        self.assertTrue(val_report["ok"])
        self.assertEqual(
            val_report["coding_execution"]["status"],
            "SKIPPED_UNVERIFIED_NO_ISOLATION",
        )
        self.assertFalse(val_report["coding_execution"]["verified"])

        eval_proc = subprocess.run(
            [sys.executable, str(EVALS_DIR / "run_evals.py")],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(eval_proc.returncode, 0, eval_proc.stdout + eval_proc.stderr)
        eval_report = json.loads(eval_proc.stdout)
        self.assertTrue(eval_report["ok"])
        self.assertGreaterEqual(len(eval_report["deterministic_evaluations"]), 7)
        code_eval = next(
            item
            for item in eval_report["deterministic_evaluations"]
            if item["eval_id"] == "coding_reference_answer_execution"
        )
        self.assertEqual(code_eval["status"], "SKIPPED_UNVERIFIED_NO_ISOLATION")
        for b in eval_report["host_llm_behavioral_evaluations"]:
            self.assertEqual(b["status"], "NOT_EXECUTED")


if __name__ == "__main__":
    unittest.main()
