"""Unit tests for Knowledge V2 architecture, source registry integrity,
technical accuracy regressions, and claim-driven on-demand selection.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
KNOWLEDGE_DIR = REPO_ROOT / "knowledge" / "autonomous-driving"
INDEX_PATH = KNOWLEDGE_DIR / "index.json"
REGISTRY_PATH = KNOWLEDGE_DIR / "sources" / "registry.json"
SCRIPTS_DIR = REPO_ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

from select_knowledge import (  # noqa: E402
    load_knowledge_index,
    select_knowledge_files,
    select_knowledge_from_claims,
)

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
URL_RE = re.compile(r"^https://")


class KnowledgeV2IntegrityTests(unittest.TestCase):
    def setUp(self) -> None:
        self.index = load_knowledge_index(INDEX_PATH)
        self.registry = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
        self.registry_map = {s["source_id"]: s for s in self.registry["sources"]}

    def test_source_registry_fields_and_uniqueness(self) -> None:
        self.assertEqual(self.registry["schema_version"], "0.5.0")
        sources = self.registry["sources"]
        self.assertGreaterEqual(len(sources), 14)

        seen_ids: set[str] = set()
        for item in sources:
            sid = item["source_id"]
            self.assertNotIn(sid, seen_ids, f"Duplicate source_id: {sid}")
            seen_ids.add(sid)
            for req in ("title", "url", "published_date", "version", "verified_date", "scope"):
                self.assertIn(req, item, f"{sid} missing {req}")
            self.assertRegex(item["url"], URL_RE, f"{sid} URL must be https")
            self.assertRegex(item["published_date"], DATE_RE, f"{sid} invalid published_date")
            self.assertRegex(item["verified_date"], DATE_RE, f"{sid} invalid verified_date")
            self.assertIsInstance(item["scope"], list)
            self.assertGreaterEqual(len(item["scope"]), 1)

    def test_l0_index_references_existing_l1_l2_files_and_valid_sources(self) -> None:
        self.assertEqual(self.index["schema_version"], "0.5.0")
        self.assertEqual(len(self.index["domains"]), 12)
        self.assertGreaterEqual(len(self.index["cards"]), 8)

        domain_ids = set()
        for dom in self.index["domains"]:
            domain_ids.add(dom["domain_id"])
            self.assertEqual(dom["tier"], "L1")
            doc_path = KNOWLEDGE_DIR / dom["file"]
            self.assertTrue(doc_path.is_file(), f"Missing L1 file: {doc_path}")
            content = doc_path.read_text(encoding="utf-8")
            self.assertIn("local_reference", content, f"L1 doc {dom['file']} must declare local_reference")
            for sid in dom.get("source_ids", []):
                self.assertIn(sid, self.registry_map, f"L1 {dom['domain_id']} references unknown source_id {sid}")

        # Required 4 new priority L1 domains
        for required_new in ("training-systems", "learning-objectives", "imitation-learning", "generative-planning"):
            self.assertIn(required_new, domain_ids)

        card_ids = set()
        for card in self.index["cards"]:
            card_ids.add(card["card_id"])
            self.assertEqual(card["tier"], "L2")
            card_path = KNOWLEDGE_DIR / card["file"]
            self.assertTrue(card_path.is_file(), f"Missing L2 card: {card_path}")
            content = card_path.read_text(encoding="utf-8")
            self.assertIn("local_reference", content, f"L2 card {card['file']} must declare local_reference")
            self.assertGreaterEqual(len(card["source_ids"]), 1)
            for sid in card["source_ids"]:
                self.assertIn(sid, self.registry_map, f"L2 {card['card_id']} references unknown source_id {sid}")
                self.assertIn(sid, content, f"L2 card {card['file']} should explicitly cite {sid}")
            for did in card["domain_ids"]:
                self.assertIn(did, domain_ids, f"L2 {card['card_id']} references unknown domain_id {did}")

        # Required 6 model cards + NAVSIM benchmark card
        for req_card in (
            "model_uniad",
            "model_vad",
            "model_diffusiondrive",
            "model_bevformer",
            "model_petr",
            "model_sparse4d",
            "bench_navsim",
            "bench_nuscenes_carla",
        ):
            self.assertIn(req_card, card_ids)

    def test_technical_error_regressions_fixed_in_knowledge_docs(self) -> None:
        # 1. PETR vs BEVFormer distinction
        petr_doc = (KNOWLEDGE_DIR / "models" / "petr.md").read_text(encoding="utf-8")
        bev_doc = (KNOWLEDGE_DIR / "bev-transformer.md").read_text(encoding="utf-8")
        self.assertIn("3D Location Encoding", petr_doc)
        self.assertIn("Do not confuse PETR with BEVFormer", petr_doc)
        self.assertIn("PETR", bev_doc)
        self.assertIn("BEVFormer", bev_doc)

        # 2. NAVSIM non-reactive pseudo-simulation vs interactive closed-loop
        navsim_doc = (KNOWLEDGE_DIR / "benchmarks" / "navsim.md").read_text(encoding="utf-8")
        eval_doc = (KNOWLEDGE_DIR / "open-closed-loop-eval.md").read_text(encoding="utf-8")
        self.assertIn("Non-reactive", navsim_doc)
        self.assertIn("NAVSIM ≠ Interactive closed loop simulation", navsim_doc)
        self.assertIn("Non-reactive", eval_doc)

        # 3. DiffusionDrive specific scope (not over-generalized)
        dd_doc = (KNOWLEDGE_DIR / "models" / "diffusiondrive.md").read_text(encoding="utf-8")
        gp_doc = (KNOWLEDGE_DIR / "generative-planning.md").read_text(encoding="utf-8")
        self.assertIn("Do not generalize its cutoff sampling steps", dd_doc)
        self.assertIn("Do not generalize the mechanism", gp_doc)

        # 4. Unsupported fixed event ratio removed from the existing L1 document.
        data_doc = (KNOWLEDGE_DIR / "data-training.md").read_text(encoding="utf-8")
        self.assertNotIn("Less than 2%~3%", data_doc)


class ClaimDrivenKnowledgeSelectionTests(unittest.TestCase):
    def _sample_diffusion_claims(self) -> tuple[dict, dict]:
        claims_doc = {
            "schema_version": "0.5.0",
            "profile_id": "prof_test_001",
            "claims": [
                {
                    "claim_id": "clm_001",
                    "project_id": "proj_001",
                    "statement": "Adopt DiffusionDrive The anchor cut-off proliferation decoder compresses the number of noise steps to 2 Step",
                    "source_quote": "Adopt DiffusionDrive The anchor cut-off proliferation decoder compresses the number of noise steps to 2 Step",
                    "source_block_ids": ["blk_001"],
                    "importance": "high",
                    "contribution_clarity": "needs_verification",
                    "reported_metrics": [{"metric_name": "Noise.", "value": "2 Step", "context": "The reasoning phase"}],
                    "knowledge_domains": ["generative-planning", "e2e-planning"],
                    "verification_questions": ["How's the anchor list and the noise schedule set??"],
                },
                {
                    "claim_id": "clm_002",
                    "project_id": "proj_001",
                    "statement": "Yes. NAVSIM Test Set PDMS Achieved 88.2",
                    "source_quote": "Yes. NAVSIM Test Set PDMS Achieved 88.2",
                    "source_block_ids": ["blk_002"],
                    "importance": "high",
                    "contribution_clarity": "ambiguous",
                    "reported_metrics": [{"metric_name": "PDMS", "value": "88.2", "context": "NAVSIM"}],
                    "knowledge_domains": ["open-closed-loop-eval"],
                    "verification_questions": ["Whether to distinguish between non-reactive simulations and interactive closed loops?"],
                },
            ],
        }
        profile_doc = {
            "profile_id": "prof_test_001",
            "target_role": "Auto-driving-to-end planning algorithm project Division",
            "projects": [
                {
                    "project_id": "proj_001",
                    "name": "End-to-end generation planning",
                    "tech_stack": ["DiffusionDrive", "NAVSIM", "PyTorch"],
                    "key_results": ["PDMS 88.2"],
                }
            ],
            "verification_gaps": [
                {
                    "gap_id": "gap_001",
                    "severity": "high",
                    "issue": "NAVSIM Non-reactive indicators outside the closed circle boundary to be verified",
                    "reason": "Not disclosed CARLA/Area closed ring indicator",
                    "source_block_ids": ["blk_002"],
                }
            ],
        }
        return claims_doc, profile_doc

    def test_selects_relevant_l1_and_l2_and_never_loads_all_files(self) -> None:
        claims_doc, profile_doc = self._sample_diffusion_claims()
        record = select_knowledge_from_claims(
            claims_doc,
            profile_doc=profile_doc,
            max_l1=3,
            max_l2=2,
            max_total=5,
            max_chars=25000,
        )
        l1_ids = [item["id"] for item in record["selected_l1"]]
        l2_ids = [item["id"] for item in record["selected_l2"]]

        self.assertIn("generative-planning", l1_ids)
        self.assertIn("open-closed-loop-eval", l1_ids)
        self.assertIn("model_diffusiondrive", l2_ids)
        self.assertIn("bench_navsim", l2_ids)
        # Unrelated perception cards must NOT be loaded
        self.assertNotIn("model_petr", l2_ids)
        self.assertNotIn("model_sparse4d", l2_ids)
        self.assertLessEqual(record["total_files_selected"], 5)
        for item in record["selected"]:
            self.assertEqual(item["reliability_label"], "local_reference")

    def test_respects_tight_budget_and_records_skipped(self) -> None:
        claims_doc, profile_doc = self._sample_diffusion_claims()
        record = select_knowledge_from_claims(
            claims_doc,
            profile_doc=profile_doc,
            max_l1=1,
            max_l2=1,
            max_total=2,
            max_chars=12000,
        )
        self.assertEqual(len(record["selected_l1"]), 1)
        self.assertEqual(len(record["selected_l2"]), 1)
        self.assertEqual(record["total_files_selected"], 2)
        self.assertLessEqual(record["total_chars"], 12000)
        self.assertGreaterEqual(len(record["skipped_due_to_budget"]), 1)

    def test_character_budget_never_admits_an_oversized_first_file(self) -> None:
        claims_doc, profile_doc = self._sample_diffusion_claims()
        record = select_knowledge_from_claims(
            claims_doc,
            profile_doc=profile_doc,
            max_l1=3,
            max_l2=3,
            max_total=5,
            max_chars=1,
        )
        self.assertEqual(record["selected"], [])
        self.assertEqual(record["total_chars"], 0)
        self.assertTrue(record["skipped_due_to_budget"])

    def test_cli_invocation_with_claims_file_and_output_manifest(self) -> None:
        claims_doc, profile_doc = self._sample_diffusion_claims()
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            claims_path = tmp_path / "claims.json"
            profile_path = tmp_path / "resume-profile.json"
            manifest_path = tmp_path / "knowledge-manifest.json"
            claims_path.write_text(json.dumps(claims_doc, ensure_ascii=False), encoding="utf-8")
            profile_path.write_text(json.dumps(profile_doc, ensure_ascii=False), encoding="utf-8")

            proc = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS_DIR / "select_knowledge.py"),
                    "--claims-file",
                    str(claims_path),
                    "--profile-file",
                    str(profile_path),
                    "--max-total",
                    "4",
                    "--output-manifest",
                    str(manifest_path),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            out = json.loads(proc.stdout)
            self.assertTrue(out["ok"])
            self.assertEqual(out["selection_mode"], "claims_driven")
            self.assertTrue(manifest_path.is_file())
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(manifest["total_files_selected"], out["total_files_selected"])

    def test_legacy_domains_api_still_works(self) -> None:
        selected = select_knowledge_files(["bev-transformer", "training-systems"], max_files=2)
        self.assertEqual([s["domain_id"] for s in selected], ["bev-transformer", "training-systems"])


if __name__ == "__main__":
    unittest.main()
