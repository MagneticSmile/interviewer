#!/usr/bin/env python3
"""Extract structured or plain-text content from .docx and .doc resume files.

Design principles (Interviewer V0.5 / Phase 1.1 hardened):
- Zero mandatory third-party runtime dependencies for .docx (Python stdlib only).
- Encoding-agnostic XML security defense using xml.parsers.expat handlers
  (blocks DTD, ENTITY, notation, and external entity refs across UTF-8/UTF-16/UTF-32).
- Never silently swallows security or size errors in word/styles.xml.
- Preserve DOCX headings, paragraphs, list items, and tables with stable block_id
  and structured source provenance metadata.
- Recoverable fallback chain for legacy .doc (LibreOffice with a temporary per-run
  user profile & resource limits -> antiword -> catdoc -> optional olefile);
  NEVER auto-installs packages at runtime.
- Strict input validation rejecting non-finite max_size_mb (NaN/Inf), missing files,
  oversized files, and unsupported formats.
- Backward-compatible plain text CLI + schema-versioned structured JSON output.

Usage:
    python3 scripts/extract_resume.py <path-to-resume.docx|doc>
    python3 scripts/extract_resume.py <path-to-resume.docx|doc> --format json
"""

from __future__ import annotations

import argparse
import importlib
import importlib.util
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable
from xml.etree import ElementTree as ET
from xml.parsers import expat

try:
    import resource
except ImportError:  # pragma: no cover - non-POSIX platforms
    resource = None  # type: ignore[assignment]

SCHEMA_VERSION = "0.5.0"
W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
W = f"{{{W_NS}}}"

SUPPORTED_EXTENSIONS = {".docx", ".doc"}
DEFAULT_MAX_SIZE_MB = 20.0
MAX_DECOMPRESSED_XML_BYTES = 50 * 1024 * 1024  # 50 MB zip-bomb guard
SUBPROCESS_TIMEOUT_SECONDS = 30
LIBREOFFICE_CPU_LIMIT_SECONDS = 30
LIBREOFFICE_MAX_FSIZE_BYTES = 50 * 1024 * 1024
SHORT_CONTENT_THRESHOLD = 50
GARBLED_RATIO_THRESHOLD = 0.05

# Exit codes
EXIT_OK = 0
EXIT_RUNTIME_ERROR = 1
EXIT_INPUT_ERROR = 2
EXIT_DEPENDENCY_ERROR = 3

NON_RECOVERABLE_ERROR_CODES = {
    "SECURITY_ERROR",
    "DECOMPRESSED_SIZE_EXCEEDED",
    "FILE_NOT_FOUND",
    "NOT_A_FILE",
    "UNSUPPORTED_EXTENSION",
    "EMPTY_FILE",
    "FILE_TOO_LARGE",
    "INVALID_ARGUMENT",
}


class ResumeExtractionError(Exception):
    """Structured extraction error with machine-readable code and CLI exit code."""

    def __init__(self, code: str, message: str, exit_code: int = EXIT_RUNTIME_ERROR) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.exit_code = exit_code


@dataclass
class QualityWarning:
    code: str
    severity: str  # "info" | "warning" | "high"
    message: str


@dataclass
class ExtractionResult:
    ok: bool
    source_path: str
    file_name: str
    extension: str
    file_size_bytes: int
    parser: str
    text: str
    schema_version: str = SCHEMA_VERSION
    blocks: list[dict[str, Any]] = field(default_factory=list)
    sections: list[dict[str, Any]] = field(default_factory=list)
    tables: list[list[list[str]]] = field(default_factory=list)
    stats: dict[str, int] = field(default_factory=dict)
    warnings: list[QualityWarning] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "ok": self.ok,
            "source_path": self.source_path,
            "file_name": self.file_name,
            "extension": self.extension,
            "file_size_bytes": self.file_size_bytes,
            "parser": self.parser,
            "text": self.text,
            "blocks": self.blocks,
            "sections": self.sections,
            "tables": self.tables,
            "stats": self.stats,
            "warnings": [asdict(w) for w in self.warnings],
        }


def validate_input_file(file_path: str | Path, max_size_mb: float = DEFAULT_MAX_SIZE_MB) -> tuple[Path, str, int]:
    """Validate resume file existence, type, extension, and finite size constraints."""
    if isinstance(max_size_mb, bool) or not isinstance(max_size_mb, (int, float)):
        raise ResumeExtractionError(
            code="INVALID_ARGUMENT",
            message=f"max_size_mb It has to be positive.,Current value [p]: {max_size_mb!r}",
            exit_code=EXIT_INPUT_ERROR,
        )
    if not math.isfinite(max_size_mb) or max_size_mb <= 0:
        raise ResumeExtractionError(
            code="INVALID_ARGUMENT",
            message=f"max_size_mb It has to be positive.(Reject NaN/Inf/Inactive),Current value [p]: {max_size_mb}",
            exit_code=EXIT_INPUT_ERROR,
        )

    path = Path(file_path)
    if not path.exists():
        raise ResumeExtractionError(
            code="FILE_NOT_FOUND",
            message=f"File does not exist: {path}",
            exit_code=EXIT_INPUT_ERROR,
        )
    if not path.is_file():
        raise ResumeExtractionError(
            code="NOT_A_FILE",
            message=f"Path is not a normal file: {path}",
            exit_code=EXIT_INPUT_ERROR,
        )

    ext = path.suffix.lower()
    if ext == ".pdf":
        raise ResumeExtractionError(
            code="UNSUPPORTED_EXTENSION",
            message=(
                f"This script is not processed PDF Documentation({path.name})."
                "Please use the original. PDF Read Tool Read,or convert first to .docx."
            ),
            exit_code=EXIT_INPUT_ERROR,
        )
    if ext not in SUPPORTED_EXTENSIONS:
        raise ResumeExtractionError(
            code="UNSUPPORTED_EXTENSION",
            message=(
                f"Unsupported File Format '{ext or '(No extension)'}'({path.name})."
                "Support only .docx with .doc Documentation."
            ),
            exit_code=EXIT_INPUT_ERROR,
        )

    try:
        file_size = path.stat().st_size
    except OSError as exc:
        raise ResumeExtractionError(
            code="IO_ERROR",
            message=f"Could not close temporary folder: %s: {path} ({exc})",
            exit_code=EXIT_INPUT_ERROR,
        ) from exc

    if file_size == 0:
        raise ResumeExtractionError(
            code="EMPTY_FILE",
            message=f"File Size 0 Bytes,Unable to parse: {path.name}",
            exit_code=EXIT_INPUT_ERROR,
        )

    max_bytes = int(max_size_mb * 1024 * 1024)
    if file_size > max_bytes:
        size_mb = file_size / (1024 * 1024)
        raise ResumeExtractionError(
            code="FILE_TOO_LARGE",
            message=(
                f"It's too big.({size_mb:.2f} MB),Over the security ceiling {max_size_mb:.1f} MB: {path.name}"
            ),
            exit_code=EXIT_INPUT_ERROR,
        )

    return path, ext, file_size


def _safe_parse_xml(raw_bytes: bytes, entry_name: str) -> ET.Element:
    """Safely parse XML bytes across all XML encodings, blocking DTD/ENTITY declarations.

    Uses xml.parsers.expat event handlers prior to building the ElementTree so
    UTF-8, UTF-16LE/BE, UTF-32, and declarations at arbitrary byte offsets are
    reliably intercepted before any entity expansion can occur.
    """
    security_reason: list[str] = []

    def _forbid(kind: str) -> Callable[..., Any]:
        def _handler(*_args: Any) -> int:
            security_reason.append(kind)
            raise ResumeExtractionError(
                code="SECURITY_ERROR",
                message=f"Unsafe detected. XML {kind} Statement({entry_name}),Parsing denied.",
                exit_code=EXIT_INPUT_ERROR,
            )

        return _handler

    scanner = expat.ParserCreate()
    scanner.SetParamEntityParsing(expat.XML_PARAM_ENTITY_PARSING_NEVER)
    scanner.StartDoctypeDeclHandler = _forbid("DOCTYPE")
    scanner.EntityDeclHandler = _forbid("ENTITY")
    scanner.UnparsedEntityDeclHandler = _forbid("UNPARSED_ENTITY")
    scanner.NotationDeclHandler = _forbid("NOTATION")
    scanner.ExternalEntityRefHandler = _forbid("EXTERNAL_ENTITY_REF")

    try:
        scanner.Parse(raw_bytes, True)
    except ResumeExtractionError:
        raise
    except expat.ExpatError as exc:
        if security_reason:
            raise ResumeExtractionError(
                code="SECURITY_ERROR",
                message=f"Unsafe detected. XML {security_reason[0]} Statement({entry_name}),Parsing denied.",
                exit_code=EXIT_INPUT_ERROR,
            ) from exc
        raise ResumeExtractionError(
            code="CORRUPTED_FILE",
            message=f"Internal Document XML Damage,Unable to parse({entry_name}): {exc}",
            exit_code=EXIT_RUNTIME_ERROR,
        ) from exc

    try:
        return ET.fromstring(raw_bytes)
    except ET.ParseError as exc:
        raise ResumeExtractionError(
            code="CORRUPTED_FILE",
            message=f"Internal Document XML Damage,Unable to parse({entry_name}): {exc}",
            exit_code=EXIT_RUNTIME_ERROR,
        ) from exc


def _read_zip_member_safely(zf: zipfile.ZipFile, member_name: str) -> bytes:
    """Read a zip entry with decompressed size cap to defend against zip bombs."""
    try:
        info = zf.getinfo(member_name)
    except KeyError as exc:
        raise ResumeExtractionError(
            code="CORRUPTED_FILE",
            message=f"Invalid .docx Documentation:Missing essential parts '{member_name}'.",
            exit_code=EXIT_RUNTIME_ERROR,
        ) from exc

    if info.file_size > MAX_DECOMPRESSED_XML_BYTES:
        raise ResumeExtractionError(
            code="DECOMPRESSED_SIZE_EXCEEDED",
            message=(
                f"Internal Part of Document '{member_name}' Pressure size exceeded safety limit"
                f"({MAX_DECOMPRESSED_XML_BYTES // (1024 * 1024)} MB)."
            ),
            exit_code=EXIT_INPUT_ERROR,
        )

    try:
        data = zf.read(info)
    except (zipfile.BadZipFile, RuntimeError, OSError) as exc:
        raise ResumeExtractionError(
            code="CORRUPTED_FILE",
            message=f"Read .docx Internal Widget '{member_name}' Failed,The file may be corrupted or encrypted: {exc}",
            exit_code=EXIT_RUNTIME_ERROR,
        ) from exc

    if len(data) > MAX_DECOMPRESSED_XML_BYTES:
        raise ResumeExtractionError(
            code="DECOMPRESSED_SIZE_EXCEEDED",
            message=f"Internal Part of Document '{member_name}' Actual decompression in excess of safety limit.",
            exit_code=EXIT_INPUT_ERROR,
        )
    return data


def _heading_level_from_name(name: str) -> int | None:
    """Detect heading level (1..6) from Word style ID or localized style name."""
    normalized = name.strip().lower()
    if not normalized:
        return None
    if normalized == "title":
        return 1
    if normalized == "title 2":
        return 2
    if normalized in {"subtitle", "subheading"}:
        return 2

    match = re.match(r"^(?:heading|Title|toc)\s*([1-6])$", normalized)
    if match:
        return int(match.group(1))
    return None


def _parse_styles_map(zf: zipfile.ZipFile) -> tuple[dict[str, int], list[QualityWarning]]:
    """Parse word/styles.xml (if present) to map styleId -> heading level (1..6).

    Security and size-limit errors are NEVER swallowed; non-security XML corruption
    in styles.xml degrades gracefully with an explicit warning.
    """
    style_levels: dict[str, int] = {}
    warnings: list[QualityWarning] = []
    if "word/styles.xml" not in zf.namelist():
        return style_levels, warnings

    try:
        raw = _read_zip_member_safely(zf, "word/styles.xml")
        root = _safe_parse_xml(raw, "word/styles.xml")
    except ResumeExtractionError as exc:
        if exc.code in NON_RECOVERABLE_ERROR_CODES:
            raise
        warnings.append(
            QualityWarning(
                code="STYLES_PARSE_DEGRADED",
                severity="warning",
                message=f"word/styles.xml Parsing failed,Downgraded to Style Based ID Infer Title Level: {exc.message}",
            )
        )
        return style_levels, warnings

    for style_el in root.findall(f".//{W}style"):
        style_id = style_el.attrib.get(f"{W}styleId", "").strip()
        if not style_id:
            continue

        outline_el = style_el.find(f"{W}pPr/{W}outlineLvl")
        if outline_el is not None:
            val = outline_el.attrib.get(f"{W}val", "")
            if val.isdigit():
                lvl = int(val) + 1
                if 1 <= lvl <= 6:
                    style_levels[style_id] = lvl
                    continue

        name_el = style_el.find(f"{W}name")
        if name_el is not None:
            lvl = _heading_level_from_name(name_el.attrib.get(f"{W}val", ""))
            if lvl is not None:
                style_levels[style_id] = lvl
                continue

        lvl = _heading_level_from_name(style_id)
        if lvl is not None:
            style_levels[style_id] = lvl

    return style_levels, warnings


def _extract_paragraph_text(p_el: ET.Element, collect_textboxes: bool = False) -> tuple[str, list[str]]:
    """Extract text from a <w:p> element, ignoring <w:del> and optionally collecting textboxes."""
    parts: list[str] = []
    textbox_paragraphs: list[str] = []

    def walk(node: ET.Element) -> None:
        tag = node.tag
        if tag in {f"{W}del", f"{W}pPr", f"{W}rPr", f"{W}bookmarkStart", f"{W}bookmarkEnd"}:
            return
        if tag == f"{W}txbxContent":
            if collect_textboxes:
                for sub_p in node.findall(f"{W}p"):
                    sub_text, _ = _extract_paragraph_text(sub_p, collect_textboxes=False)
                    if sub_text:
                        textbox_paragraphs.append(sub_text)
            return
        if tag == f"{W}t":
            if node.text:
                parts.append(node.text)
            return
        if tag == f"{W}tab":
            parts.append("\t")
            return
        if tag in {f"{W}br", f"{W}cr"}:
            parts.append("\n")
            return
        if tag == f"{W}noBreakHyphen":
            parts.append("-")
            return
        for child in node:
            walk(child)

    for child in p_el:
        walk(child)

    text = "".join(parts)
    lines = [line.strip() for line in text.splitlines()]
    cleaned = "\n".join(line for line in lines if line).strip()
    return cleaned, textbox_paragraphs


def _detect_paragraph_meta(p_el: ET.Element, style_levels: dict[str, int]) -> tuple[int | None, bool]:
    """Return (heading_level, is_list_item) for a <w:p> element."""
    p_pr = p_el.find(f"{W}pPr")
    if p_pr is None:
        return None, False

    heading_level: int | None = None
    outline_el = p_pr.find(f"{W}outlineLvl")
    if outline_el is not None:
        val = outline_el.attrib.get(f"{W}val", "")
        if val.isdigit():
            lvl = int(val) + 1
            if 1 <= lvl <= 6:
                heading_level = lvl

    if heading_level is None:
        style_el = p_pr.find(f"{W}pStyle")
        if style_el is not None:
            style_id = style_el.attrib.get(f"{W}val", "").strip()
            if style_id in style_levels:
                heading_level = style_levels[style_id]
            else:
                heading_level = _heading_level_from_name(style_id)

    is_list_item = p_pr.find(f"{W}numPr") is not None and heading_level is None
    return heading_level, is_list_item


def _extract_table_rows(tbl_el: ET.Element) -> list[list[str]]:
    """Extract 2D string rows from a <w:tbl> element, handling nested paragraphs."""
    rows: list[list[str]] = []
    for tr in tbl_el.findall(f"{W}tr"):
        row_cells: list[str] = []
        for tc in tr.findall(f"{W}tc"):
            v_merge = tc.find(f"{W}tcPr/{W}vMerge")
            cell_lines: list[str] = []
            for child in tc:
                if child.tag == f"{W}p":
                    p_text, tb_lines = _extract_paragraph_text(child, collect_textboxes=True)
                    if p_text:
                        cell_lines.append(p_text)
                    cell_lines.extend(tb_lines)
                elif child.tag == f"{W}tbl":
                    nested_rows = _extract_table_rows(child)
                    for nr in nested_rows:
                        joined = " / ".join(c for c in nr if c)
                        if joined:
                            cell_lines.append(joined)
            cell_text = " ".join(cell_lines).replace("\n", " ").strip()
            if v_merge is not None and v_merge.attrib.get(f"{W}val") != "restart" and not cell_text:
                row_cells.append("")
            else:
                row_cells.append(cell_text)
        if any(cell for cell in row_cells):
            rows.append(row_cells)
    return rows


def _format_table_markdown(rows: list[list[str]]) -> str:
    """Format extracted table rows into a readable Markdown pipe table."""
    if not rows:
        return ""
    col_count = max(len(r) for r in rows)
    normalized = [r + [""] * (col_count - len(r)) for r in rows]

    def escape_cell(cell: str) -> str:
        return cell.replace("|", "\\|").strip()

    lines = ["| " + " | ".join(escape_cell(c) for c in normalized[0]) + " |"]
    if len(normalized) > 1:
        lines.append("| " + " | ".join("---" for _ in range(col_count)) + " |")
        for row in normalized[1:]:
            lines.append("| " + " | ".join(escape_cell(c) for c in row) + " |")
    return "\n".join(lines)


def _assign_block_ids(blocks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Assign deterministic sequential block_id (blk_0001, blk_0002, ...) to blocks."""
    result: list[dict[str, Any]] = []
    for idx, block in enumerate(blocks, start=1):
        enriched = dict(block)
        enriched["block_id"] = f"blk_{idx:04d}"
        if "source" in enriched and isinstance(enriched["source"], dict):
            source_copy = dict(enriched["source"])
            source_copy["order"] = idx
            enriched["source"] = source_copy
        result.append(enriched)
    return result


def _blocks_to_text_and_sections(
    blocks: list[dict[str, Any]],
) -> tuple[str, list[dict[str, Any]], list[list[list[str]]]]:
    """Render structured blocks into readable plain text, section tree with block_ids, and tables list."""
    text_chunks: list[str] = []
    sections: list[dict[str, Any]] = []
    tables: list[list[list[str]]] = []
    current_section: dict[str, Any] | None = None

    for block in blocks:
        btype = block["type"]
        bid = str(block["block_id"])
        if btype == "heading":
            level = int(block.get("level", 1))
            heading_text = str(block["text"])
            prefix = "#" * min(max(level, 1), 6)
            text_chunks.append(f"{prefix} {heading_text}")
            current_section = {
                "title": heading_text,
                "level": level,
                "heading_block_id": bid,
                "block_ids": [bid],
                "content": [],
            }
            sections.append(current_section)
        elif btype == "list_item":
            item_text = str(block["text"])
            text_chunks.append(f"- {item_text}")
            if current_section is None:
                current_section = {
                    "title": "",
                    "level": 0,
                    "heading_block_id": None,
                    "block_ids": [],
                    "content": [],
                }
                sections.append(current_section)
            current_section["block_ids"].append(bid)
            current_section["content"].append(f"- {item_text}")
        elif btype == "table":
            rows = block["rows"]
            tables.append(rows)
            md_table = _format_table_markdown(rows)
            if md_table:
                text_chunks.append(md_table)
                if current_section is None:
                    current_section = {
                        "title": "",
                        "level": 0,
                        "heading_block_id": None,
                        "block_ids": [],
                        "content": [],
                    }
                    sections.append(current_section)
                current_section["block_ids"].append(bid)
                current_section["content"].append(md_table)
        else:
            para_text = str(block["text"])
            text_chunks.append(para_text)
            if current_section is None:
                current_section = {
                    "title": "",
                    "level": 0,
                    "heading_block_id": None,
                    "block_ids": [],
                    "content": [],
                }
                sections.append(current_section)
            current_section["block_ids"].append(bid)
            current_section["content"].append(para_text)

    return "\n\n".join(text_chunks).strip(), sections, tables


def _compute_stats(text: str, blocks: list[dict[str, Any]], tables: list[list[list[str]]]) -> dict[str, int]:
    non_ws = sum(1 for ch in text if not ch.isspace())
    heading_count = sum(1 for b in blocks if b["type"] == "heading")
    paragraph_count = sum(1 for b in blocks if b["type"] in {"paragraph", "list_item"})
    return {
        "char_count": len(text),
        "non_whitespace_char_count": non_ws,
        "block_count": len(blocks),
        "paragraph_count": paragraph_count,
        "heading_count": heading_count,
        "table_count": len(tables),
    }


def _evaluate_quality_warnings(
    text: str,
    base_warnings: list[QualityWarning],
) -> list[QualityWarning]:
    """Analyze extracted text for empty content, very short text, or garbled artifacts."""
    warnings = list(base_warnings)
    non_ws_chars = [ch for ch in text if not ch.isspace()]
    non_ws_count = len(non_ws_chars)

    if non_ws_count == 0:
        warnings.append(
            QualityWarning(
                code="EMPTY_CONTENT",
                severity="high",
                message="No valid text extracted(Document may be empty,Or a pure picture./Scan).",
            )
        )
        return warnings

    if non_ws_count < SHORT_CONTENT_THRESHOLD:
        warnings.append(
            QualityWarning(
                code="VERY_SHORT_CONTENT",
                severity="warning",
                message=(
                    f"Too few active characters extracted(Only {non_ws_count} Word),"
                    "There may be photo biographical information unrecognized or incomplete document contents."
                ),
            )
        )

    suspicious = 0
    for ch in non_ws_chars:
        code = ord(ch)
        if ch == "\ufffd" or (0xE000 <= code <= 0xF8FF) or (code < 0x20) or (0x7F <= code <= 0x9F):
            suspicious += 1

    garbled_ratio = suspicious / non_ws_count
    if garbled_ratio > GARBLED_RATIO_THRESHOLD:
        warnings.append(
            QualityWarning(
                code="HIGH_GARBLED_RATIO",
                severity="high",
                message=(
                    f"A higher percentage of anomalies detected/Uncoded Character({garbled_ratio:.1%}),"
                    "Suggest saving the original document as a standard .docx or .pdf Resolved after."
                ),
            )
        )

    return warnings


def extract_docx(path: Path, file_size: int, parser_name: str = "docx_xml") -> ExtractionResult:
    """Extract headings, paragraphs, list items, and tables from a .docx file with provenance."""
    try:
        zf_ctx = zipfile.ZipFile(path, "r")
    except (zipfile.BadZipFile, OSError) as exc:
        raise ResumeExtractionError(
            code="CORRUPTED_FILE",
            message=f"Unable to open .docx Compressor Package(The file may be damaged or not true DOCX Format): {exc}",
            exit_code=EXIT_RUNTIME_ERROR,
        ) from exc

    with zf_ctx as zf:
        doc_bytes = _read_zip_member_safely(zf, "word/document.xml")
        root = _safe_parse_xml(doc_bytes, "word/document.xml")
        style_levels, style_warnings = _parse_styles_map(zf)

    body = root.find(f"{W}body")
    if body is None:
        raise ResumeExtractionError(
            code="CORRUPTED_FILE",
            message="Invalid .docx Documentation:word/document.xml Missing <w:body> Nodes.",
            exit_code=EXIT_RUNTIME_ERROR,
        )

    raw_blocks: list[dict[str, Any]] = []
    textbox_count = 0
    counters = {"p": 0, "tbl": 0, "sdt": 0, "tb": 0}

    def process_container(container: ET.Element, container_name: str, xpath_prefix: str) -> None:
        nonlocal textbox_count
        local_counts = {"p": 0, "tbl": 0, "sdt": 0}
        for child in container:
            tag = child.tag
            if tag == f"{W}p":
                local_counts["p"] += 1
                counters["p"] += 1
                xpath = f"{xpath_prefix}/w:p[{local_counts['p']}]"
                text, tb_lines = _extract_paragraph_text(child, collect_textboxes=True)
                if text:
                    heading_level, is_list_item = _detect_paragraph_meta(child, style_levels)
                    source_meta = {
                        "part": "word/document.xml",
                        "container": container_name,
                        "element_type": "heading" if heading_level is not None else ("list_item" if is_list_item else "paragraph"),
                        "xpath": xpath,
                        "paragraph_index": counters["p"],
                    }
                    if heading_level is not None:
                        raw_blocks.append(
                            {"type": "heading", "level": heading_level, "text": text, "source": source_meta}
                        )
                    elif is_list_item:
                        raw_blocks.append({"type": "list_item", "text": text, "source": source_meta})
                    else:
                        raw_blocks.append({"type": "paragraph", "text": text, "source": source_meta})
                if tb_lines:
                    textbox_count += len(tb_lines)
                    for tb_idx, tb_line in enumerate(tb_lines, start=1):
                        counters["tb"] += 1
                        raw_blocks.append(
                            {
                                "type": "paragraph",
                                "text": tb_line,
                                "source": {
                                    "part": "word/document.xml",
                                    "container": "textbox",
                                    "element_type": "textbox_paragraph",
                                    "xpath": f"{xpath}//w:txbxContent/w:p[{tb_idx}]",
                                    "textbox_index": counters["tb"],
                                },
                            }
                        )
            elif tag == f"{W}tbl":
                local_counts["tbl"] += 1
                counters["tbl"] += 1
                xpath = f"{xpath_prefix}/w:tbl[{local_counts['tbl']}]"
                rows = _extract_table_rows(child)
                if rows:
                    col_count = max(len(r) for r in rows)
                    raw_blocks.append(
                        {
                            "type": "table",
                            "rows": rows,
                            "source": {
                                "part": "word/document.xml",
                                "container": container_name,
                                "element_type": "table",
                                "xpath": xpath,
                                "table_index": counters["tbl"],
                                "row_count": len(rows),
                                "col_count": col_count,
                            },
                        }
                    )
            elif tag == f"{W}sdt":
                local_counts["sdt"] += 1
                counters["sdt"] += 1
                sdt_content = child.find(f"{W}sdtContent")
                if sdt_content is not None:
                    process_container(
                        sdt_content,
                        "sdt",
                        f"{xpath_prefix}/w:sdt[{local_counts['sdt']}]/w:sdtContent",
                    )

    process_container(body, "body", "/w:document/w:body")

    blocks = _assign_block_ids(raw_blocks)
    rendered_text, sections, tables = _blocks_to_text_and_sections(blocks)
    base_warnings: list[QualityWarning] = list(style_warnings)
    if textbox_count > 0:
        base_warnings.append(
            QualityWarning(
                code="TEXTBOX_CONTENT_EXTRACTED",
                severity="info",
                message=(
                    f"It's been detected and extracted. {textbox_count} Paragraph Word Text Box Contents,"
                    "The reading order may differ slightly from the original layout."
                ),
            )
        )

    warnings = _evaluate_quality_warnings(rendered_text, base_warnings)
    stats = _compute_stats(rendered_text, blocks, tables)

    return ExtractionResult(
        ok=True,
        source_path=str(path),
        file_name=path.name,
        extension=path.suffix.lower(),
        file_size_bytes=file_size,
        parser=parser_name,
        text=rendered_text,
        blocks=blocks,
        sections=sections,
        tables=tables,
        stats=stats,
        warnings=warnings,
    )


def _plain_text_to_blocks(text: str, part_name: str, container: str = "stream") -> list[dict[str, Any]]:
    """Split plain text from external converters into provenance-tagged paragraph blocks."""
    paragraphs = [p.strip() for p in re.split(r"\n{2,}", text.replace("\r\n", "\n")) if p.strip()]
    raw_blocks = [
        {
            "type": "paragraph",
            "text": p,
            "source": {
                "part": part_name,
                "container": container,
                "element_type": "paragraph",
                "paragraph_index": idx,
            },
        }
        for idx, p in enumerate(paragraphs, start=1)
    ]
    return _assign_block_ids(raw_blocks)


def _make_subprocess_resource_limiter(cpu_seconds: int, max_fsize_bytes: int) -> Callable[[], None] | None:
    """Create a POSIX preexec_fn applying CPU and file-size resource limits safely."""
    if resource is None or os.name != "posix":
        return None

    def _apply_limits() -> None:
        for limit_const, cap in (
            (resource.RLIMIT_CPU, cpu_seconds),
            (resource.RLIMIT_FSIZE, max_fsize_bytes),
        ):
            try:
                soft, hard = resource.getrlimit(limit_const)
                if hard == resource.RLIM_INFINITY or cap < hard:
                    new_hard = hard if hard != resource.RLIM_INFINITY else cap
                    new_soft = min(cap, new_hard)
                    resource.setrlimit(limit_const, (new_soft, new_hard))
                elif soft == resource.RLIM_INFINITY or cap < soft:
                    resource.setrlimit(limit_const, (cap, hard))
            except (ValueError, OSError):
                # Some hardened containers disallow lowering or modifying specific rlimits
                continue

    return _apply_limits


def _extract_doc_via_libreoffice(path: Path, file_size: int, soffice_bin: str) -> ExtractionResult:
    """Convert legacy .doc to .docx in an isolated temp directory with isolated user profile."""
    with tempfile.TemporaryDirectory(prefix="e2e_doc_conv_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        profile_dir = tmp_path / "lo_profile"
        profile_dir.mkdir(parents=True, exist_ok=True)
        out_dir = tmp_path / "out"
        out_dir.mkdir(parents=True, exist_ok=True)

        cmd = [
            soffice_bin,
            "--headless",
            "--norestore",
            "--nofirststartwizard",
            "--nodefault",
            "--nolockcheck",
            f"-env:UserInstallation={profile_dir.as_uri()}",
            "--convert-to",
            "docx",
            "--outdir",
            str(out_dir),
            str(path),
        ]
        env = dict(os.environ)
        env["HOME"] = str(profile_dir)
        env["TMPDIR"] = str(tmp_path)

        limiter = _make_subprocess_resource_limiter(
            LIBREOFFICE_CPU_LIMIT_SECONDS, LIBREOFFICE_MAX_FSIZE_BYTES
        )

        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=SUBPROCESS_TIMEOUT_SECONDS,
                env=env,
                preexec_fn=limiter,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ResumeExtractionError(
                code="DOC_CONVERSION_FAILED",
                message=f"Call LibreOffice Convert .doc Failed: {exc}",
                exit_code=EXIT_RUNTIME_ERROR,
            ) from exc

        converted = out_dir / f"{path.stem}.docx"
        if proc.returncode != 0 or not converted.exists():
            stderr_msg = (proc.stderr or proc.stdout or "").strip()
            raise ResumeExtractionError(
                code="DOC_CONVERSION_FAILED",
                message=f"LibreOffice Convert .doc Failed(Exit Code {proc.returncode}): {stderr_msg}",
                exit_code=EXIT_RUNTIME_ERROR,
            )

        result = extract_docx(converted, converted.stat().st_size, parser_name="doc_libreoffice_docx")
        result.source_path = str(path)
        result.file_name = path.name
        result.extension = ".doc"
        result.file_size_bytes = file_size
        return result


def _extract_doc_via_cli_tool(
    path: Path,
    file_size: int,
    tool_name: str,
    cmd: list[str],
) -> ExtractionResult:
    """Extract legacy .doc plain text using antiword or catdoc."""
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=SUBPROCESS_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ResumeExtractionError(
            code="DOC_CONVERSION_FAILED",
            message=f"Call {tool_name} Parsing .doc Failed: {exc}",
            exit_code=EXIT_RUNTIME_ERROR,
        ) from exc

    if proc.returncode != 0:
        stderr_msg = (proc.stderr or "").strip()
        raise ResumeExtractionError(
            code="DOC_CONVERSION_FAILED",
            message=f"{tool_name} Unable to parse .doc Documentation(Exit Code {proc.returncode}): {stderr_msg}",
            exit_code=EXIT_RUNTIME_ERROR,
        )

    cleaned_text = proc.stdout.replace("\r\n", "\n").strip()
    blocks = _plain_text_to_blocks(cleaned_text, part_name=f"{tool_name}_stdout", container="cli_output")
    rendered_text, sections, tables = _blocks_to_text_and_sections(blocks)
    base_warnings = [
        QualityWarning(
            code="DOC_CONVERTER_LIMITED_STRUCTURE",
            severity="warning",
            message=(
                f"Through System Tool {tool_name} Parsing old versions .doc,Complex tables or title levels may be evened."
            ),
        )
    ]
    warnings = _evaluate_quality_warnings(rendered_text, base_warnings)
    stats = _compute_stats(rendered_text, blocks, tables)
    return ExtractionResult(
        ok=True,
        source_path=str(path),
        file_name=path.name,
        extension=".doc",
        file_size_bytes=file_size,
        parser=f"doc_{tool_name}",
        text=rendered_text,
        blocks=blocks,
        sections=sections,
        tables=tables,
        stats=stats,
        warnings=warnings,
    )


def _extract_doc_via_olefile(path: Path, file_size: int) -> ExtractionResult:
    """Best-effort OLE2 WordDocument stream decoding using pre-installed optional olefile.

    Never auto-installs dependencies at runtime.
    """
    olefile = importlib.import_module("olefile")

    try:
        if not olefile.isOleFile(str(path)):
            raise ResumeExtractionError(
                code="CORRUPTED_FILE",
                message=f"File is not a valid old version OLE2 .doc Documentation(Possible damage or actual change of name in other formats): {path.name}",
                exit_code=EXIT_RUNTIME_ERROR,
            )
        with olefile.OleFileIO(str(path)) as ole:
            if not ole.exists("WordDocument"):
                raise ResumeExtractionError(
                    code="CORRUPTED_FILE",
                    message=f"OLE Missing containers WordDocument Stream,Unable to press .doc Parsing: {path.name}",
                    exit_code=EXIT_RUNTIME_ERROR,
                )
            data = ole.openstream("WordDocument").read()
    except ResumeExtractionError:
        raise
    except Exception as exc:
        raise ResumeExtractionError(
            code="CORRUPTED_FILE",
            message=f"Read old versions .doc OLE Stream Failed: {exc}",
            exit_code=EXIT_RUNTIME_ERROR,
        ) from exc

    decoded = data.decode("utf-16-le", errors="ignore")
    clean = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", decoded)
    clean = clean.replace("\r\n", "\n").replace("\r", "\n")
    clean = re.sub(r"\n{3,}", "\n\n", clean).strip()

    blocks = _plain_text_to_blocks(clean, part_name="WordDocument", container="ole_stream")
    rendered_text, sections, tables = _blocks_to_text_and_sections(blocks)
    base_warnings = [
        QualityWarning(
            code="DOC_OLE_FALLBACK",
            severity="warning",
            message=(
                "downgraded to olefile Original Flow decode:Do not keep paragraph and table structure,and possibly left with a small amount of control or rags.."
                "Proposal to convert curriculum vitae to .docx or .pdf Resolved after."
            ),
        )
    ]
    warnings = _evaluate_quality_warnings(rendered_text, base_warnings)
    stats = _compute_stats(rendered_text, blocks, tables)

    return ExtractionResult(
        ok=True,
        source_path=str(path),
        file_name=path.name,
        extension=".doc",
        file_size_bytes=file_size,
        parser="doc_olefile_fallback",
        text=rendered_text,
        blocks=blocks,
        sections=sections,
        tables=tables,
        stats=stats,
        warnings=warnings,
    )


def extract_doc(path: Path, file_size: int) -> ExtractionResult:
    """Extract legacy binary .doc via recoverable fallback chain without runtime installs."""
    backends: list[tuple[str, Callable[[], ExtractionResult]]] = []

    soffice_bin = shutil.which("soffice") or shutil.which("libreoffice")
    if soffice_bin:
        backends.append(("libreoffice", lambda b=soffice_bin: _extract_doc_via_libreoffice(path, file_size, b)))

    antiword_bin = shutil.which("antiword")
    if antiword_bin:
        backends.append(
            (
                "antiword",
                lambda b=antiword_bin: _extract_doc_via_cli_tool(
                    path, file_size, "antiword", [b, "-m", "UTF-8.txt", str(path)]
                ),
            )
        )

    catdoc_bin = shutil.which("catdoc")
    if catdoc_bin:
        backends.append(
            (
                "catdoc",
                lambda b=catdoc_bin: _extract_doc_via_cli_tool(
                    path, file_size, "catdoc", [b, "-d", "utf-8", str(path)]
                ),
            )
        )

    if importlib.util.find_spec("olefile") is not None:
        backends.append(("olefile", lambda: _extract_doc_via_olefile(path, file_size)))

    if not backends:
        raise ResumeExtractionError(
            code="DOC_PARSER_UNAVAILABLE",
            message=(
                f"Could not parse old binary .doc Documentation({path.name}):The current environment lacks the available resolution backend"
                "(Not detected libreoffice/soffice,antiword,catdoc,and is not installed Python Dependency olefile)."
                "Auto-install dependency when this script prohibits running.Please take any of the following options::\n"
                "1. Will .doc Save File As .docx or .pdf Read After(Recommendations,Maximum authenticity);\n"
                "2. Install system conversion tool(libreoffice or antiword);\n"
                "3. Organisation:pip install -e \".[doc]\"(Provide basic downscaling)."
            ),
            exit_code=EXIT_DEPENDENCY_ERROR,
        )

    failures: list[tuple[str, str]] = []
    for name, runner in backends:
        try:
            result = runner()
        except ResumeExtractionError as exc:
            if exc.code in NON_RECOVERABLE_ERROR_CODES:
                raise
            failures.append((name, f"{exc.code}: {exc.message}"))
            continue

        if failures:
            failed_summary = "; ".join(f"{b}({reason})" for b, reason in failures)
            result.warnings.insert(
                0,
                QualityWarning(
                    code="DOC_BACKEND_FALLBACK",
                    severity="warning",
                    message=f"High Priority .doc Backend execution failed,Auto downgraded to {name}.Failed Record: {failed_summary}",
                ),
            )
        return result

    details = " | ".join(f"{b} -> {reason}" for b, reason in failures)
    raise ResumeExtractionError(
        code="DOC_EXTRACTION_FAILED",
        message=(
            f"All available old versions .doc Failed to parse backends({path.name})."
            f"Try Recording: {details}.Suggest Save Document As .docx or .pdf Try again after."
        ),
        exit_code=EXIT_RUNTIME_ERROR,
    )


def extract_resume(file_path: str | Path, max_size_mb: float = DEFAULT_MAX_SIZE_MB) -> ExtractionResult:
    """Validate and extract resume content from a .docx or .doc file."""
    path, ext, file_size = validate_input_file(file_path, max_size_mb=max_size_mb)
    if ext == ".docx":
        return extract_docx(path, file_size)
    if ext == ".doc":
        return extract_doc(path, file_size)
    raise ResumeExtractionError(
        code="UNSUPPORTED_EXTENSION",
        message=f"Unsupported Extensions: {ext}",
        exit_code=EXIT_INPUT_ERROR,
    )


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="extract_resume.py",
        description="From .docx or .doc Extract structured content or plain text from curriculum vitae.",
    )
    parser.add_argument(
        "path",
        help="Path to curriculum vitae file(Support .docx / .doc;PDF Use original PDF Read Tool)",
    )
    parser.add_argument(
        "--format",
        choices=("text", "json"),
        default="text",
        help="Output Format:text(Default,Backwards Compatible Plain Text)or json(Structure blocks,Trace,Table,Statistics and quality alerts)",
    )
    parser.add_argument(
        "--max-size-mb",
        type=float,
        default=DEFAULT_MAX_SIZE_MB,
        help=f"Maximum permissible file volume(MB,Limited positive,Default {DEFAULT_MAX_SIZE_MB})",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Strict Mode:High-risk analysis quality alert.(Like empty content or high-intensity.)Returns non-zero exit code",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    try:
        result = extract_resume(args.path, max_size_mb=args.max_size_mb)
    except ResumeExtractionError as exc:
        if args.format == "json":
            payload = {
                "schema_version": SCHEMA_VERSION,
                "ok": False,
                "source_path": str(args.path),
                "error": {
                    "code": exc.code,
                    "message": exc.message,
                },
            }
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            print(f"[ERROR] {exc.code}: {exc.message}", file=sys.stderr)
        return exc.exit_code
    except Exception as exc:  # Defensive catch-all so CLI never crashes with raw traceback
        if args.format == "json":
            payload = {
                "schema_version": SCHEMA_VERSION,
                "ok": False,
                "source_path": str(args.path),
                "error": {
                    "code": "UNEXPECTED_ERROR",
                    "message": f"Unexpected anomalies in the resolution process: {exc}",
                },
            }
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            print(f"[ERROR] UNEXPECTED_ERROR: Unexpected anomalies in the resolution process: {exc}", file=sys.stderr)
        return EXIT_RUNTIME_ERROR

    has_high_warning = any(w.severity == "high" for w in result.warnings)

    if args.format == "json":
        payload = result.to_dict()
        if args.strict and has_high_warning:
            payload["ok"] = False
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        for warning in result.warnings:
            print(f"[WARN] {warning.code}: {warning.message}", file=sys.stderr)
        print(result.text)

    if args.strict and has_high_warning:
        return EXIT_RUNTIME_ERROR
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
