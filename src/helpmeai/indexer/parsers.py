"""Extract plain text from the files we know how to read.

Supported:

* Code and plain text (see ``TEXT_EXTENSIONS``), read as UTF-8.
* PDF, through PyMuPDF. Each page starts with a ``[page N]`` line so answers
  can point to the right page.
* Word ``.docx``, read with Python's own ``zipfile`` and ``xml.etree``
  (paragraphs and tables). We don't use python-docx because it needs the
  compiled ``lxml`` library, which Windows Smart App Control / Application
  Control can block.

Everything is opened **read-only**. Files that are too big, binary, or in an
unknown format return ``None`` and are skipped.
"""

from __future__ import annotations

import zipfile
from pathlib import Path
from xml.etree import ElementTree

TEXT_EXTENSIONS = frozenset({
    # code
    ".py", ".pyi", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".vue", ".svelte",
    ".java", ".kt", ".kts", ".scala", ".go", ".rs", ".c", ".h", ".cpp", ".hpp", ".cc",
    ".cs", ".fs", ".vb", ".php", ".rb", ".swift", ".dart", ".lua", ".r", ".m", ".sql",
    ".sh", ".bash", ".ps1", ".bat", ".cmd",
    # web and config
    ".html", ".htm", ".css", ".scss", ".less", ".json", ".yaml", ".yml", ".toml",
    ".ini", ".cfg", ".conf", ".xml", ".env.example", ".gradle", ".properties",
    # docs
    ".md", ".markdown", ".rst", ".txt", ".csv", ".tsv", ".adoc",
})
# Files without an extension that are worth reading.
TEXT_NAMES = frozenset({
    "Dockerfile", "Makefile", "README", "LICENSE", "Procfile", "Gemfile",
    ".gitignore", ".dockerignore", ".editorconfig",
})
PDF_EXTENSIONS = frozenset({".pdf"})
DOCX_EXTENSIONS = frozenset({".docx"})

MAX_TEXT_BYTES = 2 * 1024 * 1024      # 2 MB of source text
MAX_DOCUMENT_BYTES = 50 * 1024 * 1024  # 50 MB PDF / Word file


def is_supported(path: Path) -> bool:
    """Return True if we know how to read this kind of file."""
    suffix = path.suffix.lower()
    return (
        suffix in TEXT_EXTENSIONS or suffix in PDF_EXTENSIONS
        or suffix in DOCX_EXTENSIONS or path.name in TEXT_NAMES
    )


def _read_text(path: Path) -> str | None:
    if path.stat().st_size > MAX_TEXT_BYTES:
        return None
    data = path.read_bytes()
    if b"\x00" in data[:8192]:  # looks binary
        return None
    return data.decode("utf-8", errors="replace")


def _read_pdf(path: Path) -> str | None:
    if path.stat().st_size > MAX_DOCUMENT_BYTES:
        return None
    import pymupdf  # imported lazily: it's a large library

    parts: list[str] = []
    with pymupdf.open(str(path)) as doc:
        for number, page in enumerate(doc, start=1):
            text = page.get_text().strip()
            if text:
                parts.append(f"[page {number}]\n{text}")
    return "\n\n".join(parts)


_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
MAX_DOCX_XML_BYTES = 30 * 1024 * 1024  # guard against zip bombs


def _paragraph_text(paragraph: ElementTree.Element) -> str:
    out: list[str] = []
    for node in paragraph.iter():
        if node.tag == f"{_W}t" and node.text:
            out.append(node.text)
        elif node.tag == f"{_W}tab":
            out.append("\t")
        elif node.tag in (f"{_W}br", f"{_W}cr"):
            out.append("\n")
    return "".join(out)


def _read_docx(path: Path) -> str | None:
    if path.stat().st_size > MAX_DOCUMENT_BYTES:
        return None
    with zipfile.ZipFile(path) as archive:
        info = archive.getinfo("word/document.xml")
        if info.file_size > MAX_DOCX_XML_BYTES:
            return None
        root = ElementTree.fromstring(archive.read(info))
    body = root.find(f"{_W}body")
    if body is None:
        return ""
    parts: list[str] = []
    for block in body:
        if block.tag == f"{_W}p":
            text = _paragraph_text(block)
            if text.strip():
                parts.append(text)
        elif block.tag == f"{_W}tbl":
            for row in block.iter(f"{_W}tr"):
                cells = [
                    " ".join(_paragraph_text(p) for p in cell.iter(f"{_W}p")).strip()
                    for cell in row.iter(f"{_W}tc")
                ]
                if any(cells):
                    parts.append(" | ".join(cells))
    return "\n".join(parts)


def extract_text(path: Path) -> str | None:
    """Return the text of ``path``, or None if it can't or shouldn't be read."""
    suffix = path.suffix.lower()
    if suffix in PDF_EXTENSIONS:
        return _read_pdf(path)
    if suffix in DOCX_EXTENSIONS:
        return _read_docx(path)
    if suffix in TEXT_EXTENSIONS or path.name in TEXT_NAMES:
        return _read_text(path)
    return None
