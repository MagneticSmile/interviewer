"""Automated tests for scripts/safe_output.py (safe path isolation and atomic writes)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
SAFE_OUTPUT_SCRIPT = SCRIPTS_DIR / "safe_output.py"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import safe_output as so  # noqa: E402


class TestSafeOutput(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="interviewer_safe_out_")
        self.out_dir = Path(self._tmp.name) / "reports"
        self.out_dir.mkdir()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_filename_sanitization_and_mode_prefixes(self) -> None:
        self.assertEqual(
            so.build_report_filename(" ../Lin Xiaoming/ ", "End to End:Algebra*Engineer?", mode="quick"),
            "Interviews-Lin Xiaoming-End-to-end algorithm engineer.md",
        )
        self.assertEqual(
            so.build_report_filename("", "CON", mode="research"),
            "Interview studies-Candidates-End-to-end algorithm engineer.md",
        )

    def test_refuses_writing_inside_skill_repo_directly_or_via_symlink(self) -> None:
        for forbidden_dir in (REPO_ROOT, REPO_ROOT / "scripts", REPO_ROOT / "tests"):
            with self.assertRaises(so.UnsafeOutputPathError) as ctx:
                so.resolve_safe_output_path(forbidden_dir, "Lin Xiaoming", "Control algorithm engineer")
            self.assertEqual(ctx.exception.code, "FORBIDDEN_REPO_WRITE")

        # Symlink pointing inside the Skill repo must also be rejected
        symlink_dir = Path(self._tmp.name) / "repo_link"
        os.symlink(REPO_ROOT, symlink_dir)
        with self.assertRaises(so.UnsafeOutputPathError) as link_ctx:
            so.resolve_safe_output_path(symlink_dir, "Lin Xiaoming", "Control algorithm engineer")
        self.assertEqual(link_ctx.exception.code, "FORBIDDEN_REPO_WRITE")

    def test_atomic_write_and_collision_suffixing(self) -> None:
        p1 = so.write_safe_output("# report 1\n", self.out_dir, "Lin Xiaoming", "End-to-end planning engineer", mode="research")
        self.assertEqual(p1.name, "Interview studies-Lin Xiaoming-End-to-end planning engineer.md")
        self.assertEqual(p1.read_text(encoding="utf-8"), "# report 1\n")

        p2 = so.write_safe_output("# report 2\n", self.out_dir, "Lin Xiaoming", "End-to-end planning engineer", mode="research")
        self.assertEqual(p2.name, "Interview studies-Lin Xiaoming-End-to-end planning engineer-2.md")
        self.assertEqual(p1.read_text(encoding="utf-8"), "# report 1\n")
        self.assertEqual(p2.read_text(encoding="utf-8"), "# report 2\n")

        with self.assertRaises(so.UnsafeOutputPathError) as err_ctx:
            so.resolve_safe_output_path(
                self.out_dir, "Lin Xiaoming", "End-to-end planning engineer", mode="research", conflict="error"
            )
        self.assertEqual(err_ctx.exception.code, "OUTPUT_ALREADY_EXISTS")

    def test_concurrent_writes_never_overwrite_each_other(self) -> None:
        workers = 12
        barrier = Barrier(workers)

        def write(index: int) -> tuple[Path, str]:
            content = f"report {index}\n"
            barrier.wait()
            path = so.write_safe_output(
                content,
                self.out_dir,
                "And hand over the candidates.",
                "Planning Engineer",
                mode="research",
            )
            return path, content

        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(write, range(workers)))

        self.assertEqual(len({path for path, _ in results}), workers)
        self.assertEqual(
            {path.read_text(encoding="utf-8") for path, _ in results},
            {content for _, content in results},
        )

    def test_manifest_writer_rejects_repo_paths_and_existing_files(self) -> None:
        with self.assertRaises(so.UnsafeOutputPathError) as repo_error:
            so.write_safe_external_file(REPO_ROOT / "candidate-manifest.json", "{}")
        self.assertEqual(repo_error.exception.code, "FORBIDDEN_REPO_WRITE")

        blocked_root = Path(self._tmp.name) / "skill"
        blocked_root.mkdir()
        blocked_parent = blocked_root / "must-not-be-created"
        with self.assertRaises(so.UnsafeOutputPathError):
            so.write_safe_external_file(
                blocked_parent / "manifest.json",
                "{}",
                skill_repo_root=blocked_root,
            )
        self.assertFalse(blocked_parent.exists())

        manifest = self.out_dir / "knowledge-manifest.json"
        so.write_safe_external_file(manifest, '{"ok": true}\n')
        with self.assertRaises(so.UnsafeOutputPathError) as exists_error:
            so.write_safe_external_file(manifest, '{"ok": false}\n')
        self.assertEqual(exists_error.exception.code, "OUTPUT_ALREADY_EXISTS")
        self.assertEqual(manifest.read_text(encoding="utf-8"), '{"ok": true}\n')

    def test_cli_dry_run_and_repo_block(self) -> None:
        ok_proc = subprocess.run(
            [
                sys.executable,
                str(SAFE_OUTPUT_SCRIPT),
                "--output-dir",
                str(self.out_dir),
                "--candidate-name",
                "Lin Xiaoming",
                "--role",
                "Sensory algorithm engineer",
                "--mode",
                "quick",
                "--dry-run",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(ok_proc.returncode, 0, ok_proc.stderr)
        payload = json.loads(ok_proc.stdout)
        self.assertTrue(payload["ok"])
        self.assertTrue(payload["output_path"].endswith("Interviews-Lin Xiaoming-Sensory algorithm engineer.md"))

        bad_proc = subprocess.run(
            [
                sys.executable,
                str(SAFE_OUTPUT_SCRIPT),
                "--output-dir",
                str(REPO_ROOT),
                "--candidate-name",
                "Lin Xiaoming",
                "--role",
                "Sensory algorithm engineer",
                "--dry-run",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(bad_proc.returncode, 2)
        err = json.loads(bad_proc.stderr)
        self.assertEqual(err["error"]["code"], "FORBIDDEN_REPO_WRITE")


if __name__ == "__main__":
    unittest.main()
