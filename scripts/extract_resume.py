#!/usr/bin/env python3
"""Extract structured or plain-text content from .docx and .doc resume files.

Design principles (Interviewer V2 Phase 1):
- Zero mandatory third-party runtime dependencies for .docx (Python stdlib only).
- Preserve DOCX headings, paragraphs, list items, and tables in reading order.
- Deterministic fallback chain for legacy .doc (LibreOffice -> antiword -> catdoc
  -> optional olefile) with explicit failure feedback; NEVER auto-installs packages.
- Validate file existence, type, extension, size, and XML/ZIP safety.
- Support both backward-compatible plain text output and optional JSON output
  with explicit extraction quality warnings.

Usage:
    python3 scripts/extract_resume.py <path-to-resume.docx|doc>
    python3 scripts/extract_resume.py <path-to-resume.docx|doc> --format json
"""

from __future__ import annotations

import argparse
import importlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
W = f"{{{W_NS}}}"

SUPPORTED_EXTENSIONS = {".docx", ".doc"}
DEFAULT_MAX_SIZE_MB = 20.0
MAX_DECOMPRESSED_XML_BYTES = 50 * 1024 * 1024  # 50 MB zip-bomb guard
SUBPROCESS_TIMEOUT_SECONDS = 30
SHORT_CONTENT_THRESHOLD = 50
GARBLED_RATIO_THRESHOLD = 0.05

# Exit codes
EXIT_OK = 0
EXIT_RUNTIME_ERROR = 1
EXIT_INPUT_ERROR = 2
EXIT_DEPENDENCY_ERROR = 3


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
    blocks: list[dict[str, Any]] = field(default_factory=list)
    sections: list[dict[str, Any]] = field(default_factory=list)
    tables: list[list[list[str]]] = field(default_factory=list)
    stats: dict[str, int] = field(default_factory=dict)
    warnings: list[QualityWarning] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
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
    """Validate resume file existence, type, extension, and size constraints."""
    if max_size_mb <= 0:
        raise ResumeExtractionError(
            code="INVALID_ARGUMENT",
            message=f"max_size_mb 必须大于 0，当前值: {max_size_mb}",
            exit_code=EXIT_INPUT_ERROR,
        )

    path = Path(file_path)
    if not path.exists():
        raise ResumeExtractionError(
            code="FILE_NOT_FOUND",
            message=f"文件不存在: {path}",
            exit_code=EXIT_INPUT_ERROR,
        )
    if not path.is_file():
        raise ResumeExtractionError(
            code="NOT_A_FILE",
            message=f"路径不是普通文件: {path}",
            exit_code=EXIT_INPUT_ERROR,
        )

    ext = path.suffix.lower()
    if ext == ".pdf":
        raise ResumeExtractionError(
            code="UNSUPPORTED_EXTENSION",
            message=(
                f"本脚本不处理 PDF 文件（{path.name}）。"
                "请直接使用原生 PDF 读取工具读取，或先转换为 .docx。"
            ),
            exit_code=EXIT_INPUT_ERROR,
        )
    if ext not in SUPPORTED_EXTENSIONS:
        raise ResumeExtractionError(
            code="UNSUPPORTED_EXTENSION",
            message=(
                f"不支持的文件格式 '{ext or '(无扩展名)'}'（{path.name}）。"
                "仅支持 .docx 与 .doc 文件。"
            ),
            exit_code=EXIT_INPUT_ERROR,
        )

    try:
        file_size = path.stat().st_size
    except OSError as exc:
        raise ResumeExtractionError(
            code="IO_ERROR",
            message=f"无法读取文件元信息: {path} ({exc})",
            exit_code=EXIT_INPUT_ERROR,
        ) from exc

    if file_size == 0:
        raise ResumeExtractionError(
            code="EMPTY_FILE",
            message=f"文件大小为 0 字节，无法解析: {path.name}",
            exit_code=EXIT_INPUT_ERROR,
        )

    max_bytes = int(max_size_mb * 1024 * 1024)
    if file_size > max_bytes:
        size_mb = file_size / (1024 * 1024)
        raise ResumeExtractionError(
            code="FILE_TOO_LARGE",
            message=(
                f"文件体积过大（{size_mb:.2f} MB），超过安全上限 {max_size_mb:.1f} MB: {path.name}"
            ),
            exit_code=EXIT_INPUT_ERROR,
        )

    return path, ext, file_size


def _safe_parse_xml(raw_bytes: bytes, entry_name: str) -> ET.Element:
    """Safely parse XML bytes while rejecting DTD/entity expansion declarations."""
    head = raw_bytes[:4096].lstrip()
    if b"<!DOCTYPE" in head or b"<!ENTITY" in raw_bytes[:65536]:
        raise ResumeExtractionError(
            code="SECURITY_ERROR",
            message=f"检测到不安全的 XML DTD/ENTITY 声明（{entry_name}），已拒绝解析。",
            exit_code=EXIT_INPUT_ERROR,
        )
    try:
        return ET.fromstring(raw_bytes)
    except ET.ParseError as exc:
        raise ResumeExtractionError(
            code="CORRUPTED_FILE",
            message=f"文档内部 XML 损坏，无法解析（{entry_name}）: {exc}",
            exit_code=EXIT_RUNTIME_ERROR,
        ) from exc


def _read_zip_member_safely(zf: zipfile.ZipFile, member_name: str) -> bytes:
    """Read a zip entry with decompressed size cap to defend against zip bombs."""
    try:
        info = zf.getinfo(member_name)
    except KeyError as exc:
        raise ResumeExtractionError(
            code="CORRUPTED_FILE",
            message=f"无效的 .docx 文件：缺少必需部件 '{member_name}'。",
            exit_code=EXIT_RUNTIME_ERROR,
        ) from exc

    if info.file_size > MAX_DECOMPRESSED_XML_BYTES:
        raise ResumeExtractionError(
            code="DECOMPRESSED_SIZE_EXCEEDED",
            message=(
                f"文档内部部件 '{member_name}' 解压体积超过安全上限"
                f"（{MAX_DECOMPRESSED_XML_BYTES // (1024 * 1024)} MB）。"
            ),
            exit_code=EXIT_INPUT_ERROR,
        )

    try:
        data = zf.read(info)
    except (zipfile.BadZipFile, RuntimeError, OSError) as exc:
        raise ResumeExtractionError(
            code="CORRUPTED_FILE",
            message=f"读取 .docx 内部部件 '{member_name}' 失败，文件可能已损坏或加密: {exc}",
            exit_code=EXIT_RUNTIME_ERROR,
        ) from exc

    if len(data) > MAX_DECOMPRESSED_XML_BYTES:
        raise ResumeExtractionError(
            code="DECOMPRESSED_SIZE_EXCEEDED",
            message=f"文档内部部件 '{member_name}' 实际解压大小超过安全上限。",
            exit_code=EXIT_INPUT_ERROR,
        )
    return data


def _heading_level_from_name(name: str) -> int | None:
    """Detect heading level (1..6) from Word style ID or localized style name."""
    normalized = name.strip().lower()
    if not normalized:
        return None
    if normalized in {"title", "标题"}:
        return 1
    if normalized in {"subtitle", "副标题"}:
        return 2

    match = re.match(r"^(?:heading|标题|toc)\s*([1-6])$", normalized)
    if match:
        return int(match.group(1))
    return None


def _parse_styles_map(zf: zipfile.ZipFile) -> dict[str, int]:
    """Parse word/styles.xml (if present) to map styleId -> heading level (1..6)."""
    style_levels: dict[str, int] = {}
    if "word/styles.xml" not in zf.namelist():
        return style_levels

    try:
        raw = _read_zip_member_safely(zf, "word/styles.xml")
        root = _safe_parse_xml(raw, "word/styles.xml")
    except ResumeExtractionError:
        return style_levels

    for style_el in root.findall(f".//{W}style"):
        style_id = style_el.attrib.get(f"{W}styleId", "").strip()
        if not style_id:
            continue

        # 1. Check explicit outlineLvl inside style pPr
        outline_el = style_el.find(f"{W}pPr/{W}outlineLvl")
        if outline_el is not None:
            val = outline_el.attrib.get(f"{W}val", "")
            if val.isdigit():
                lvl = int(val) + 1
                if 1 <= lvl <= 6:
                    style_levels[style_id] = lvl
                    continue

        # 2. Check style name (e.g., "heading 1", "Title", "标题 1")
        name_el = style_el.find(f"{W}name")
        if name_el is not None:
            lvl = _heading_level_from_name(name_el.attrib.get(f"{W}val", ""))
            if lvl is not None:
                style_levels[style_id] = lvl
                continue

        # 3. Fallback to styleId itself
        lvl = _heading_level_from_name(style_id)
        if lvl is not None:
            style_levels[style_id] = lvl

    return style_levels


def _extract_paragraph_text(p_el: ET.Element, collect_textboxes: bool = False) -> tuple[str, list[str]]:
    """Extract text from a <w:p> element, ignoring <w:del> and optionally collecting textboxes."""
    parts: list[str] = []
    textbox_paragraphs: list[str] = []

    def walk(node: ET.Element) -> None:
        tag = node.tag
        # Skip deleted tracked-change content and non-display metadata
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
    # Normalize trailing spaces per line while keeping intentional internal breaks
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
            # Skip vertical merge continuation cells if empty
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


def _blocks_to_text_and_sections(
    blocks: list[dict[str, Any]],
) -> tuple[str, list[dict[str, Any]], list[list[list[str]]]]:
    """Render structured blocks into readable plain text, section tree, and tables list."""
    text_chunks: list[str] = []
    sections: list[dict[str, Any]] = []
    tables: list[list[list[str]]] = []
    current_section: dict[str, Any] | None = None

    for block in blocks:
        btype = block["type"]
        if btype == "heading":
            level = int(block.get("level", 1))
            heading_text = str(block["text"])
            prefix = "#" * min(max(level, 1), 6)
            text_chunks.append(f"{prefix} {heading_text}")
            current_section = {"title": heading_text, "level": level, "content": []}
            sections.append(current_section)
        elif btype == "list_item":
            item_text = str(block["text"])
            text_chunks.append(f"- {item_text}")
            if current_section is None:
                current_section = {"title": "", "level": 0, "content": []}
                sections.append(current_section)
            current_section["content"].append(f"- {item_text}")
        elif btype == "table":
            rows = block["rows"]
            tables.append(rows)
            md_table = _format_table_markdown(rows)
            if md_table:
                text_chunks.append(md_table)
                if current_section is None:
                    current_section = {"title": "", "level": 0, "content": []}
                    sections.append(current_section)
                current_section["content"].append(md_table)
        else:
            para_text = str(block["text"])
            text_chunks.append(para_text)
            if current_section is None:
                current_section = {"title": "", "level": 0, "content": []}
                sections.append(current_section)
            current_section["content"].append(para_text)

    return "\n\n".join(text_chunks).strip(), sections, tables


def _compute_stats(text: str, blocks: list[dict[str, Any]], tables: list[list[list[str]]]) -> dict[str, int]:
    non_ws = sum(1 for ch in text if not ch.isspace())
    heading_count = sum(1 for b in blocks if b["type"] == "heading")
    paragraph_count = sum(1 for b in blocks if b["type"] in {"paragraph", "list_item"})
    return {
        "char_count": len(text),
        "non_whitespace_char_count": non_ws,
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
                message="未提取到任何有效文字内容（文档可能为空，或为纯图片/扫描件）。",
            )
        )
        return warnings

    if non_ws_count < SHORT_CONTENT_THRESHOLD:
        warnings.append(
            QualityWarning(
                code="VERY_SHORT_CONTENT",
                severity="warning",
                message=(
                    f"提取出的有效字符数过少（仅 {non_ws_count} 字），"
                    "可能存在图片简历未识别或文档内容不完整。"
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
                    f"检测到较高比例的异常/乱码字符（{garbled_ratio:.1%}），"
                    "建议将原文档另存为标准 .docx 或 .pdf 后重新解析。"
                ),
            )
        )

    return warnings


def extract_docx(path: Path, file_size: int, parser_name: str = "docx_xml") -> ExtractionResult:
    """Extract headings, paragraphs, list items, and tables from a .docx file."""
    try:
        zf_ctx = zipfile.ZipFile(path, "r")
    except (zipfile.BadZipFile, OSError) as exc:
        raise ResumeExtractionError(
            code="CORRUPTED_FILE",
            message=f"无法打开 .docx 压缩包（文件可能损坏或并非真实 DOCX 格式）: {exc}",
            exit_code=EXIT_RUNTIME_ERROR,
        ) from exc

    with zf_ctx as zf:
        doc_bytes = _read_zip_member_safely(zf, "word/document.xml")
        root = _safe_parse_xml(doc_bytes, "word/document.xml")
        style_levels = _parse_styles_map(zf)

    body = root.find(f"{W}body")
    if body is None:
        raise ResumeExtractionError(
            code="CORRUPTED_FILE",
            message="无效的 .docx 文件：word/document.xml 中缺少 <w:body> 节点。",
            exit_code=EXIT_RUNTIME_ERROR,
        )

    blocks: list[dict[str, Any]] = []
    textbox_count = 0

    def process_container(container: ET.Element) -> None:
        nonlocal textbox_count
        for child in container:
            tag = child.tag
            if tag == f"{W}p":
                text, tb_lines = _extract_paragraph_text(child, collect_textboxes=True)
                if text:
                    heading_level, is_list_item = _detect_paragraph_meta(child, style_levels)
                    if heading_level is not None:
                        blocks.append({"type": "heading", "level": heading_level, "text": text})
                    elif is_list_item:
                        blocks.append({"type": "list_item", "text": text})
                    else:
                        blocks.append({"type": "paragraph", "text": text})
                if tb_lines:
                    textbox_count += len(tb_lines)
                    for tb_line in tb_lines:
                        blocks.append({"type": "paragraph", "text": tb_line})
            elif tag == f"{W}tbl":
                rows = _extract_table_rows(child)
                if rows:
                    blocks.append({"type": "table", "rows": rows})
            elif tag == f"{W}sdt":
                sdt_content = child.find(f"{W}sdtContent")
                if sdt_content is not None:
                    process_container(sdt_content)

    process_container(body)

    rendered_text, sections, tables = _blocks_to_text_and_sections(blocks)
    base_warnings: list[QualityWarning] = []
    if textbox_count > 0:
        base_warnings.append(
            QualityWarning(
                code="TEXTBOX_CONTENT_EXTRACTED",
                severity="info",
                message=(
                    f"检测到并提取了 {textbox_count} 段 Word 文本框内容，"
                    "其阅读顺序可能与原始排版略有差异。"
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


def _plain_text_to_blocks(text: str) -> list[dict[str, Any]]:
    """Split plain text from external converters into paragraph blocks."""
    paragraphs = [p.strip() for p in re.split(r"\n{2,}", text.replace("\r\n", "\n")) if p.strip()]
    return [{"type": "paragraph", "text": p} for p in paragraphs]


def _extract_doc_via_libreoffice(path: Path, file_size: int, soffice_bin: str) -> ExtractionResult:
    """Convert legacy .doc to .docx in an isolated temp directory via LibreOffice."""
    with tempfile.TemporaryDirectory(prefix="e2e_doc_conv_") as tmp_dir:
        cmd = [
            soffice_bin,
            "--headless",
            "--norestore",
            "--convert-to",
            "docx",
            "--outdir",
            tmp_dir,
            str(path),
        ]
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
                message=f"调用 LibreOffice 转换 .doc 失败: {exc}",
                exit_code=EXIT_RUNTIME_ERROR,
            ) from exc

        converted = Path(tmp_dir) / f"{path.stem}.docx"
        if proc.returncode != 0 or not converted.exists():
            stderr_msg = (proc.stderr or proc.stdout or "").strip()
            raise ResumeExtractionError(
                code="DOC_CONVERSION_FAILED",
                message=f"LibreOffice 转换 .doc 失败（退出码 {proc.returncode}）: {stderr_msg}",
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
            message=f"调用 {tool_name} 解析 .doc 失败: {exc}",
            exit_code=EXIT_RUNTIME_ERROR,
        ) from exc

    if proc.returncode != 0:
        stderr_msg = (proc.stderr or "").strip()
        raise ResumeExtractionError(
            code="CORRUPTED_FILE",
            message=f"{tool_name} 无法解析 .doc 文件（退出码 {proc.returncode}）: {stderr_msg}",
            exit_code=EXIT_RUNTIME_ERROR,
        )

    cleaned_text = proc.stdout.replace("\r\n", "\n").strip()
    blocks = _plain_text_to_blocks(cleaned_text)
    rendered_text, sections, tables = _blocks_to_text_and_sections(blocks)
    base_warnings = [
        QualityWarning(
            code="DOC_CONVERTER_LIMITED_STRUCTURE",
            severity="warning",
            message=(
                f"已通过系统工具 {tool_name} 解析旧版 .doc，复杂表格或标题层级可能被展平。"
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
                message=f"文件不是有效的旧版 OLE2 .doc 文件（可能已损坏或实为其他格式改名）: {path.name}",
                exit_code=EXIT_RUNTIME_ERROR,
            )
        with olefile.OleFileIO(str(path)) as ole:
            if not ole.exists("WordDocument"):
                raise ResumeExtractionError(
                    code="CORRUPTED_FILE",
                    message=f"OLE 容器中缺少 WordDocument 流，无法按 .doc 解析: {path.name}",
                    exit_code=EXIT_RUNTIME_ERROR,
                )
            data = ole.openstream("WordDocument").read()
    except ResumeExtractionError:
        raise
    except Exception as exc:
        raise ResumeExtractionError(
            code="CORRUPTED_FILE",
            message=f"读取旧版 .doc OLE 流失败: {exc}",
            exit_code=EXIT_RUNTIME_ERROR,
        ) from exc

    decoded = data.decode("utf-16-le", errors="ignore")
    clean = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", decoded)
    clean = clean.replace("\r\n", "\n").replace("\r", "\n")
    clean = re.sub(r"\n{3,}", "\n\n", clean).strip()

    blocks = _plain_text_to_blocks(clean)
    rendered_text, sections, tables = _blocks_to_text_and_sections(blocks)
    base_warnings = [
        QualityWarning(
            code="DOC_OLE_FALLBACK",
            severity="warning",
            message=(
                "当前环境未安装 LibreOffice/antiword/catdoc，已降级为 olefile 原始流解码："
                "不保留段落与表格结构，且可能残留少量控制或乱码片段。"
                "建议将简历转换为 .docx 或 .pdf 后重新解析。"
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
    """Extract legacy binary .doc via deterministic fallback chain without runtime installs."""
    soffice_bin = shutil.which("soffice") or shutil.which("libreoffice")
    if soffice_bin:
        return _extract_doc_via_libreoffice(path, file_size, soffice_bin)

    antiword_bin = shutil.which("antiword")
    if antiword_bin:
        return _extract_doc_via_cli_tool(path, file_size, "antiword", [antiword_bin, "-m", "UTF-8.txt", str(path)])

    catdoc_bin = shutil.which("catdoc")
    if catdoc_bin:
        return _extract_doc_via_cli_tool(path, file_size, "catdoc", [catdoc_bin, "-d", "utf-8", str(path)])

    if importlib.util.find_spec("olefile") is not None:
        return _extract_doc_via_olefile(path, file_size)

    raise ResumeExtractionError(
        code="DOC_PARSER_UNAVAILABLE",
        message=(
            f"无法解析旧版二进制 .doc 文件（{path.name}）：当前环境缺少可用解析后端"
            "（未检测到 libreoffice/soffice、antiword、catdoc，且未安装可选 Python 依赖 olefile）。"
            "本脚本禁止运行时自动安装依赖。请采取以下任一方案：\n"
            "1. 将 .doc 文件另存为 .docx 或 .pdf 后重新读取（推荐，保真度最高）；\n"
            "2. 安装系统转换工具（libreoffice 或 antiword）；\n"
            "3. 显式安装可选依赖：pip install -e \".[doc]\"（提供基础降级解析）。"
        ),
        exit_code=EXIT_DEPENDENCY_ERROR,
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
        message=f"不支持的扩展名: {ext}",
        exit_code=EXIT_INPUT_ERROR,
    )


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="extract_resume.py",
        description="从 .docx 或 .doc 简历中提取结构化内容或纯文本。",
    )
    parser.add_argument(
        "path",
        help="简历文件路径（支持 .docx / .doc；PDF 请使用原生 PDF 读取工具）",
    )
    parser.add_argument(
        "--format",
        choices=("text", "json"),
        default="text",
        help="输出格式：text（默认，向后兼容纯文本）或 json（结构化块、表格、统计与质量告警）",
    )
    parser.add_argument(
        "--max-size-mb",
        type=float,
        default=DEFAULT_MAX_SIZE_MB,
        help=f"允许的最大文件体积（MB，默认 {DEFAULT_MAX_SIZE_MB}）",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="严格模式：出现高危解析质量告警（如空内容或高乱码率）时返回非零退出码",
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
                "ok": False,
                "source_path": str(args.path),
                "error": {
                    "code": "UNEXPECTED_ERROR",
                    "message": f"解析过程发生未预期异常: {exc}",
                },
            }
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            print(f"[ERROR] UNEXPECTED_ERROR: 解析过程发生未预期异常: {exc}", file=sys.stderr)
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
