#!/usr/bin/env python3
"""Extract plain text from a .doc or .docx resume file. Prints text to stdout.

PDF is NOT handled here — read PDFs directly with Claude Code's Read tool,
which supports PDF natively.

Usage: python3 extract_resume.py <path-to-resume.doc-or-docx>
"""
import sys
import re
import zipfile
import subprocess
from xml.etree import ElementTree as ET


def extract_docx(path):
    with zipfile.ZipFile(path) as z:
        with z.open("word/document.xml") as f:
            tree = ET.parse(f)
    w_t = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t"
    parts = [t.text for t in tree.iter(w_t) if t.text]
    return "".join(parts)


def extract_doc_ole(path):
    """Legacy binary .doc via raw OLE 'WordDocument' stream decoding.

    No proper .doc parser (antiword/catdoc/LibreOffice) is assumed present.
    This decodes the stream as UTF-16LE and strips control bytes — it recovers
    readable CJK/ASCII text but does not respect paragraph/table structure.
    """
    try:
        import olefile
    except ImportError:
        subprocess.run(
            [sys.executable, "-m", "pip", "install", "--user", "olefile"],
            check=True,
        )
        import olefile

    ole = olefile.OleFileIO(path)
    data = ole.openstream("WordDocument").read()
    text = data.decode("utf-16-le", errors="ignore")
    clean = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)
    return clean


def main():
    if len(sys.argv) != 2:
        print("usage: extract_resume.py <resume.doc|resume.docx>", file=sys.stderr)
        sys.exit(1)
    path = sys.argv[1]
    lower = path.lower()
    if lower.endswith(".docx"):
        text = extract_docx(path)
    elif lower.endswith(".doc"):
        text = extract_doc_ole(path)
    else:
        print(f"unsupported extension for {path} (expected .doc or .docx; "
              f"use the Read tool directly for .pdf)", file=sys.stderr)
        sys.exit(1)
    print(text)


if __name__ == "__main__":
    main()
