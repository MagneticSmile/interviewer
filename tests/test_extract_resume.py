"""Automated tests for scripts/extract_resume.py (Phase 1 + Phase 1.1 security & fallback hardening).

All candidate fixtures are 100% synthetic/fictional and created dynamically inside
temporary directories so zero real resumes or binary artifacts enter Git.
"""

from __future__ import annotations

import json
import math
import subprocess
import sys
import tempfile
import types
import unittest
import zipfile
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
SCRIPT_PATH = SCRIPTS_DIR / "extract_resume.py"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import extract_resume as er  # noqa: E402

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"

STYLES_XML = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="{W_NS}">
  <w:style w:type="paragraph" w:styleId="Heading1">
    <w:name w:val="heading 1"/>
    <w:pPr><w:outlineLvl w:val="0"/></w:pPr>
  </w:style>
  <w:style w:type="paragraph" w:styleId="CustomCNH2">
    <w:name w:val="标题 2"/>
  </w:style>
</w:styles>
"""


def build_docx(
    target: Path,
    body_xml: str,
    include_styles: bool = True,
    styles_xml_bytes: bytes | None = None,
    document_xml_bytes: bytes | None = None,
) -> Path:
    """Create a valid minimal .docx archive with the given <w:body> inner XML or raw bytes."""
    if document_xml_bytes is None:
        document_xml = (
            f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<w:document xmlns:w="{W_NS}"><w:body>{body_xml}</w:body></w:document>'
        )
        document_xml_bytes = document_xml.encode("utf-8")
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("word/document.xml", document_xml_bytes)
        if styles_xml_bytes is not None:
            zf.writestr("word/styles.xml", styles_xml_bytes)
        elif include_styles:
            zf.writestr("word/styles.xml", STYLES_XML.encode("utf-8"))
    return target


class TestDocxExtractionAndProvenance(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="interviewer_test_")
        self.tmp_dir = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_normal_chinese_docx_preserves_structure_and_stable_block_provenance(self) -> None:
        body_xml = """
        <w:p>
          <w:pPr><w:pStyle w:val="Heading1"/></w:pPr>
          <w:r><w:t>虚构候选人：林晓明 — 自动驾驶端到端规划算法工程师</w:t></w:r>
        </w:p>
        <w:p>
          <w:r><w:t>教育背景：测试理工大学 自动化硕士（2021 - 2024），熟悉 PyTorch &amp; iLQR 轨迹优化。</w:t></w:r>
        </w:p>
        <w:p>
          <w:pPr><w:pStyle w:val="CustomCNH2"/></w:pPr>
          <w:r><w:t>核心项目经历</w:t></w:r>
        </w:p>
        <w:p>
          <w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr></w:pPr>
          <w:r><w:t>设计端到端多模态轨迹规划模型，闭环碰撞率下降 32%。</w:t></w:r>
        </w:p>
        <w:p>
          <w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr></w:pPr>
          <w:r><w:t>结合 iLQR 安全护栏与增广拉格朗日约束，推理延迟 16ms。</w:t></w:r>
          <w:del><w:r><w:t>（已删除的修订草稿不应出现）</w:t></w:r></w:del>
        </w:p>
        <w:tbl>
          <w:tr>
            <w:tc><w:p><w:r><w:t>模块名称</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>核心技术栈</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>关键指标</w:t></w:r></w:p></w:tc>
          </w:tr>
          <w:tr>
            <w:tc><w:p><w:r><w:t>意图联合预测</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>Cross-Attention</w:t><w:tab/><w:t>Focal Loss</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>Cut-in 提前预警 0.6s</w:t></w:r></w:p></w:tc>
          </w:tr>
        </w:tbl>
        """
        docx_path = build_docx(self.tmp_dir / "虚构简历-林晓明-端到端算法工程师.docx", body_xml)
        result = er.extract_resume(docx_path)
        result_repeat = er.extract_resume(docx_path)

        self.assertTrue(result.ok)
        self.assertEqual(result.schema_version, er.SCHEMA_VERSION)
        self.assertEqual(result.parser, "docx_xml")
        self.assertEqual(result.warnings, [])
        self.assertEqual(result.stats["heading_count"], 2)
        self.assertEqual(result.stats["table_count"], 1)
        self.assertEqual(result.stats["block_count"], 6)

        # Stable deterministic block_ids and source provenance
        block_ids = [b["block_id"] for b in result.blocks]
        self.assertEqual(block_ids, ["blk_0001", "blk_0002", "blk_0003", "blk_0004", "blk_0005", "blk_0006"])
        self.assertEqual(block_ids, [b["block_id"] for b in result_repeat.blocks])
        self.assertEqual(result.blocks[0]["source"]["part"], "word/document.xml")
        self.assertEqual(result.blocks[0]["source"]["xpath"], "/w:document/w:body/w:p[1]")
        self.assertEqual(result.blocks[5]["source"]["element_type"], "table")
        self.assertEqual(result.blocks[5]["source"]["xpath"], "/w:document/w:body/w:tbl[1]")
        self.assertEqual(result.sections[0]["heading_block_id"], "blk_0001")
        self.assertEqual(result.sections[1]["block_ids"], ["blk_0003", "blk_0004", "blk_0005", "blk_0006"])

        self.assertIn("# 虚构候选人：林晓明 — 自动驾驶端到端规划算法工程师", result.text)
        self.assertIn("## 核心项目经历", result.text)
        self.assertIn("- 设计端到端多模态轨迹规划模型，闭环碰撞率下降 32%。", result.text)
        self.assertNotIn("已删除的修订草稿不应出现", result.text)
        self.assertIn("| 模块名称 | 核心技术栈 | 关键指标 |", result.text)
        self.assertEqual(result.tables[0][1][0], "意图联合预测")

    def test_docx_sdt_content_control_and_textbox_warning(self) -> None:
        body_xml = """
        <w:sdt>
          <w:sdtContent>
            <w:p><w:r><w:t>虚构候选人：陈测试，研究方向为自动驾驶端到端规划与轨迹优化控制，具有三年闭环仿真落地经验。</w:t></w:r></w:p>
          </w:sdtContent>
        </w:sdt>
        <w:p>
          <w:r>
            <w:drawing>
              <w:txbxContent>
                <w:p><w:r><w:t>技能特长：Python、C++、PyTorch、TensorRT、动态规划与轨迹优化。</w:t></w:r></w:p>
              </w:txbxContent>
            </w:drawing>
          </w:r>
        </w:p>
        """
        docx_path = build_docx(self.tmp_dir / "template_resume.docx", body_xml)
        result = er.extract_resume(docx_path)

        self.assertEqual(result.blocks[0]["source"]["container"], "sdt")
        self.assertEqual(result.blocks[1]["source"]["container"], "textbox")
        self.assertIn("TEXTBOX_CONTENT_EXTRACTED", [w.code for w in result.warnings])

    def test_empty_and_very_short_docx_emit_quality_warnings(self) -> None:
        empty_path = build_docx(self.tmp_dir / "empty.docx", "<w:p><w:r><w:t>   </w:t></w:r></w:p>")
        empty_res = er.extract_resume(empty_path)
        self.assertEqual(empty_res.text, "")
        self.assertIn("EMPTY_CONTENT", [w.code for w in empty_res.warnings])

        short_path = build_docx(self.tmp_dir / "short.docx", "<w:p><w:r><w:t>林晓明 简历</w:t></w:r></w:p>")
        short_res = er.extract_resume(short_path)
        self.assertIn("VERY_SHORT_CONTENT", [w.code for w in short_res.warnings])


class TestSecurityAndInputValidation(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="interviewer_sec_test_")
        self.tmp_dir = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_non_finite_and_invalid_max_size_mb_rejected(self) -> None:
        sample = build_docx(self.tmp_dir / "ok.docx", "<w:p><w:r><w:t>内容</w:t></w:r></w:p>")
        for bad_val in (math.nan, math.inf, -math.inf, 0.0, -5.0, True):
            with self.assertRaises(er.ResumeExtractionError) as ctx:
                er.extract_resume(sample, max_size_mb=bad_val)  # type: ignore[arg-type]
            self.assertEqual(ctx.exception.code, "INVALID_ARGUMENT")
            self.assertEqual(ctx.exception.exit_code, er.EXIT_INPUT_ERROR)

    def test_xxe_dtd_blocked_across_utf8_utf16le_utf16be_and_late_offset(self) -> None:
        xml_str = (
            '<?xml version="1.0" encoding="{enc}"?>'
            "{padding}"
            '<!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>'
            f'<w:document xmlns:w="{W_NS}"><w:body><w:p><w:r><w:t>&xxe;</w:t></w:r></w:p></w:body></w:document>'
        )

        # 1. UTF-8 with > 10KB leading comment padding (bypasses naive fixed-prefix byte scan)
        padded_utf8 = xml_str.format(enc="UTF-8", padding=f"<!-- {'A' * 10000} -->").encode("utf-8")
        # 2. UTF-16LE with BOM
        utf16le_bytes = xml_str.format(enc="UTF-16", padding="").encode("utf-16")
        # 3. UTF-16BE with BOM
        utf16be_bytes = b"\xfe\xff" + xml_str.format(enc="UTF-16BE", padding="").encode("utf-16-be")

        for idx, raw_bytes in enumerate((padded_utf8, utf16le_bytes, utf16be_bytes), start=1):
            path = build_docx(self.tmp_dir / f"xxe_{idx}.docx", "", document_xml_bytes=raw_bytes)
            with self.assertRaises(er.ResumeExtractionError) as ctx:
                er.extract_resume(path)
            self.assertEqual(ctx.exception.code, "SECURITY_ERROR", f"Case {idx} failed to block DTD")

    def test_styles_xml_security_error_is_never_swallowed(self) -> None:
        malicious_styles = (
            '<?xml version="1.0" encoding="UTF-16"?>'
            '<!DOCTYPE styles [<!ENTITY boom "AAAAAAAA">]>'
            f'<w:styles xmlns:w="{W_NS}"></w:styles>'
        ).encode("utf-16")
        path = build_docx(
            self.tmp_dir / "malicious_styles.docx",
            "<w:p><w:r><w:t>看似正常的简历正文内容，长度超过五十个字符用于测试 styles.xml 安全检查不会被静默吞掉。</w:t></w:r></w:p>",
            styles_xml_bytes=malicious_styles,
        )
        with self.assertRaises(er.ResumeExtractionError) as ctx:
            er.extract_resume(path)
        self.assertEqual(ctx.exception.code, "SECURITY_ERROR")

    def test_corrupted_styles_xml_degrades_gracefully_with_warning(self) -> None:
        path = build_docx(
            self.tmp_dir / "broken_styles.docx",
            "<w:p><w:pPr><w:pStyle w:val='Heading1'/></w:pPr><w:r><w:t>虚构候选人：赵六 — 端到端规控算法工程师</w:t></w:r></w:p>"
            "<w:p><w:r><w:t>具备丰富的自动驾驶端到端规划模型研发、闭环仿真评测及车载推理优化经验。</w:t></w:r></w:p>",
            styles_xml_bytes=b"<w:styles><unclosed>",
        )
        res = er.extract_resume(path)
        self.assertTrue(res.ok)
        self.assertIn("STYLES_PARSE_DEGRADED", [w.code for w in res.warnings])
        self.assertIn("# 虚构候选人：赵六", res.text)

    def test_missing_directory_extension_size_and_corrupted_docx_errors(self) -> None:
        with self.assertRaises(er.ResumeExtractionError) as ctx:
            er.extract_resume(self.tmp_dir / "missing.docx")
        self.assertEqual(ctx.exception.code, "FILE_NOT_FOUND")

        with self.assertRaises(er.ResumeExtractionError) as dir_ctx:
            er.extract_resume(self.tmp_dir)
        self.assertEqual(dir_ctx.exception.code, "NOT_A_FILE")

        pdf_file = self.tmp_dir / "fake.pdf"
        pdf_file.write_bytes(b"%PDF-1.4 dummy")
        with self.assertRaises(er.ResumeExtractionError) as pdf_ctx:
            er.extract_resume(pdf_file)
        self.assertEqual(pdf_ctx.exception.code, "UNSUPPORTED_EXTENSION")
        self.assertIn("PDF", pdf_ctx.exception.message)

        zero_file = self.tmp_dir / "zero.docx"
        zero_file.write_bytes(b"")
        with self.assertRaises(er.ResumeExtractionError) as zero_ctx:
            er.extract_resume(zero_file)
        self.assertEqual(zero_ctx.exception.code, "EMPTY_FILE")

        big_file = self.tmp_dir / "big.docx"
        big_file.write_bytes(b"x" * 2048)
        with self.assertRaises(er.ResumeExtractionError) as big_ctx:
            er.extract_resume(big_file, max_size_mb=0.001)
        self.assertEqual(big_ctx.exception.code, "FILE_TOO_LARGE")

        corrupt = self.tmp_dir / "corrupt.docx"
        corrupt.write_bytes(b"not a zip")
        with self.assertRaises(er.ResumeExtractionError) as corrupt_ctx:
            er.extract_resume(corrupt)
        self.assertEqual(corrupt_ctx.exception.code, "CORRUPTED_FILE")


class TestLegacyDocRecoverableFallbackChain(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="interviewer_doc_test_")
        self.tmp_dir = Path(self._tmp.name)
        self.dummy_doc = self.tmp_dir / "虚构候选人-旧版简历.doc"
        self.dummy_doc.write_bytes(b"\xd0\xcf\x11\xe0dummy binary doc content")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_no_backend_fails_cleanly_without_auto_installing(self) -> None:
        with (
            mock.patch.object(er.shutil, "which", return_value=None),
            mock.patch.object(er.importlib.util, "find_spec", return_value=None),
            mock.patch.object(er.subprocess, "run") as mock_run,
        ):
            with self.assertRaises(er.ResumeExtractionError) as ctx:
                er.extract_resume(self.dummy_doc)

        self.assertEqual(ctx.exception.code, "DOC_PARSER_UNAVAILABLE")
        self.assertEqual(ctx.exception.exit_code, er.EXIT_DEPENDENCY_ERROR)
        mock_run.assert_not_called()

    def test_libreoffice_uses_isolated_profile_and_resource_limiter(self) -> None:
        captured_cmd: list[str] = []
        captured_env: dict[str, str] = {}
        captured_preexec: list[object] = []

        def fake_which(name: str) -> str | None:
            return "/usr/bin/soffice" if name == "soffice" else None

        def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
            captured_cmd.extend(cmd)
            captured_env.update(kwargs.get("env", {}))  # type: ignore[arg-type]
            captured_preexec.append(kwargs.get("preexec_fn"))
            outdir = Path(cmd[cmd.index("--outdir") + 1])
            converted = outdir / f"{self.dummy_doc.stem}.docx"
            build_docx(
                converted,
                "<w:p><w:pPr><w:pStyle w:val='Heading1'/></w:pPr><w:r><w:t>虚构候选人：赵云峰 — 端到端规控算法工程师</w:t></w:r></w:p>"
                "<w:p><w:r><w:t>负责城市 NOA 端到端轨迹规划模型训练、多模态轨迹评分器设计、闭环仿真评测及车载 TensorRT 部署优化工作。</w:t></w:r></w:p>",
            )
            return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="", stderr="")

        with (
            mock.patch.object(er.shutil, "which", side_effect=fake_which),
            mock.patch.object(er.subprocess, "run", side_effect=fake_run),
        ):
            result = er.extract_resume(self.dummy_doc)

        self.assertTrue(result.ok)
        self.assertEqual(result.parser, "doc_libreoffice_docx")
        self.assertTrue(any(arg.startswith("-env:UserInstallation=file://") for arg in captured_cmd))
        self.assertIn("--nofirststartwizard", captured_cmd)
        self.assertIn("lo_profile", captured_env.get("HOME", ""))
        self.assertIsNotNone(captured_preexec[0])

    def test_recoverable_libreoffice_failure_falls_back_to_antiword(self) -> None:
        def fake_which(name: str) -> str | None:
            if name == "soffice":
                return "/usr/bin/soffice"
            if name == "antiword":
                return "/usr/bin/antiword"
            return None

        def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
            if cmd[0] == "/usr/bin/soffice":
                return subprocess.CompletedProcess(args=cmd, returncode=1, stdout="", stderr="soffice crashed")
            return subprocess.CompletedProcess(
                args=cmd,
                returncode=0,
                stdout="虚构候选人：周明远\n\n自动驾驶端到端规划工程师，主导多模态轨迹预测、闭环仿真与车载实时部署落地。",
                stderr="",
            )

        with (
            mock.patch.object(er.shutil, "which", side_effect=fake_which),
            mock.patch.object(er.subprocess, "run", side_effect=fake_run),
        ):
            result = er.extract_resume(self.dummy_doc)

        self.assertTrue(result.ok)
        self.assertEqual(result.parser, "doc_antiword")
        warning_codes = [w.code for w in result.warnings]
        self.assertIn("DOC_BACKEND_FALLBACK", warning_codes)
        self.assertIn("DOC_CONVERTER_LIMITED_STRUCTURE", warning_codes)
        self.assertEqual(result.blocks[0]["block_id"], "blk_0001")

    def test_all_doc_backends_failing_reports_aggregated_error(self) -> None:
        def fake_which(name: str) -> str | None:
            return f"/usr/bin/{name}" if name in {"antiword", "catdoc"} else None

        def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(args=cmd, returncode=1, stdout="", stderr="parse failed")

        with (
            mock.patch.object(er.shutil, "which", side_effect=fake_which),
            mock.patch.object(er.importlib.util, "find_spec", return_value=None),
            mock.patch.object(er.subprocess, "run", side_effect=fake_run),
        ):
            with self.assertRaises(er.ResumeExtractionError) as ctx:
                er.extract_resume(self.dummy_doc)

        self.assertEqual(ctx.exception.code, "DOC_EXTRACTION_FAILED")
        self.assertIn("antiword", ctx.exception.message)
        self.assertIn("catdoc", ctx.exception.message)

    def test_olefile_fallback_decodes_and_flags_high_garbled_ratio(self) -> None:
        fake_text = (
            "虚构候选人：孙若琳\x00\x07\r"
            "岗位：自动驾驶端到端感知与预测算法工程师，主导多视角 BEV 融合与交互意图预测。\r"
            + ("\ufffd" * 10)
        )
        encoded = fake_text.encode("utf-16-le")

        class FakeStream:
            def read(self) -> bytes:
                return encoded

        class FakeOleFileIO:
            def __init__(self, _path: str) -> None:
                pass

            def __enter__(self) -> "FakeOleFileIO":
                return self

            def __exit__(self, *args: object) -> None:
                return None

            def exists(self, name: str) -> bool:
                return name == "WordDocument"

            def openstream(self, _name: str) -> FakeStream:
                return FakeStream()

        fake_ole_mod = types.SimpleNamespace(isOleFile=lambda _p: True, OleFileIO=FakeOleFileIO)

        with (
            mock.patch.object(er.shutil, "which", return_value=None),
            mock.patch.object(er.importlib.util, "find_spec", return_value=object()),
            mock.patch.object(er.importlib, "import_module", return_value=fake_ole_mod),
        ):
            result = er.extract_resume(self.dummy_doc)

        self.assertEqual(result.parser, "doc_olefile_fallback")
        self.assertEqual(result.blocks[0]["source"]["part"], "WordDocument")
        warning_codes = [w.code for w in result.warnings]
        self.assertIn("DOC_OLE_FALLBACK", warning_codes)
        self.assertIn("HIGH_GARBLED_RATIO", warning_codes)


class TestCLIRegression(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="interviewer_cli_test_")
        self.tmp_dir = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_cli_backward_compatible_plain_text_and_json_modes(self) -> None:
        docx_path = build_docx(
            self.tmp_dir / "cli_sample.docx",
            "<w:p><w:pPr><w:pStyle w:val='Heading1'/></w:pPr><w:r><w:t>虚构候选人：吴明 — 自动驾驶端到端规划工程师</w:t></w:r></w:p>"
            "<w:p><w:r><w:t>专注于自动驾驶端到端规划模型、交互意图联合预测与动态规划轨迹搜索优化，具备完整的城市 NOA 闭环仿真与实车量产落地经验。</w:t></w:r></w:p>",
        )

        text_proc = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), str(docx_path)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(text_proc.returncode, 0, text_proc.stderr)
        self.assertEqual(text_proc.stderr, "")
        self.assertIn("# 虚构候选人：吴明", text_proc.stdout)

        json_proc = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), str(docx_path), "--format", "json"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(json_proc.returncode, 0, json_proc.stderr)
        payload = json.loads(json_proc.stdout)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["schema_version"], er.SCHEMA_VERSION)
        self.assertEqual(payload["blocks"][0]["block_id"], "blk_0001")
        self.assertEqual(payload["warnings"], [])

    def test_cli_rejects_nan_max_size_and_enforces_strict_mode(self) -> None:
        empty_docx = build_docx(self.tmp_dir / "empty_strict.docx", "<w:p/>")

        nan_proc = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), str(empty_docx), "--max-size-mb", "nan", "--format", "json"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(nan_proc.returncode, er.EXIT_INPUT_ERROR)
        self.assertEqual(json.loads(nan_proc.stdout)["error"]["code"], "INVALID_ARGUMENT")

        strict_proc = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), str(empty_docx), "--format", "json", "--strict"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(strict_proc.returncode, er.EXIT_RUNTIME_ERROR)
        self.assertFalse(json.loads(strict_proc.stdout)["ok"])


if __name__ == "__main__":
    unittest.main()
