"""Automated tests for scripts/extract_resume.py and Phase 1 repo invariants.

All candidate fixtures are 100% synthetic/fictional and created dynamically inside
temporary directories so zero real resumes or binary artifacts enter Git.

Run with standard library unittest (zero external deps):
    python3 -m unittest discover -s tests -v

Or with pytest (optional dev dependency):
    pytest
"""

from __future__ import annotations

import json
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


def build_docx(target: Path, body_xml: str, include_styles: bool = True) -> Path:
    """Create a valid minimal .docx archive with the given <w:body> inner XML."""
    document_xml = (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:document xmlns:w="{W_NS}"><w:body>{body_xml}</w:body></w:document>'
    )
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("word/document.xml", document_xml.encode("utf-8"))
        if include_styles:
            zf.writestr("word/styles.xml", STYLES_XML.encode("utf-8"))
    return target


class TestDocxExtraction(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="interviewer_test_")
        self.tmp_dir = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_normal_chinese_docx_preserves_headings_paragraphs_lists_and_tables(self) -> None:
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

        self.assertTrue(result.ok)
        self.assertEqual(result.parser, "docx_xml")
        self.assertEqual(result.warnings, [])
        self.assertEqual(result.stats["heading_count"], 2)
        self.assertEqual(result.stats["table_count"], 1)
        self.assertIn("# 虚构候选人：林晓明 — 自动驾驶端到端规划算法工程师", result.text)
        self.assertIn("## 核心项目经历", result.text)
        self.assertIn("- 设计端到端多模态轨迹规划模型，闭环碰撞率下降 32%。", result.text)
        self.assertNotIn("已删除的修订草稿不应出现", result.text)
        self.assertIn("| 模块名称 | 核心技术栈 | 关键指标 |", result.text)
        self.assertIn("| 意图联合预测 | Cross-Attention\tFocal Loss | Cut-in 提前预警 0.6s |", result.text)
        self.assertEqual(len(result.tables), 1)
        self.assertEqual(result.tables[0][1][0], "意图联合预测")
        self.assertEqual(len(result.sections), 2)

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

        self.assertIn("虚构候选人：陈测试", result.text)
        self.assertIn("技能特长：Python、C++", result.text)
        warning_codes = [w.code for w in result.warnings]
        self.assertIn("TEXTBOX_CONTENT_EXTRACTED", warning_codes)

    def test_empty_docx_emits_empty_content_warning(self) -> None:
        docx_path = build_docx(self.tmp_dir / "empty.docx", "<w:p><w:r><w:t>   </w:t></w:r></w:p>")
        result = er.extract_resume(docx_path)

        self.assertTrue(result.ok)
        self.assertEqual(result.text, "")
        warning_codes = [w.code for w in result.warnings]
        self.assertIn("EMPTY_CONTENT", warning_codes)

    def test_very_short_docx_emits_short_content_warning(self) -> None:
        docx_path = build_docx(self.tmp_dir / "short.docx", "<w:p><w:r><w:t>林晓明 简历</w:t></w:r></w:p>")
        result = er.extract_resume(docx_path)

        warning_codes = [w.code for w in result.warnings]
        self.assertIn("VERY_SHORT_CONTENT", warning_codes)


class TestValidationAndErrors(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="interviewer_err_test_")
        self.tmp_dir = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_missing_file_raises_file_not_found(self) -> None:
        with self.assertRaises(er.ResumeExtractionError) as ctx:
            er.extract_resume(self.tmp_dir / "does_not_exist.docx")
        self.assertEqual(ctx.exception.code, "FILE_NOT_FOUND")
        self.assertEqual(ctx.exception.exit_code, er.EXIT_INPUT_ERROR)

    def test_directory_path_raises_not_a_file(self) -> None:
        with self.assertRaises(er.ResumeExtractionError) as ctx:
            er.extract_resume(self.tmp_dir)
        self.assertEqual(ctx.exception.code, "NOT_A_FILE")

    def test_unsupported_extensions_and_pdf_guidance(self) -> None:
        pdf_file = self.tmp_dir / "fake.pdf"
        pdf_file.write_bytes(b"%PDF-1.4 dummy")
        with self.assertRaises(er.ResumeExtractionError) as pdf_ctx:
            er.extract_resume(pdf_file)
        self.assertEqual(pdf_ctx.exception.code, "UNSUPPORTED_EXTENSION")
        self.assertIn("PDF", pdf_ctx.exception.message)

        txt_file = self.tmp_dir / "notes.txt"
        txt_file.write_text("hello", encoding="utf-8")
        with self.assertRaises(er.ResumeExtractionError) as txt_ctx:
            er.extract_resume(txt_file)
        self.assertEqual(txt_ctx.exception.code, "UNSUPPORTED_EXTENSION")

    def test_zero_byte_and_oversized_files_rejected(self) -> None:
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

    def test_corrupted_docx_zip_and_missing_document_xml(self) -> None:
        corrupt_zip = self.tmp_dir / "corrupt.docx"
        corrupt_zip.write_bytes(b"not a real zip archive at all")
        with self.assertRaises(er.ResumeExtractionError) as zip_ctx:
            er.extract_resume(corrupt_zip)
        self.assertEqual(zip_ctx.exception.code, "CORRUPTED_FILE")

        missing_doc = self.tmp_dir / "missing_doc.docx"
        with zipfile.ZipFile(missing_doc, "w") as zf:
            zf.writestr("word/other.xml", b"<root/>")
        with self.assertRaises(er.ResumeExtractionError) as missing_ctx:
            er.extract_resume(missing_doc)
        self.assertEqual(missing_ctx.exception.code, "CORRUPTED_FILE")

        broken_xml = self.tmp_dir / "broken_xml.docx"
        with zipfile.ZipFile(broken_xml, "w") as zf:
            zf.writestr("word/document.xml", b"<w:document><unclosed>")
        with self.assertRaises(er.ResumeExtractionError) as xml_ctx:
            er.extract_resume(broken_xml)
        self.assertEqual(xml_ctx.exception.code, "CORRUPTED_FILE")

    def test_xxe_doctype_rejected_for_security(self) -> None:
        xxe_docx = self.tmp_dir / "xxe.docx"
        malicious_xml = (
            b'<?xml version="1.0"?>'
            b'<!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>'
            b'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            b"<w:body><w:p><w:r><w:t>&xxe;</w:t></w:r></w:p></w:body></w:document>"
        )
        with zipfile.ZipFile(xxe_docx, "w") as zf:
            zf.writestr("word/document.xml", malicious_xml)
        with self.assertRaises(er.ResumeExtractionError) as ctx:
            er.extract_resume(xxe_docx)
        self.assertEqual(ctx.exception.code, "SECURITY_ERROR")


class TestLegacyDocHandling(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="interviewer_doc_test_")
        self.tmp_dir = Path(self._tmp.name)
        self.dummy_doc = self.tmp_dir / "虚构候选人-旧版简历.doc"
        self.dummy_doc.write_bytes(b"\xd0\xcf\x11\xe0dummy binary doc content")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_doc_fails_cleanly_without_auto_installing_when_no_backend_available(self) -> None:
        with (
            mock.patch.object(er.shutil, "which", return_value=None),
            mock.patch.object(er.importlib.util, "find_spec", return_value=None),
            mock.patch.object(er.subprocess, "run") as mock_run,
        ):
            with self.assertRaises(er.ResumeExtractionError) as ctx:
                er.extract_resume(self.dummy_doc)

        self.assertEqual(ctx.exception.code, "DOC_PARSER_UNAVAILABLE")
        self.assertEqual(ctx.exception.exit_code, er.EXIT_DEPENDENCY_ERROR)
        self.assertIn("禁止运行时自动安装依赖", ctx.exception.message)
        mock_run.assert_not_called()

    def test_doc_uses_antiword_when_available(self) -> None:
        sample_output = (
            "虚构候选人：周明远\n\n"
            "岗位：自动驾驶规控算法工程师，负责端到端决策规划与闭环仿真评测框架研发。"
        )
        fake_proc = subprocess.CompletedProcess(args=["antiword"], returncode=0, stdout=sample_output, stderr="")

        def fake_which(name: str) -> str | None:
            return "/usr/bin/antiword" if name == "antiword" else None

        with (
            mock.patch.object(er.shutil, "which", side_effect=fake_which),
            mock.patch.object(er.subprocess, "run", return_value=fake_proc),
        ):
            result = er.extract_resume(self.dummy_doc)

        self.assertTrue(result.ok)
        self.assertEqual(result.parser, "doc_antiword")
        self.assertIn("周明远", result.text)
        self.assertIn("DOC_CONVERTER_LIMITED_STRUCTURE", [w.code for w in result.warnings])

    def test_doc_uses_libreoffice_to_docx_conversion_when_available(self) -> None:
        def fake_which(name: str) -> str | None:
            return "/usr/bin/soffice" if name == "soffice" else None

        def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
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
        self.assertEqual(result.extension, ".doc")
        self.assertIn("# 虚构候选人：赵云峰", result.text)
        self.assertEqual(result.warnings, [])

    def test_doc_olefile_fallback_decodes_utf16le_and_emits_quality_warnings(self) -> None:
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

        fake_ole_mod = types.SimpleNamespace(
            isOleFile=lambda _p: True,
            OleFileIO=FakeOleFileIO,
        )

        with (
            mock.patch.object(er.shutil, "which", return_value=None),
            mock.patch.object(er.importlib.util, "find_spec", return_value=object()),
            mock.patch.object(er.importlib, "import_module", return_value=fake_ole_mod),
        ):
            result = er.extract_resume(self.dummy_doc)

        self.assertTrue(result.ok)
        self.assertEqual(result.parser, "doc_olefile_fallback")
        self.assertIn("虚构候选人：孙若琳", result.text)
        warning_codes = [w.code for w in result.warnings]
        self.assertIn("DOC_OLE_FALLBACK", warning_codes)
        self.assertIn("HIGH_GARBLED_RATIO", warning_codes)


class TestCLIRegressionAndRepoInvariants(unittest.TestCase):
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

        # 1. Backward-compatible plain text CLI: python3 scripts/extract_resume.py <path>
        text_proc = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), str(docx_path)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(text_proc.returncode, 0, text_proc.stderr)
        self.assertEqual(text_proc.stderr, "")
        self.assertIn("# 虚构候选人：吴明", text_proc.stdout)
        self.assertIn("端到端规划模型", text_proc.stdout)

        # 2. Structured JSON CLI: python3 scripts/extract_resume.py <path> --format json
        json_proc = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), str(docx_path), "--format", "json"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(json_proc.returncode, 0, json_proc.stderr)
        payload = json.loads(json_proc.stdout)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["parser"], "docx_xml")
        self.assertEqual(payload["stats"]["heading_count"], 1)
        self.assertEqual(payload["warnings"], [])

        # 3. Short docx in plain text mode routes [WARN] to stderr while keeping stdout clean
        short_docx = build_docx(self.tmp_dir / "short_cli.docx", "<w:p><w:r><w:t>吴明 简历</w:t></w:r></w:p>")
        short_proc = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), str(short_docx)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(short_proc.returncode, 0)
        self.assertEqual(short_proc.stdout.strip(), "吴明 简历")
        self.assertIn("[WARN] VERY_SHORT_CONTENT", short_proc.stderr)

    def test_cli_json_error_and_strict_mode(self) -> None:
        missing_proc = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), str(self.tmp_dir / "nope.docx"), "--format", "json"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(missing_proc.returncode, er.EXIT_INPUT_ERROR)
        err_payload = json.loads(missing_proc.stdout)
        self.assertFalse(err_payload["ok"])
        self.assertEqual(err_payload["error"]["code"], "FILE_NOT_FOUND")

        empty_docx = build_docx(self.tmp_dir / "empty_strict.docx", "<w:p/>")
        strict_proc = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), str(empty_docx), "--format", "json", "--strict"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(strict_proc.returncode, er.EXIT_RUNTIME_ERROR)
        strict_payload = json.loads(strict_proc.stdout)
        self.assertFalse(strict_payload["ok"])
        self.assertEqual(strict_payload["warnings"][0]["code"], "EMPTY_CONTENT")

    def test_repo_invariants_no_runtime_pip_install_and_prompt_template_intact(self) -> None:
        script_src = SCRIPT_PATH.read_text(encoding="utf-8")
        self.assertNotIn('"-m", "pip"', script_src)
        self.assertNotIn("pip install --user", script_src)

        prompt_template = (REPO_ROOT / "prompt-template.md").read_text(encoding="utf-8")
        self.assertIn("第一部分：项目内容考核", prompt_template)
        self.assertIn("第二部分：代码能力考核题", prompt_template)

        skill_md = (REPO_ROOT / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("提示词注入", skill_md)
        self.assertIn("<skill_dir>/scripts/extract_resume.py", skill_md)


if __name__ == "__main__":
    unittest.main()
