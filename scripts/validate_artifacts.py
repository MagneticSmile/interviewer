#!/usr/bin/env python3
"""Deterministic JSON Schema, provenance, evidence-consistency, and coding-answer validator.

Uses Python standard library only so validation works reliably in offline and minimal
environments with zero third-party runtime dependencies.

Validates:
1. Schema conformance against schemas/*.schema.json.
2. End-to-end referential integrity:
   Resume Block (blk_*) -> Project (proj_*) -> Claim (clm_*) -> Evidence (evd_*) -> Question (q_*).
3. Grounding check: claim source_quote must appear in the referenced resume block text
   (detects fabricated experience / hallucinated quotes).
4. Research boundary invariants:
   - External evidence cannot prove candidate contribution (const true).
   - When network_access_available is false, no item may claim external_verified or fake URLs.
   - Questions referencing unverified_offline evidence must set uses_unverified_research = true.
5. Fairness & non-decision invariants:
   - Flags protected personal attribute terms in questions or automated hire/reject verdicts.
6. Optional isolated subprocess execution of coding_assessment.reference_solution_python + test_harness_python.

Usage:
    python3 scripts/validate_artifacts.py --bundle-dir evals/cases/synthetic_e2e_candidate --execute-coding-answer
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
SCHEMAS_DIR = REPO_ROOT / "schemas"

SCHEMA_FILES = {
    "extraction": SCHEMAS_DIR / "extraction.schema.json",
    "resume-profile": SCHEMAS_DIR / "resume-profile.schema.json",
    "claim": SCHEMAS_DIR / "claim.schema.json",
    "research-evidence": SCHEMAS_DIR / "research-evidence.schema.json",
    "question": SCHEMAS_DIR / "question.schema.json",
}

PROHIBITED_DECISION_PATTERNS = [
    re.compile(r"(?:建议|结论|判定)[：:\s]*(?:直接)?(?:录用|淘汰|拒录|通过面试|不予录用)"),
    re.compile(r"\b(?:strong\s+hire|auto[-\s]?reject|auto[-\s]?hire)\b", re.IGNORECASE),
]

PROHIBITED_PERSONAL_ATTRIBUTE_PATTERNS = [
    re.compile(r"(?:婚育|婚姻状况|是否已婚|生子计划|生育计划|宗教信仰|政治面貌|民族成分|年龄歧视)"),
]

URL_PATTERN = re.compile(r"^https?://", re.IGNORECASE)


def load_schema(schema_name: str) -> dict[str, Any]:
    path = SCHEMA_FILES.get(schema_name)
    if path is None or not path.exists():
        raise FileNotFoundError(f"Unknown or missing schema: {schema_name}")
    return json.loads(path.read_text(encoding="utf-8"))


def _resolve_ref(root_schema: dict[str, Any], ref: str) -> dict[str, Any]:
    if not ref.startswith("#/"):
        raise ValueError(f"Only local JSON Pointer $ref is supported, got: {ref}")
    node: Any = root_schema
    for part in ref[2:].split("/"):
        node = node[part]
    if not isinstance(node, dict):
        raise ValueError(f"$ref did not resolve to object: {ref}")
    return node


def _matches_json_type(value: Any, expected: str) -> bool:
    if expected == "null":
        return value is None
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "string":
        return isinstance(value, str)
    if expected == "array":
        return isinstance(value, list)
    if expected == "object":
        return isinstance(value, dict)
    return False


def validate_against_schema(
    instance: Any,
    schema: dict[str, Any],
    *,
    root_schema: dict[str, Any] | None = None,
    path: str = "$",
) -> list[str]:
    """Validate JSON-compatible Python data against a Draft 2020-12 schema subset."""
    root = root_schema or schema
    errors: list[str] = []

    if "$ref" in schema:
        resolved = _resolve_ref(root, schema["$ref"])
        return validate_against_schema(instance, resolved, root_schema=root, path=path)

    expected_type = schema.get("type")
    if expected_type is not None:
        allowed_types = [expected_type] if isinstance(expected_type, str) else list(expected_type)
        if not any(_matches_json_type(instance, t) for t in allowed_types):
            errors.append(f"{path}: expected type {allowed_types}, got {type(instance).__name__}")
            return errors

    if "const" in schema and instance != schema["const"]:
        errors.append(f"{path}: expected const {schema['const']!r}, got {instance!r}")

    if "enum" in schema and instance not in schema["enum"]:
        errors.append(f"{path}: value {instance!r} not in enum {schema['enum']!r}")

    if isinstance(instance, str):
        if "minLength" in schema and len(instance) < schema["minLength"]:
            errors.append(f"{path}: string length {len(instance)} < minLength {schema['minLength']}")
        if "pattern" in schema and re.search(schema["pattern"], instance) is None:
            errors.append(f"{path}: string {instance!r} does not match pattern {schema['pattern']!r}")

    if isinstance(instance, (int, float)) and not isinstance(instance, bool):
        if "minimum" in schema and instance < schema["minimum"]:
            errors.append(f"{path}: {instance} < minimum {schema['minimum']}")
        if "maximum" in schema and instance > schema["maximum"]:
            errors.append(f"{path}: {instance} > maximum {schema['maximum']}")

    if isinstance(instance, list):
        if "minItems" in schema and len(instance) < schema["minItems"]:
            errors.append(f"{path}: array length {len(instance)} < minItems {schema['minItems']}")
        item_schema = schema.get("items")
        if isinstance(item_schema, dict):
            for idx, item in enumerate(instance):
                errors.extend(
                    validate_against_schema(item, item_schema, root_schema=root, path=f"{path}[{idx}]")
                )

    if isinstance(instance, dict):
        for req_key in schema.get("required", []):
            if req_key not in instance:
                errors.append(f"{path}: missing required field '{req_key}'")

        props = schema.get("properties", {})
        if schema.get("additionalProperties") is False:
            extra = sorted(set(instance.keys()) - set(props.keys()))
            for key in extra:
                errors.append(f"{path}: unexpected additional property '{key}'")

        for key, prop_schema in props.items():
            if key in instance and isinstance(prop_schema, dict):
                errors.extend(
                    validate_against_schema(instance[key], prop_schema, root_schema=root, path=f"{path}.{key}")
                )

    return errors


def _block_text(block: dict[str, Any]) -> str:
    if block.get("type") == "table":
        rows = block.get("rows", [])
        return " ".join(" ".join(str(cell) for cell in row) for row in rows)
    return str(block.get("text", ""))


def _normalize_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def validate_research_bundle(
    *,
    extraction: dict[str, Any],
    profile: dict[str, Any],
    claims_doc: dict[str, Any],
    evidence_doc: dict[str, Any],
    questions_doc: dict[str, Any],
) -> list[str]:
    """Run schema checks, referential integrity checks, grounding, and policy invariants."""
    errors: list[str] = []

    # 1. Schema validation for all 5 artifacts
    for name, payload in (
        ("extraction", extraction),
        ("resume-profile", profile),
        ("claim", claims_doc),
        ("research-evidence", evidence_doc),
        ("question", questions_doc),
    ):
        schema_errs = validate_against_schema(payload, load_schema(name))
        errors.extend(f"[{name}] {err}" for err in schema_errs)

    if errors:
        return errors

    # 2. Cross-document profile_id alignment
    profile_id = profile["profile_id"]
    for doc_name, doc in (
        ("claim", claims_doc),
        ("research-evidence", evidence_doc),
        ("question", questions_doc),
    ):
        if doc["profile_id"] != profile_id:
            errors.append(
                f"[integrity] {doc_name}.profile_id '{doc['profile_id']}' != profile '{profile_id}'"
            )

    # 3. Block index from extraction
    block_map: dict[str, dict[str, Any]] = {}
    for block in extraction["blocks"]:
        bid = block["block_id"]
        if bid in block_map:
            errors.append(f"[integrity] duplicate block_id in extraction: {bid}")
        block_map[bid] = block

    for sec in extraction.get("sections", []):
        hbid = sec.get("heading_block_id")
        if hbid is not None and hbid not in block_map:
            errors.append(f"[integrity] extraction section heading_block_id not found: {hbid}")
        for bid in sec.get("block_ids", []):
            if bid not in block_map:
                errors.append(f"[integrity] extraction section block_id not found: {bid}")

    # 4. Profile -> Block integrity
    for bid in profile["summary"]["source_block_ids"]:
        if bid not in block_map:
            errors.append(f"[integrity] profile.summary references missing block_id: {bid}")

    project_ids: set[str] = set()
    for proj in profile["projects"]:
        pid = proj["project_id"]
        if pid in project_ids:
            errors.append(f"[integrity] duplicate project_id: {pid}")
        project_ids.add(pid)
        for bid in proj["source_block_ids"]:
            if bid not in block_map:
                errors.append(f"[integrity] project {pid} references missing block_id: {bid}")

    for group in profile.get("skills_inventory", []):
        for bid in group["source_block_ids"]:
            if bid not in block_map:
                errors.append(f"[integrity] skill group '{group['category']}' references missing block_id: {bid}")

    for gap in profile.get("verification_gaps", []):
        for bid in gap["source_block_ids"]:
            if bid not in block_map:
                errors.append(f"[integrity] verification gap {gap['gap_id']} references missing block_id: {bid}")

    for sig in profile.get("prompt_injection_signals", []):
        if sig["block_id"] not in block_map:
            errors.append(f"[integrity] prompt_injection_signal references missing block_id: {sig['block_id']}")

    # 5. Claim -> Project & Block integrity + verbatim source_quote grounding
    claim_map: dict[str, dict[str, Any]] = {}
    for claim in claims_doc["claims"]:
        cid = claim["claim_id"]
        if cid in claim_map:
            errors.append(f"[integrity] duplicate claim_id: {cid}")
        claim_map[cid] = claim

        if claim["project_id"] not in project_ids:
            errors.append(f"[integrity] claim {cid} references unknown project_id: {claim['project_id']}")

        referenced_texts: list[str] = []
        for bid in claim["source_block_ids"]:
            if bid not in block_map:
                errors.append(f"[integrity] claim {cid} references missing block_id: {bid}")
            else:
                referenced_texts.append(_block_text(block_map[bid]))

        if referenced_texts:
            combined = _normalize_whitespace(" ".join(referenced_texts))
            quote = _normalize_whitespace(claim["source_quote"])
            if quote not in combined:
                errors.append(
                    f"[grounding] claim {cid} source_quote is not grounded in referenced blocks "
                    f"{claim['source_block_ids']}: {claim['source_quote']!r}"
                )

    # 6. Research Evidence -> Claim integrity + offline honesty & contribution boundary
    network_available = bool(evidence_doc["network_access_available"])
    evidence_map: dict[str, dict[str, Any]] = {}
    for ev in evidence_doc["evidence_items"]:
        eid = ev["evidence_id"]
        if eid in evidence_map:
            errors.append(f"[integrity] duplicate evidence_id: {eid}")
        evidence_map[eid] = ev

        for cid in ev["related_claim_ids"]:
            if cid not in claim_map:
                errors.append(f"[integrity] evidence {eid} references unknown claim_id: {cid}")

        if ev.get("cannot_prove_candidate_contribution") is not True:
            errors.append(f"[policy] evidence {eid} must assert cannot_prove_candidate_contribution=true")

        if not network_available:
            if ev["evidence_origin"] == "external_verified":
                errors.append(
                    f"[offline-honesty] evidence {eid} claims external_verified while network_access_available=false"
                )
            for src in ev["sources"]:
                if URL_PATTERN.match(src["reference"]):
                    errors.append(
                        f"[offline-honesty] evidence {eid} cites external URL {src['reference']!r} while offline"
                    )

        if ev["evidence_origin"] == "unverified_no_network" and ev["verification_status"] != "unverified_offline":
            errors.append(
                f"[offline-honesty] evidence {eid} has origin=unverified_no_network "
                f"but verification_status={ev['verification_status']!r}"
            )

        if ev["verification_status"] == "unverified_offline":
            for src in ev["sources"]:
                if URL_PATTERN.match(src["reference"]):
                    errors.append(
                        f"[offline-honesty] unverified_offline evidence {eid} must not fabricate external URLs"
                    )

    # 7. Questions -> Project, Claim, Block, Evidence integrity + fairness/non-decision guards
    question_ids: set[str] = set()
    for q in questions_doc["project_questions"]:
        qid = q["question_id"]
        if qid in question_ids:
            errors.append(f"[integrity] duplicate question_id: {qid}")
        question_ids.add(qid)

        if q["project_id"] not in project_ids:
            errors.append(f"[integrity] question {qid} references unknown project_id: {q['project_id']}")

        for cid in q["target_claim_ids"]:
            if cid not in claim_map:
                errors.append(f"[integrity] question {qid} references unknown target_claim_id: {cid}")

        for bid in q["source_block_ids"]:
            if bid not in block_map:
                errors.append(f"[integrity] question {qid} references missing source_block_id: {bid}")

        has_unverified_ev = False
        for eid in q["evidence_ids"]:
            if eid not in evidence_map:
                errors.append(f"[integrity] question {qid} references unknown evidence_id: {eid}")
            elif evidence_map[eid]["verification_status"] == "unverified_offline":
                has_unverified_ev = True

        if has_unverified_ev and not q["uses_unverified_research"]:
            errors.append(
                f"[offline-honesty] question {qid} references unverified_offline evidence "
                "but sets uses_unverified_research=false"
            )

        # Fairness & non-decision check on question text and reference points
        text_to_scan = " ".join(
            [q["question_text"], q["verification_intent"], *q["reference_points"], *q["red_flags"]]
        )
        for pat in PROHIBITED_PERSONAL_ATTRIBUTE_PATTERNS:
            if pat.search(text_to_scan):
                errors.append(f"[fairness] question {qid} contains prohibited personal attribute term: {pat.pattern}")
        for pat in PROHIBITED_DECISION_PATTERNS:
            if pat.search(text_to_scan):
                errors.append(f"[policy] question {qid} contains automated hire/reject verdict language")

    coding = questions_doc["coding_assessment"]
    question_ids.add(coding["question_id"])
    for pid in coding["related_project_ids"]:
        if pid not in project_ids:
            errors.append(f"[integrity] coding_assessment references unknown project_id: {pid}")
    for cid in coding["related_claim_ids"]:
        if cid not in claim_map:
            errors.append(f"[integrity] coding_assessment references unknown claim_id: {cid}")

    for cov in questions_doc["competency_coverage"]:
        for qid in cov["covered_question_ids"]:
            if qid not in question_ids:
                errors.append(f"[integrity] competency_coverage references unknown question_id: {qid}")

    return errors


def execute_coding_reference_answer(
    coding_assessment: dict[str, Any],
    timeout_seconds: int = 10,
) -> tuple[bool, str]:
    """Execute coding_assessment reference solution + test harness in an isolated subprocess."""
    solution_code = str(coding_assessment.get("reference_solution_python", ""))
    harness_code = str(coding_assessment.get("test_harness_python", ""))
    combined = f"{solution_code}\n\n# --- Deterministic Verification Harness ---\n{harness_code}\n"

    with tempfile.TemporaryDirectory(prefix="interviewer_code_eval_") as tmp_dir:
        script_file = Path(tmp_dir) / "verify_solution.py"
        script_file.write_text(combined, encoding="utf-8")

        safe_env = {
            "PATH": os.environ.get("PATH", ""),
            "PYTHONNOUSERSITE": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
            "HOME": tmp_dir,
            "TMPDIR": tmp_dir,
        }
        try:
            proc = subprocess.run(
                [sys.executable, "-I", str(script_file)],
                cwd=tmp_dir,
                env=safe_env,
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return False, f"Reference solution execution timed out after {timeout_seconds}s"
        except OSError as exc:
            return False, f"Failed to execute reference solution subprocess: {exc}"

        if proc.returncode != 0:
            msg = (proc.stderr or proc.stdout or "").strip()
            return False, f"Reference solution failed (exit {proc.returncode}): {msg}"

        return True, (proc.stdout or "OK").strip()


def load_bundle_from_dir(bundle_dir: Path) -> dict[str, dict[str, Any]]:
    mapping = {
        "extraction": "extraction.json",
        "profile": "resume-profile.json",
        "claims_doc": "claims.json",
        "evidence_doc": "research-evidence.json",
        "questions_doc": "questions.json",
    }
    loaded: dict[str, dict[str, Any]] = {}
    for key, filename in mapping.items():
        file_path = bundle_dir / filename
        if not file_path.exists():
            raise FileNotFoundError(f"Missing artifact file in bundle: {file_path}")
        loaded[key] = json.loads(file_path.read_text(encoding="utf-8"))
    return loaded


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="validate_artifacts.py",
        description="校验 Interviewer V0.3 研究产物的 Schema 合规性、溯源完整性与代码参考答案可执行性。",
    )
    parser.add_argument("--bundle-dir", required=True, help="包含 5 个 JSON 产物文件的目录")
    parser.add_argument(
        "--execute-coding-answer",
        action="store_true",
        help="在隔离 Python 子进程中执行代码题参考答案及测试断言",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    bundle_dir = Path(args.bundle_dir)

    try:
        bundle = load_bundle_from_dir(bundle_dir)
    except (FileNotFoundError, json.JSONDecodeError, OSError) as exc:
        print(json.dumps({"ok": False, "errors": [str(exc)]}, ensure_ascii=False, indent=2))
        return 2

    errors = validate_research_bundle(**bundle)
    coding_result: dict[str, Any] | None = None

    if not errors and args.execute_coding_answer:
        ok, output = execute_coding_reference_answer(bundle["questions_doc"]["coding_assessment"])
        coding_result = {"executed": True, "passed": ok, "output": output}
        if not ok:
            errors.append(f"[coding-exec] {output}")

    report = {
        "ok": len(errors) == 0,
        "bundle_dir": str(bundle_dir),
        "error_count": len(errors),
        "errors": errors,
        "coding_execution": coding_result,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
