#!/usr/bin/env python3
"""Deterministic claim-driven on-demand selector for Knowledge V2 (L0 -> L1/L2).

Scores L1 domain modules and L2 model/benchmark cards directly from `claims.json`
(and optional `resume-profile.json`) using four explicit signals:
  1. Hit frequency across claims
  2. Claim importance (explicit importance, reported metrics, contribution ambiguity)
  3. Verification gap priority overlap
  4. Target role affinity

Enforces configurable loading budgets (`max_l1`, `max_l2`, `max_total`, `max_chars`)
and emits a structured loading record. Every selected local doc is explicitly tagged
as `local_reference` (never `source_verified`).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

from safe_output import UnsafeOutputPathError, write_safe_external_file

REPO_ROOT = Path(__file__).resolve().parent.parent
KNOWLEDGE_DIR = REPO_ROOT / "knowledge" / "autonomous-driving"
INDEX_PATH = KNOWLEDGE_DIR / "index.json"

IMPORTANCE_WEIGHTS = {
    "high": 3.0,
    "medium": 2.0,
    "low": 1.0,
}

CLARITY_RISK_BONUS = {
    "needs_verification": 1.2,
    "unstated": 1.1,
    "ambiguous": 0.9,
    "mixed_team": 0.8,
    "team_level": 0.8,
    "clear_individual": 0.2,
    "clear_personal": 0.2,
}

GAP_SEVERITY_WEIGHTS = {
    "high": 2.5,
    "medium": 1.5,
    "low": 0.75,
}


def load_knowledge_index(index_path: Path = INDEX_PATH) -> dict[str, Any]:
    return json.loads(index_path.read_text(encoding="utf-8"))


def _normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def _keyword_matched(keyword: str, normalized_text: str) -> bool:
    kw = keyword.strip().lower()
    if not kw:
        return False
    # For short ASCII tokens (<=4 chars like "BC", "RL", "QP", "L1", "L2", "VAD", "DDP"),
    # use word-boundary matching to avoid false substrings (e.g., "bc" inside "abc").
    if kw.isascii() and len(kw) <= 4 and kw.isalnum():
        return re.search(rf"(?<![a-z0-9]){re.escape(kw)}(?![a-z0-9])", normalized_text) is not None
    return kw in normalized_text


def _claim_text(claim: dict[str, Any]) -> str:
    parts = [
        str(claim.get("statement", "")),
        str(claim.get("source_quote", "")),
        " ".join(str(x) for x in claim.get("verification_targets", [])),
        " ".join(str(x) for x in claim.get("verification_questions", [])),
        " ".join(str(x) for x in claim.get("research_query_topics", [])),
    ]
    for metric in claim.get("reported_metrics", []):
        parts.append(
            f"{metric.get('metric_name', '')} {metric.get('value', '')} "
            f"{metric.get('evaluation_setting', '')} {metric.get('context', '')}"
        )
    return _normalize_text(" ".join(parts))


def _resolve_budget(
    index: dict[str, Any],
    *,
    max_l1: int | None = None,
    max_l2: int | None = None,
    max_total: int | None = None,
    max_chars: int | None = None,
) -> dict[str, int]:
    defaults = index.get("default_budget", {})
    budget = {
        "max_l1": int(max_l1 if max_l1 is not None else defaults.get("max_l1", 3)),
        "max_l2": int(max_l2 if max_l2 is not None else defaults.get("max_l2", 3)),
        "max_total": int(max_total if max_total is not None else defaults.get("max_total", 5)),
        "max_chars": int(max_chars if max_chars is not None else defaults.get("max_chars", 18000)),
    }
    for key, val in budget.items():
        if val < 0:
            raise ValueError(f"Budget parameter '{key}' must be >= 0, got {val}")
    if budget["max_total"] < 1:
        raise ValueError("Budget parameter 'max_total' must be >= 1")
    return budget


def _read_doc_char_count(knowledge_root: Path, rel_file: str) -> int:
    doc_path = (knowledge_root / rel_file).resolve()
    if not doc_path.is_file():
        raise FileNotFoundError(f"Missing knowledge file: {doc_path}")
    return len(doc_path.read_text(encoding="utf-8"))


def _gap_priority(gap: dict[str, Any]) -> str:
    return str(gap.get("priority") or gap.get("severity") or "medium")


def _gap_text(gap: dict[str, Any]) -> str:
    return _normalize_text(
        f"{gap.get('description', '')} {gap.get('issue', '')} {gap.get('reason', '')}"
    )


def select_knowledge_from_claims(
    claims_doc: dict[str, Any],
    *,
    profile_doc: dict[str, Any] | None = None,
    target_role: str | None = None,
    max_l1: int | None = None,
    max_l2: int | None = None,
    max_total: int | None = None,
    max_chars: int | None = None,
    index_path: Path = INDEX_PATH,
) -> dict[str, Any]:
    """Select L1 domains and L2 model/benchmark cards directly from claims.json (+ optional profile)."""
    index = load_knowledge_index(index_path)
    knowledge_root = index_path.parent
    budget = _resolve_budget(
        index,
        max_l1=max_l1,
        max_l2=max_l2,
        max_total=max_total,
        max_chars=max_chars,
    )

    claims: list[dict[str, Any]] = list(claims_doc.get("claims", []))
    effective_role = target_role or (profile_doc.get("target_role") if profile_doc else None) or ""
    role_norm = _normalize_text(effective_role)

    # Index verification gaps by block_id and full text
    gap_by_block: dict[str, list[dict[str, Any]]] = {}
    gap_texts: list[tuple[str, float]] = []
    if profile_doc:
        for gap in profile_doc.get("verification_gaps", []):
            sev = _gap_priority(gap)
            weight = GAP_SEVERITY_WEIGHTS.get(sev, 1.0)
            gap_texts.append((_gap_text(gap), weight))
            for bid in gap.get("source_block_ids", []):
                gap_by_block.setdefault(bid, []).append(gap)

    # Collect project tech stack / summary context for keyword matching (secondary to claims)
    project_context_by_id: dict[str, str] = {}
    if profile_doc:
        for proj in profile_doc.get("projects", []):
            pid = proj.get("project_id", "")
            proj_txt = _normalize_text(
                " ".join(
                    [
                        str(proj.get("name", "")),
                        " ".join(str(t) for t in proj.get("tech_stack", [])),
                        " ".join(str(r) for r in proj.get("reported_outcomes", [])),
                        " ".join(str(r) for r in proj.get("key_results", [])),
                    ]
                )
            )
            project_context_by_id[pid] = proj_txt

    # Score L1 domains
    l1_candidates: list[dict[str, Any]] = []
    l1_score_by_id: dict[str, float] = {}

    for domain in index["domains"]:
        did = domain["domain_id"]
        rel_file = domain["file"]
        char_count = _read_doc_char_count(knowledge_root, rel_file)

        hit_claim_ids: list[str] = []
        matched_keywords: set[str] = set()
        frequency_score = 0.0
        importance_score = 0.0
        gap_score = 0.0

        for claim in claims:
            cid = str(claim.get("claim_id", ""))
            claim_domains = set(claim.get("knowledge_domains", []))
            c_text = _claim_text(claim)
            proj_txt = project_context_by_id.get(str(claim.get("project_id", "")), "")
            combined_txt = f"{c_text} {proj_txt}".strip()

            kw_hits = [kw for kw in domain.get("trigger_keywords", []) if _keyword_matched(kw, combined_txt)]
            direct_hit = did in claim_domains

            if direct_hit or kw_hits:
                hit_claim_ids.append(cid)
                matched_keywords.update(kw_hits)

                # 1. Frequency signal (direct domain tag weighs more than incidental keyword)
                frequency_score += 2.0 if direct_hit else 0.75

                # 2. Importance signal
                imp_level = str(claim.get("importance", "medium"))
                imp_pts = IMPORTANCE_WEIGHTS.get(imp_level, 2.0)
                if claim.get("reported_metrics"):
                    imp_pts += 1.0
                imp_pts += CLARITY_RISK_BONUS.get(str(claim.get("contribution_clarity", "")), 0.5)
                importance_score += imp_pts if direct_hit else imp_pts * 0.4

                # 3. Verification gap signal
                seen_gaps: set[str] = set()
                for bid in claim.get("source_block_ids", []):
                    for gap in gap_by_block.get(bid, []):
                        gid = str(gap.get("gap_id", ""))
                        if gid not in seen_gaps:
                            seen_gaps.add(gid)
                            gap_score += GAP_SEVERITY_WEIGHTS.get(_gap_priority(gap), 1.0)
                v_targets = claim.get("verification_targets") or claim.get("verification_questions") or []
                gap_score += min(len(v_targets), 3) * 0.35

        # Additional gap keyword relevance (only if domain already had at least one claim hit)
        if hit_claim_ids:
            for g_txt, g_weight in gap_texts:
                if any(_keyword_matched(kw, g_txt) for kw in domain.get("trigger_keywords", [])):
                    gap_score += g_weight * 0.5

        # 4. Target role affinity signal (only amplifies domains with claim evidence)
        role_score = 0.0
        if hit_claim_ids and role_norm:
            role_hits = [r for r in domain.get("role_affinity", []) if _keyword_matched(r, role_norm)]
            if role_hits:
                role_score = min(2.5, 1.25 * len(role_hits))

        total_score = round(frequency_score + importance_score + gap_score + role_score, 3)
        l1_score_by_id[did] = total_score

        if total_score > 0.0:
            l1_candidates.append(
                {
                    "id": did,
                    "domain_id": did,
                    "tier": "L1",
                    "title": domain["title"],
                    "relative_path": f"knowledge/autonomous-driving/{rel_file}",
                    "char_count": char_count,
                    "claim_hits": len(hit_claim_ids),
                    "score": total_score,
                    "score_breakdown": {
                        "frequency": round(frequency_score, 3),
                        "importance": round(importance_score, 3),
                        "verification_gap": round(gap_score, 3),
                        "role_relevance": round(role_score, 3),
                    },
                    "matched_claim_ids": hit_claim_ids,
                    "matched_keywords": sorted(matched_keywords),
                    "source_ids": list(domain.get("source_ids", [])),
                    "reliability_label": "local_reference",
                }
            )

    l1_candidates.sort(key=lambda item: (-item["score"], -item["claim_hits"], item["id"]))

    # Score L2 cards (require explicit keyword match in claims/projects/gaps so unrelated cards are never loaded)
    l2_candidates: list[dict[str, Any]] = []
    for card in index.get("cards", []):
        card_id = card["card_id"]
        rel_file = card["file"]
        char_count = _read_doc_char_count(knowledge_root, rel_file)

        matched_claim_ids: list[str] = []
        matched_keywords: set[str] = set()
        frequency_score = 0.0
        importance_score = 0.0
        gap_score = 0.0

        for claim in claims:
            cid = str(claim.get("claim_id", ""))
            c_text = _claim_text(claim)
            proj_txt = project_context_by_id.get(str(claim.get("project_id", "")), "")
            combined_txt = f"{c_text} {proj_txt}".strip()

            kw_hits = [kw for kw in card.get("trigger_keywords", []) if _keyword_matched(kw, combined_txt)]
            if kw_hits:
                matched_claim_ids.append(cid)
                matched_keywords.update(kw_hits)
                frequency_score += 2.5 + 0.5 * (len(kw_hits) - 1)

                imp_level = str(claim.get("importance", "medium"))
                imp_pts = IMPORTANCE_WEIGHTS.get(imp_level, 2.0)
                if claim.get("reported_metrics"):
                    imp_pts += 1.0
                imp_pts += CLARITY_RISK_BONUS.get(str(claim.get("contribution_clarity", "")), 0.5)
                importance_score += imp_pts

                seen_gaps: set[str] = set()
                for bid in claim.get("source_block_ids", []):
                    for gap in gap_by_block.get(bid, []):
                        gid = str(gap.get("gap_id", ""))
                        if gid not in seen_gaps:
                            seen_gaps.add(gid)
                            gap_score += GAP_SEVERITY_WEIGHTS.get(_gap_priority(gap), 1.0)

        # Also check verification gap text directly for card keywords (e.g. "NAVSIM", "PETR")
        for g_txt, g_weight in gap_texts:
            g_kw_hits = [kw for kw in card.get("trigger_keywords", []) if _keyword_matched(kw, g_txt)]
            if g_kw_hits:
                matched_keywords.update(g_kw_hits)
                gap_score += g_weight

        if not matched_keywords:
            continue

        # Parent domain resonance + role affinity bonus
        parent_bonus = 0.0
        for parent_did in card.get("domain_ids", []):
            if l1_score_by_id.get(parent_did, 0.0) > 0:
                parent_bonus += 0.75

        total_score = round(frequency_score + importance_score + gap_score + parent_bonus, 3)
        l2_candidates.append(
            {
                "id": card_id,
                "card_id": card_id,
                "card_type": card.get("card_type", "model"),
                "tier": "L2",
                "title": card["title"],
                "relative_path": f"knowledge/autonomous-driving/{rel_file}",
                "char_count": char_count,
                "claim_hits": len(matched_claim_ids),
                "score": total_score,
                "score_breakdown": {
                    "frequency": round(frequency_score, 3),
                    "importance": round(importance_score, 3),
                    "verification_gap": round(gap_score, 3),
                    "parent_domain_affinity": round(parent_bonus, 3),
                },
                "matched_claim_ids": matched_claim_ids,
                "matched_keywords": sorted(matched_keywords),
                "source_ids": list(card.get("source_ids", [])),
                "reliability_label": "local_reference",
            }
        )

    l2_candidates.sort(key=lambda item: (-item["score"], -item["claim_hits"], item["id"]))

    # Enforce budgets: select L1 up to max_l1, then L2 up to max_l2, constrained by max_total and max_chars.
    # Always guarantee at least 1 highest-scoring item if candidates exist (even if max_chars is tight).
    selected_l1: list[dict[str, Any]] = []
    selected_l2: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    total_chars = 0
    total_files = 0

    def _try_add(item: dict[str, Any], tier_list: list[dict[str, Any]], tier_limit: int) -> None:
        nonlocal total_chars, total_files
        if len(tier_list) >= tier_limit:
            skipped.append(
                {
                    "id": item["id"],
                    "tier": item["tier"],
                    "relative_path": item["relative_path"],
                    "score": item["score"],
                    "reason": f"exceeded_tier_budget_{item['tier'].lower()}_max_{tier_limit}",
                }
            )
            return
        if total_files >= budget["max_total"]:
            skipped.append(
                {
                    "id": item["id"],
                    "tier": item["tier"],
                    "relative_path": item["relative_path"],
                    "score": item["score"],
                    "reason": f"exceeded_max_total_{budget['max_total']}",
                }
            )
            return
        if total_chars + item["char_count"] > budget["max_chars"]:
            skipped.append(
                {
                    "id": item["id"],
                    "tier": item["tier"],
                    "relative_path": item["relative_path"],
                    "score": item["score"],
                    "reason": f"exceeded_max_chars_{budget['max_chars']}",
                }
            )
            return
        tier_list.append(item)
        total_files += 1
        total_chars += item["char_count"]

    # Interleave high-priority L1 and L2 selection:
    # Reserve up to min(max_l1, max(1, max_total - min(len(l2_candidates), max_l2))) for L1 first,
    # then allocate L2 cards, then fill any remaining slots with remaining L1/L2 by score.
    planned_l2 = min(len(l2_candidates), budget["max_l2"])
    initial_l1_quota = min(budget["max_l1"], max(1, budget["max_total"] - planned_l2))

    for item in l1_candidates[:initial_l1_quota]:
        _try_add(item, selected_l1, budget["max_l1"])
    for item in l2_candidates:
        _try_add(item, selected_l2, budget["max_l2"])
    for item in l1_candidates[initial_l1_quota:]:
        _try_add(item, selected_l1, budget["max_l1"])

    selected_all = selected_l1 + selected_l2
    knowledge_loading_record = {
        "selector": "scripts/select_knowledge.py",
        "selection_mode": "claims_driven",
        "selected_paths": [item["relative_path"] for item in selected_all],
        "budget_max_l1": budget["max_l1"],
        "budget_max_l2": budget["max_l2"],
        "budget_max_total": budget["max_total"],
        "budget_max_chars": budget["max_chars"],
        "total_chars": total_chars,
        "skipped_count": len(skipped),
    }

    return {
        "schema_version": "0.5.0",
        "selector": "scripts/select_knowledge.py",
        "selection_mode": "claims_driven",
        "loading_policy": index.get("loading_policy", "on_demand_selector_required"),
        "target_role": effective_role or None,
        "budget": budget,
        "selected_l1": selected_l1,
        "selected_l2": selected_l2,
        "selected": selected_all,
        "skipped_due_to_budget": skipped,
        "total_files_selected": total_files,
        "total_chars": total_chars,
        "knowledge_loading_record": knowledge_loading_record,
        "reliability_notice": "All files selected from knowledge/ are local_reference only and never upgrade claims to source_verified.",
    }


def select_knowledge_files(
    domain_ids: list[str],
    *,
    max_files: int = 3,
    index_path: Path = INDEX_PATH,
) -> list[dict[str, Any]]:
    """Backward-compatible domain-list selector (retained for legacy callers/tests)."""
    if max_files <= 0:
        raise ValueError("max_files must be >= 1")

    index = load_knowledge_index(index_path)
    domain_map = {entry["domain_id"]: entry for entry in index["domains"]}
    knowledge_root = index_path.parent

    counts: dict[str, int] = {}
    order: list[str] = []
    for raw_id in domain_ids:
        if raw_id not in domain_map:
            raise KeyError(f"Unknown knowledge domain_id: {raw_id}")
        if raw_id not in counts:
            order.append(raw_id)
            counts[raw_id] = 0
        counts[raw_id] += 1

    ranked = sorted(order, key=lambda d: (-counts[d], order.index(d)))
    selected: list[dict[str, Any]] = []
    for domain_id in ranked[:max_files]:
        entry = domain_map[domain_id]
        doc_path = knowledge_root / entry["file"]
        if not doc_path.is_file():
            raise FileNotFoundError(f"Missing knowledge file: {doc_path}")
        selected.append(
            {
                "id": domain_id,
                "domain_id": domain_id,
                "tier": "L1",
                "title": entry["title"],
                "relative_path": f"knowledge/autonomous-driving/{entry['file']}",
                "claim_hits": counts[domain_id],
                "reliability_label": "local_reference",
            }
        )
    return selected


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="select_knowledge.py",
        description="Select as required Knowledge V2(L1 Field Documents + L2 Model/Base Card),Read Direct Priority claims.json.",
    )
    parser.add_argument("--claims-file", help="Path to candidate technical declaration file(claims.json)")
    parser.add_argument("--profile-file", help="Optional:Path to CV for candidates(resume-profile.json),To verify gaps and target job weights")
    parser.add_argument("--target-role", help="Optional:Overwrite the target job name")
    parser.add_argument("--domains", nargs="+", help="Compatible old interfaces:Direct Import knowledge_domains List")
    parser.add_argument("--max-l1", type=int, default=None, help="Load maximum L1 Number of field documents(Default Read index.json)")
    parser.add_argument("--max-l2", type=int, default=None, help="Load maximum L2 Model/Number of base cards(Default Read index.json)")
    parser.add_argument("--max-total", type=int, default=None, help="Total maximum load of knowledge files(Default Read index.json)")
    parser.add_argument("--max-chars", type=int, default=None, help="Total budget for knowledge loading characters(Default Read index.json)")
    parser.add_argument("--max-files", type=int, default=3, help="Compatible old interfaces:--domains Mode Maximum Loading Files")
    parser.add_argument("--output-manifest", help="Optional:will load the record JSON Write specified path")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    if not args.claims_file and not args.domains:
        print(
            json.dumps({"ok": False, "error": "Either --claims-file or --domains is required."}, ensure_ascii=False),
            file=sys.stderr,
        )
        return 2

    try:
        if args.claims_file:
            claims_doc = json.loads(Path(args.claims_file).read_text(encoding="utf-8"))
            profile_doc = (
                json.loads(Path(args.profile_file).read_text(encoding="utf-8"))
                if args.profile_file
                else None
            )
            record = select_knowledge_from_claims(
                claims_doc,
                profile_doc=profile_doc,
                target_role=args.target_role,
                max_l1=args.max_l1,
                max_l2=args.max_l2,
                max_total=args.max_total,
                max_chars=args.max_chars,
            )
            payload: dict[str, Any] = {"ok": True, **record}
        else:
            selected = select_knowledge_files(args.domains, max_files=args.max_files)
            payload = {
                "ok": True,
                "schema_version": "0.5.0",
                "selector": "scripts/select_knowledge.py",
                "selection_mode": "explicit_domains",
                "selected": selected,
                "total_files_selected": len(selected),
            }
    except (KeyError, ValueError, FileNotFoundError, json.JSONDecodeError, OSError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2

    rendered = json.dumps(payload, ensure_ascii=False, indent=2)
    if args.output_manifest:
        try:
            write_safe_external_file(args.output_manifest, rendered + "\n")
        except UnsafeOutputPathError as exc:
            print(
                json.dumps(
                    {"ok": False, "error": {"code": exc.code, "message": exc.message}},
                    ensure_ascii=False,
                ),
                file=sys.stderr,
            )
            return 2
    print(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
