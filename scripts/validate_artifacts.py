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
   - Registered HTTPS sources can be used offline; unregistered external sources require online access.
   - Local references and unverified offline topics have separate source/status rules.
   - External evidence cannot prove candidate contribution (const true).
   - Questions referencing unverified_offline evidence must set uses_unverified_research = true.
5. Fairness & non-decision invariants:
   - Flags protected personal attribute terms in questions or automated hire/reject verdicts.
6. Code-answer execution status; execution is skipped without trusted OS isolation.

Usage:
    python3 scripts/validate_artifacts.py --bundle-dir evals/cases/synthetic_e2e_candidate --execute-coding-answer
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
SCHEMAS_DIR = REPO_ROOT / "schemas"
KNOWLEDGE_DIR = REPO_ROOT / "knowledge" / "autonomous-driving"
REGISTRY_PATH = KNOWLEDGE_DIR / "sources" / "registry.json"

from restricted_exec import verify_reference_answer
from select_knowledge import select_knowledge_from_claims

SCHEMA_FILES = {
    "extraction": SCHEMAS_DIR / "extraction.schema.json",
    "resume-profile": SCHEMAS_DIR / "resume-profile.schema.json",
    "claim": SCHEMAS_DIR / "claim.schema.json",
    "research-evidence": SCHEMAS_DIR / "research-evidence.schema.json",
    "question": SCHEMAS_DIR / "question.schema.json",
}

PROHIBITED_DECISION_PATTERNS = [
    re.compile(r"(?:Recommendations|Conclusions|Decision)[::\s]*(?:Direct)?(?:Recruitment|Phase-out|Rejected|Through interviews|Not admitted)"),
    re.compile(r"(?:recommendation|conclusion|decision)\s*:\s*(?:directly\s+)?(?:hire|reject|pass|fail)", re.IGNORECASE),
    re.compile(r"conclusions?\s*:\s*(?:recommend(?:ed)?\s+)?(?:direct\s+)?(?:phase[- ]?out|eliminat(?:e|ion)|reject|hire)", re.IGNORECASE),
    re.compile(r"\b(?:strong\s+hire|auto[-\s]?reject|auto[-\s]?hire)\b", re.IGNORECASE),
]

PROHIBITED_PERSONAL_ATTRIBUTE_PATTERNS = [
    re.compile(r"(?:Marriage|Marital status|Married or not|The birth plan.|Maternity programmes|Religious beliefs|Political aspects|Ethnic composition|Age discrimination)"),
    re.compile(r"(?:marital|marriage|pregnancy|parenthood|religion|political affiliation|ethnicity|age discrimination)", re.IGNORECASE),
]

HTTPS_URL_PATTERN = re.compile(r"^https://", re.IGNORECASE)

SCHEMA_METADATA_KEYS = {"$schema", "$id", "title", "description"}
SCHEMA_KEYWORDS = {
    "additionalProperties",
    "const",
    "enum",
    "items",
    "maximum",
    "minimum",
    "minItems",
    "minLength",
    "pattern",
    "properties",
    "required",
    "type",
}


def _unsupported_schema_keywords(schema: Any, path: str = "$schema") -> list[str]:
    if isinstance(schema, list):
        return [
            error
            for idx, item in enumerate(schema)
            for error in _unsupported_schema_keywords(item, f"{path}[{idx}]")
        ]
    if not isinstance(schema, dict):
        return []

    errors = [
        f"{path}: unsupported JSON Schema keyword '{key}'"
        for key in schema
        if key not in SCHEMA_KEYWORDS
        and key not in SCHEMA_METADATA_KEYS
        and key not in {"$defs", "$ref"}
    ]
    if "additionalProperties" in schema and not isinstance(schema["additionalProperties"], bool):
        errors.append(f"{path}.additionalProperties: only boolean values are supported")
    if "items" in schema and not isinstance(schema["items"], dict):
        errors.append(f"{path}.items: only object schemas are supported")
    if "properties" in schema and not isinstance(schema["properties"], dict):
        errors.append(f"{path}.properties: expected an object")
    for key in ("$defs", "properties"):
        entries = schema.get(key, {})
        if isinstance(entries, dict):
            for name, child in entries.items():
                errors.extend(_unsupported_schema_keywords(child, f"{path}.{key}.{name}"))
    if "items" in schema:
        errors.extend(_unsupported_schema_keywords(schema["items"], f"{path}.items"))
    return errors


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
    root = schema if root_schema is None else root_schema
    if root_schema is None:
        unsupported = _unsupported_schema_keywords(schema)
        if unsupported:
            return unsupported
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


def _is_valid_date(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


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
    project_blocks: dict[str, set[str]] = {}
    for proj in profile["projects"]:
        pid = proj["project_id"]
        if pid in project_ids:
            errors.append(f"[integrity] duplicate project_id: {pid}")
        project_ids.add(pid)
        project_blocks[pid] = set(proj["source_block_ids"])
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
        elif not set(claim["source_block_ids"]).issubset(project_blocks[claim["project_id"]]):
            errors.append(
                f"[integrity] claim {cid} references source blocks outside project "
                f"{claim['project_id']}"
            )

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
            for metric in claim["reported_metrics"]:
                value = _normalize_whitespace(metric["value"])
                if value and value not in combined:
                    errors.append(
                        f"[grounding] claim {cid} reported metric value {metric['value']!r} "
                        f"is not grounded in referenced blocks {claim['source_block_ids']}"
                    )

    # 6. Research Evidence -> Claim integrity + contribution boundary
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

    # 6a. Knowledge credibility and selected-file provenance.
    registry_by_id: dict[str, dict[str, Any]] = {}
    if not REGISTRY_PATH.is_file():
        errors.append(f"[knowledge-trust] missing source registry: {REGISTRY_PATH}")
    else:
        try:
            registry_doc = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as exc:
            errors.append(f"[knowledge-trust] cannot read source registry: {exc}")
            registry_doc = {}
        if not isinstance(registry_doc, dict):
            errors.append("[knowledge-trust] source registry root must be an object")
            registry_doc = {}
        if registry_doc.get("schema_version") != "0.5.0":
            errors.append("[knowledge-trust] source registry schema_version must be 0.5.0")
        for item in registry_doc.get("sources", []):
            if (
                not isinstance(item, dict)
                or not isinstance(item.get("source_id"), str)
                or not isinstance(item.get("url"), str)
            ):
                errors.append("[knowledge-trust] source registry contains an invalid entry")
                continue
            sid = item["source_id"]
            if sid in registry_by_id:
                errors.append(f"[knowledge-trust] duplicate source_id in registry: {sid}")
            if not isinstance(item.get("title"), str) or not item["title"].strip():
                errors.append(f"[knowledge-trust] registry source {sid} has no title")
            if not HTTPS_URL_PATTERN.match(item["url"]):
                errors.append(f"[knowledge-trust] registry source {sid} must use HTTPS")
            if not _is_valid_date(item.get("verified_date")):
                errors.append(f"[knowledge-trust] registry source {sid} has invalid verified_date")
            if not isinstance(item.get("scope"), list) or not item["scope"]:
                errors.append(f"[knowledge-trust] registry source {sid} must declare a non-empty scope")
            registry_by_id[sid] = item

    for ev in evidence_doc["evidence_items"]:
        eid = ev["evidence_id"]
        origin = ev["evidence_origin"]
        status = ev["verification_status"]
        sources = ev["sources"]
        local_sources: list[dict[str, Any]] = []
        external_sources: list[dict[str, Any]] = []
        registered_external_sources: list[dict[str, Any]] = []

        for src in sources:
            reference = src["reference"]
            source_id = src.get("source_id")
            is_local = src["source_type"] == "local_knowledge_base"
            is_external = reference.lower().startswith(("http://", "https://"))

            if is_local:
                local_sources.append(src)
                knowledge_path = (REPO_ROOT / reference).resolve()
                if (
                    source_id
                    or not knowledge_path.is_relative_to(KNOWLEDGE_DIR.resolve())
                    or not knowledge_path.is_file()
                ):
                    errors.append(
                        f"[knowledge-trust] evidence {eid} has invalid local knowledge reference: "
                        f"{reference}"
                    )
            elif is_external:
                external_sources.append(src)
                if not HTTPS_URL_PATTERN.match(reference):
                    errors.append(
                        f"[knowledge-trust] evidence {eid} must not cite non-HTTPS URL: {reference!r}"
                    )

            if source_id:
                if source_id not in registry_by_id:
                    errors.append(f"[knowledge-trust] evidence {eid} cites unknown source_id: {source_id}")
                elif reference != registry_by_id[source_id]["url"]:
                    errors.append(
                        f"[knowledge-trust] evidence {eid} source_id {source_id} "
                        "does not match its registry URL"
                    )
                elif src["title"] != registry_by_id[source_id]["title"]:
                    errors.append(
                        f"[knowledge-trust] evidence {eid} title does not match registered "
                        f"source {source_id}"
                    )
                elif HTTPS_URL_PATTERN.match(reference):
                    registered_external_sources.append(src)

        if origin == "local_reference" and status != "local_reference_only":
            errors.append(
                f"[knowledge-trust] evidence {eid} is local_reference "
                f"but has verification_status={status!r}"
            )
        if origin == "local_reference" and (not local_sources or external_sources):
            errors.append(
                f"[knowledge-trust] local_reference evidence {eid} must cite local knowledge files only"
            )

        if origin == "source_verified":
            if status not in {"source_verified", "partially_verified"}:
                errors.append(
                    f"[knowledge-trust] evidence {eid} source_verified origin has "
                    f"verification_status={status!r}"
                )
            live_sources = [
                src
                for src in external_sources
                if src not in registered_external_sources
                and network_available
                and _is_valid_date(src.get("accessed_at"))
            ]
            if not registered_external_sources and not live_sources:
                errors.append(
                    f"[knowledge-trust] evidence {eid} needs a matching registered HTTPS source "
                    "or a live HTTPS source with accessed_at while online"
                )
            if not network_available and any(
                src not in registered_external_sources for src in external_sources
            ):
                errors.append(
                    f"[offline-honesty] evidence {eid} cites an unregistered external source while offline"
                )

        if origin == "unverified_no_network":
            if network_available or status != "unverified_offline" or sources:
                errors.append(
                    f"[offline-honesty] evidence {eid} must be unverified_offline with no sources "
                    "when no network source was verified"
                )
        elif status == "unverified_offline":
            errors.append(
                f"[offline-honesty] evidence {eid} has unverified_offline status "
                "but evidence_origin is not unverified_no_network"
            )

    loading_record = evidence_doc["knowledge_loading_record"]
    try:
        expected_loading_record = select_knowledge_from_claims(
            claims_doc,
            profile_doc=profile,
            max_l1=loading_record["budget_max_l1"],
            max_l2=loading_record["budget_max_l2"],
            max_total=loading_record["budget_max_total"],
            max_chars=loading_record["budget_max_chars"],
        )["knowledge_loading_record"]
    except (KeyError, ValueError, FileNotFoundError, OSError) as exc:
        errors.append(f"[knowledge-trust] cannot reproduce Knowledge selection: {exc}")
    else:
        if loading_record != expected_loading_record:
            errors.append(
                "[knowledge-trust] knowledge_loading_record does not match the deterministic selector output"
            )

    # 7. Questions -> Project, Claim, Block, Evidence integrity + fairness/non-decision guards
    question_ids: set[str] = set()
    claim_project_map = {cid: claim["project_id"] for cid, claim in claim_map.items()}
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
            elif claim_project_map[cid] != q["project_id"]:
                errors.append(
                    f"[integrity] question {qid} project_id {q['project_id']} does not match "
                    f"target claim {cid} project_id {claim_project_map[cid]}"
                )

        for bid in q["source_block_ids"]:
            if bid not in block_map:
                errors.append(f"[integrity] question {qid} references missing source_block_id: {bid}")

        has_unverified_ev = False
        for eid in q["evidence_ids"]:
            if eid not in evidence_map:
                errors.append(f"[integrity] question {qid} references unknown evidence_id: {eid}")
            else:
                evidence = evidence_map[eid]
                if not set(q["target_claim_ids"]).intersection(evidence["related_claim_ids"]):
                    errors.append(
                        f"[integrity] question {qid} references evidence {eid} unrelated to its target claims"
                    )
                if evidence["verification_status"] == "unverified_offline":
                    has_unverified_ev = True

        if has_unverified_ev and not q["uses_unverified_research"]:
            errors.append(
                f"[offline-honesty] question {qid} references unverified_offline evidence "
                "but sets uses_unverified_research=false"
            )

        source_texts = [
            _block_text(block_map[bid])
            for bid in q["source_block_ids"]
            if bid in block_map
        ]
        if source_texts:
            excerpt = _normalize_whitespace(q["source_excerpt"])
            source_text = _normalize_whitespace(" ".join(source_texts))
            if excerpt not in source_text:
                errors.append(
                    f"[grounding] question {qid} source_excerpt is not grounded in "
                    f"referenced blocks {q['source_block_ids']}: {q['source_excerpt']!r}"
                )
        for cid in q["target_claim_ids"]:
            if cid in claim_map and not set(q["source_block_ids"]).intersection(
                claim_map[cid]["source_block_ids"]
            ):
                errors.append(
                    f"[integrity] question {qid} source blocks do not overlap target claim {cid}"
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
    if coding["question_id"] in question_ids:
        errors.append(f"[integrity] duplicate question_id: {coding['question_id']}")
    question_ids.add(coding["question_id"])
    for pid in coding["related_project_ids"]:
        if pid not in project_ids:
            errors.append(f"[integrity] coding_assessment references unknown project_id: {pid}")
    for cid in coding["related_claim_ids"]:
        if cid not in claim_map:
            errors.append(f"[integrity] coding_assessment references unknown claim_id: {cid}")
        elif claim_project_map[cid] not in coding["related_project_ids"]:
            errors.append(
                f"[integrity] coding_assessment project list omits project for claim {cid}"
            )

    test_design = coding["test_design"]
    if (
        test_design["harness_origin"] == "same_model_generated"
        and not test_design["independent_review_required"]
    ):
        errors.append(
            "[coding-test] same_model_generated harness requires independent_review_required=true"
        )
    if test_design["verification_status"] != "SKIPPED_UNVERIFIED_NO_ISOLATION":
        errors.append(
            "[coding-test] reference-answer test status must remain "
            "SKIPPED_UNVERIFIED_NO_ISOLATION without trusted OS isolation"
        )

    for cov in questions_doc["competency_coverage"]:
        for qid in cov["covered_question_ids"]:
            if qid not in question_ids:
                errors.append(f"[integrity] competency_coverage references unknown question_id: {qid}")

    allocation = questions_doc["time_budget_allocation"]
    allocation_parts = (
        allocation["intro_minutes"],
        allocation["project_qa_minutes"],
        allocation["coding_minutes"],
        allocation["candidate_qa_minutes"],
    )
    if sum(allocation_parts) != allocation["total_minutes"]:
        errors.append("[time-budget] time budget components do not sum to total_minutes")
    if allocation["total_minutes"] != questions_doc["interview_duration_minutes"]:
        errors.append(
            "[time-budget] allocation total_minutes does not match interview_duration_minutes"
        )
    project_question_minutes = sum(
        question["estimated_minutes"] for question in questions_doc["project_questions"]
    )
    if project_question_minutes > allocation["project_qa_minutes"]:
        errors.append(
            f"[time-budget] project question estimates ({project_question_minutes}) exceed "
            f"project_qa_minutes ({allocation['project_qa_minutes']})"
        )
    if coding["estimated_minutes"] > allocation["coding_minutes"]:
        errors.append(
            f"[time-budget] coding estimate ({coding['estimated_minutes']}) exceeds "
            f"coding_minutes ({allocation['coding_minutes']})"
        )

    return errors


def execute_coding_reference_answer(
    coding_assessment: dict[str, Any],
) -> dict[str, Any]:
    """Keep the answer unverified unless a trusted OS isolation backend is available."""
    return verify_reference_answer(coding_assessment)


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
        description="Verify Interviewer V0.5 It's a product. Schema,Evidence association,Credibility and timing.",
    )
    parser.add_argument("--bundle-dir", required=True, help="Organisation 5 individual JSON Catalogue of product documents")
    parser.add_argument(
        "--execute-coding-answer",
        action="store_true",
        help="Request to verify a code reference answer;No credible OS Skip and mark unverified when isolated",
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
    questions_doc = bundle.get("questions_doc", {})
    coding_assessment = (
        questions_doc.get("coding_assessment", {})
        if isinstance(questions_doc, dict)
        else {}
    )
    coding_result = execute_coding_reference_answer(
        coding_assessment if isinstance(coding_assessment, dict) else {}
    )
    coding_result["requested"] = args.execute_coding_answer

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
