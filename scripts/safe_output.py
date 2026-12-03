#!/usr/bin/env python3
"""Deterministic safe output path resolution and atomic file writer.

Guarantees:
- Candidate reports/exams are NEVER written inside the Skill repository directory
  (even via relative path traversal or symlinks).
- Filenames are deterministically sanitized against illegal path/control chars.
- Existing files are never silently overwritten (supports suffix numbering or error).
- Writes are atomic via temporary file + os.replace in the destination directory.

Usage:
    python3 scripts/safe_output.py --output-dir /tmp/out --candidate-name 林晓明 --role 端到端算法工程师 --mode quick --dry-run
    python3 scripts/safe_output.py --output-dir /tmp/out --candidate-name 林晓明 --role 端到端算法工程师 --mode research --input-file report.md
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from pathlib import Path

SKILL_REPO_ROOT = Path(__file__).resolve().parent.parent

MODE_PREFIXES = {
    "quick": "面试考题",
    "research": "面试研究报告",
}

ILLEGAL_FILENAME_CHARS_RE = re.compile(r'[\\/:*?"<>|\x00-\x1f\x7f\s]+')
RESERVED_WINDOWS_NAMES = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


class UnsafeOutputPathError(Exception):
    """Raised when an output path violates repository isolation or safety rules."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def sanitize_filename_segment(value: str, fallback: str, max_length: int = 48) -> str:
    """Clean a single filename segment so it cannot contain path separators or traversal."""
    cleaned = ILLEGAL_FILENAME_CHARS_RE.sub("", value or "")
    cleaned = cleaned.replace("..", "").strip(".-_")
    if not cleaned or cleaned.upper() in RESERVED_WINDOWS_NAMES:
        return fallback
    return cleaned[:max_length]


def build_report_filename(
    candidate_name: str,
    role: str,
    mode: str = "quick",
    extension: str = ".md",
) -> str:
    """Build deterministic filename: 面试考题-{姓名}-{岗位}.md or 面试研究报告-{姓名}-{岗位}.md."""
    if mode not in MODE_PREFIXES:
        raise UnsafeOutputPathError(
            code="INVALID_MODE",
            message=f"不支持的输出模式 '{mode}'，可选值: {', '.join(sorted(MODE_PREFIXES))}",
        )
    ext = extension if extension.startswith(".") else f".{extension}"
    if not re.fullmatch(r"\.[A-Za-z0-9]{1,8}", ext):
        raise UnsafeOutputPathError(
            code="INVALID_EXTENSION",
            message=f"非法输出扩展名: {extension!r}",
        )

    prefix = MODE_PREFIXES[mode]
    safe_name = sanitize_filename_segment(candidate_name, fallback="候选人")
    safe_role = sanitize_filename_segment(role, fallback="端到端算法工程师")
    return f"{prefix}-{safe_name}-{safe_role}{ext}"


def _is_within_directory(target: Path, base: Path) -> bool:
    """Return True if resolved target is equal to or inside resolved base."""
    try:
        target.resolve().relative_to(base.resolve())
        return True
    except ValueError:
        return False


def _validate_external_path(path: Path, repo_root: Path) -> Path:
    resolved = path.resolve()
    if _is_within_directory(resolved, repo_root):
        raise UnsafeOutputPathError(
            code="FORBIDDEN_REPO_WRITE",
            message=f"候选人中间产物与报告不得写入 Skill 仓库目录内: {resolved}",
        )
    return resolved


def resolve_safe_output_path(
    output_dir: str | Path,
    candidate_name: str,
    role: str,
    *,
    mode: str = "quick",
    conflict: str = "suffix",
    extension: str = ".md",
    skill_repo_root: Path | None = None,
) -> Path:
    """Resolve and validate a safe destination path outside the Skill repository."""
    if conflict not in {"suffix", "error"}:
        raise UnsafeOutputPathError(
            code="INVALID_CONFLICT_POLICY",
            message=f"不支持的冲突处理策略 '{conflict}'，可选值: suffix, error",
        )

    repo_root = (skill_repo_root or SKILL_REPO_ROOT).resolve()
    raw_dir = Path(output_dir)

    if raw_dir.exists() and not raw_dir.is_dir():
        raise UnsafeOutputPathError(
            code="OUTPUT_DIR_NOT_A_DIRECTORY",
            message=f"输出目录路径不是文件夹: {raw_dir}",
        )

    resolved_dir = raw_dir.resolve()
    if _is_within_directory(resolved_dir, repo_root):
        raise UnsafeOutputPathError(
            code="FORBIDDEN_REPO_WRITE",
            message=(
                f"出于候选人隐私保护，严禁将报告写入 Skill 仓库目录内: {resolved_dir} "
                f"（仓库根目录: {repo_root}）。请指定仓库外的输出目录。"
            ),
        )

    filename = build_report_filename(candidate_name, role, mode=mode, extension=extension)
    candidate_path = (resolved_dir / filename).resolve()

    if not _is_within_directory(candidate_path, resolved_dir):
        raise UnsafeOutputPathError(
            code="PATH_TRAVERSAL_BLOCKED",
            message=f"检测到路径穿越风险，已拒绝目标路径: {candidate_path}",
        )
    if _is_within_directory(candidate_path, repo_root):
        raise UnsafeOutputPathError(
            code="FORBIDDEN_REPO_WRITE",
            message=f"目标文件路径落入 Skill 仓库目录内，已拒绝: {candidate_path}",
        )

    if not candidate_path.exists() and not candidate_path.is_symlink():
        return candidate_path

    if conflict == "error":
        raise UnsafeOutputPathError(
            code="OUTPUT_ALREADY_EXISTS",
            message=f"目标文件已存在且策略为禁止覆盖: {candidate_path}",
        )

    stem = candidate_path.stem
    suffix = candidate_path.suffix
    for idx in range(2, 1000):
        numbered = (resolved_dir / f"{stem}-{idx}{suffix}").resolve()
        if not numbered.exists() and not numbered.is_symlink():
            return numbered

    raise UnsafeOutputPathError(
        code="TOO_MANY_CONFLICTS",
        message=f"同名文件过多（超过 999 个），请手动清理输出目录: {resolved_dir}",
    )


def write_safe_output(
    content: str,
    output_dir: str | Path,
    candidate_name: str,
    role: str,
    *,
    mode: str = "quick",
    conflict: str = "suffix",
    extension: str = ".md",
    skill_repo_root: Path | None = None,
) -> Path:
    """Resolve safe path and write UTF-8 content atomically outside the Skill repo."""
    target_path = resolve_safe_output_path(
        output_dir=output_dir,
        candidate_name=candidate_name,
        role=role,
        mode=mode,
        conflict=conflict,
        extension=extension,
        skill_repo_root=skill_repo_root,
    )
    repo_root = (skill_repo_root or SKILL_REPO_ROOT).resolve()
    resolved_dir = _validate_external_path(target_path.parent, repo_root)
    resolved_dir.mkdir(parents=True, exist_ok=True)
    resolved_dir = _validate_external_path(resolved_dir, repo_root)

    fd, tmp_name = tempfile.mkstemp(
        prefix=".tmp_interviewer_",
        suffix=target_path.suffix,
        dir=str(resolved_dir),
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(content)
            fh.flush()
            os.fsync(fh.fileno())
        candidate = target_path
        for idx in range(1, 1000):
            if idx > 1:
                candidate = target_path.with_name(f"{target_path.stem}-{idx}{target_path.suffix}")
            try:
                _validate_external_path(candidate, repo_root)
                os.link(tmp_name, candidate)
                break
            except FileExistsError:
                if conflict == "error":
                    raise UnsafeOutputPathError(
                        code="OUTPUT_ALREADY_EXISTS",
                        message=f"目标文件已存在且策略为禁止覆盖: {candidate}",
                    )
        else:
            raise UnsafeOutputPathError(
                code="TOO_MANY_CONFLICTS",
                message=f"同名文件过多（超过 999 个），请手动清理输出目录: {resolved_dir}",
            )
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise

    os.unlink(tmp_name)
    return candidate


def write_safe_external_file(
    path: str | Path,
    content: str,
    *,
    skill_repo_root: Path | None = None,
) -> Path:
    """Atomically publish a caller-named intermediate artifact outside the Skill repo."""
    repo_root = (skill_repo_root or SKILL_REPO_ROOT).resolve()
    requested = Path(path)
    if requested.name in {"", ".", ".."}:
        raise UnsafeOutputPathError(
            code="INVALID_OUTPUT_PATH",
            message=f"输出文件路径缺少有效文件名: {path}",
        )
    parent = _validate_external_path(requested.parent, repo_root)
    parent.mkdir(parents=True, exist_ok=True)
    parent = _validate_external_path(parent, repo_root)
    target = _validate_external_path(parent / requested.name, repo_root)

    fd, tmp_name = tempfile.mkstemp(prefix=".tmp_interviewer_", dir=str(parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(content)
            fh.flush()
            os.fsync(fh.fileno())
        try:
            os.link(tmp_name, target)
        except FileExistsError as exc:
            raise UnsafeOutputPathError(
                code="OUTPUT_ALREADY_EXISTS",
                message=f"目标文件已存在，拒绝覆盖: {target}",
            ) from exc
    finally:
        try:
            os.unlink(tmp_name)
        except FileNotFoundError:
            pass

    return target


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="safe_output.py",
        description="安全解析并原子写入候选人面试考题/研究报告（禁止写入 Skill 仓库）。",
    )
    parser.add_argument("--output-dir", required=True, help="输出目录（必须位于 Skill 仓库之外）")
    parser.add_argument("--candidate-name", default="", help="候选人姓名")
    parser.add_argument("--role", default="", help="目标岗位")
    parser.add_argument("--mode", choices=("quick", "research"), default="quick", help="输出模式")
    parser.add_argument("--conflict", choices=("suffix", "error"), default="suffix", help="重名冲突策略")
    parser.add_argument("--extension", default=".md", help="输出文件扩展名（默认 .md）")
    parser.add_argument("--input-file", help="待写入的内容文件路径；不提供且非 --dry-run 时从 stdin 读取")
    parser.add_argument("--dry-run", action="store_true", help="仅校验并输出目标安全路径，不写入文件")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    try:
        if args.dry_run:
            target = resolve_safe_output_path(
                output_dir=args.output_dir,
                candidate_name=args.candidate_name,
                role=args.role,
                mode=args.mode,
                conflict=args.conflict,
                extension=args.extension,
            )
            print(json.dumps({"ok": True, "dry_run": True, "output_path": str(target)}, ensure_ascii=False))
            return 0

        if args.input_file:
            content = Path(args.input_file).read_text(encoding="utf-8")
        else:
            content = sys.stdin.read()

        written = write_safe_output(
            content=content,
            output_dir=args.output_dir,
            candidate_name=args.candidate_name,
            role=args.role,
            mode=args.mode,
            conflict=args.conflict,
            extension=args.extension,
        )
        print(json.dumps({"ok": True, "dry_run": False, "output_path": str(written)}, ensure_ascii=False))
        return 0
    except UnsafeOutputPathError as exc:
        print(
            json.dumps({"ok": False, "error": {"code": exc.code, "message": exc.message}}, ensure_ascii=False),
            file=sys.stderr,
        )
        return 2
    except OSError as exc:
        print(
            json.dumps({"ok": False, "error": {"code": "IO_ERROR", "message": str(exc)}}, ensure_ascii=False),
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
