#!/usr/bin/env python3
"""Deterministic on-demand selector for knowledge/autonomous-driving/ modules.

Ensures Research Mode loads ONLY the relevant 1..max_files domain docs matching
candidate claims rather than loading the entire knowledge base unconditionally.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
KNOWLEDGE_DIR = REPO_ROOT / "knowledge" / "autonomous-driving"
INDEX_PATH = KNOWLEDGE_DIR / "index.json"


def load_knowledge_index(index_path: Path = INDEX_PATH) -> dict[str, Any]:
    return json.loads(index_path.read_text(encoding="utf-8"))


def select_knowledge_files(
    domain_ids: list[str],
    *,
    max_files: int = 3,
    index_path: Path = INDEX_PATH,
) -> list[dict[str, Any]]:
    """Select up to max_files unique knowledge modules preserving priority order."""
    if max_files <= 0:
        raise ValueError("max_files must be >= 1")

    index = load_knowledge_index(index_path)
    domain_map = {entry["domain_id"]: entry for entry in index["domains"]}
    knowledge_root = index_path.parent

    # Rank domains by frequency across claims while preserving first-seen order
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
                "domain_id": domain_id,
                "title": entry["title"],
                "relative_path": f"knowledge/autonomous-driving/{entry['file']}",
                "claim_hits": counts[domain_id],
            }
        )
    return selected


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="select_knowledge.py",
        description="按需选择命中候选人技术声明的领域知识文件（最多加载 max-files 个）。",
    )
    parser.add_argument("--domains", nargs="+", required=True, help="命中的 knowledge_domains 列表")
    parser.add_argument("--max-files", type=int, default=3, help="最多加载的知识文件数量（默认 3）")
    args = parser.parse_args(argv)

    try:
        selected = select_knowledge_files(args.domains, max_files=args.max_files)
    except (KeyError, ValueError, FileNotFoundError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2

    print(json.dumps({"ok": True, "selected": selected}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
