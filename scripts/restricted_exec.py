#!/usr/bin/env python3
"""Conservative gate for reference-answer execution.

Python isolated mode and temporary directories do not provide OS-level isolation.
Until a trusted sandbox backend is configured, untrusted answers are not executed.
"""

from __future__ import annotations

from typing import Any


def verify_reference_answer(coding_assessment: dict[str, Any]) -> dict[str, Any]:
    """Report execution as unverified when no trusted isolation backend is available."""
    del coding_assessment
    return {
        "status": "SKIPPED_UNVERIFIED_NO_ISOLATION",
        "executed": False,
        "passed": None,
        "verified": False,
        "output": (
            "Skipped: no trusted OS-level isolation backend is configured. "
            "The reference answer and test harness remain unverified."
        ),
    }
