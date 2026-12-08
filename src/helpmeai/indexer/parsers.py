"""Extract plain text from the files we know how to read.

Supported:

* Code and plain text (see ``TEXT_EXTENSIONS``), read as UTF-8.
* PDF, through PyMuPDF. Each page starts with a ``[page N]`` line so answers
  can point to the right page.
* Word ``.docx``, through python-docx (paragraphs and tables).

Everything is opened **read-only**. Files that are too big, binary, or in an
unknown format return ``None`` and are skipped.
"""

from __future__ import annotations

from pathlib import Path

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


def _read_docx(path: Path) -> str | None:
    if path.stat().st_size > MAX_DOCUMENT_BYTES:
        return None
    import docx  # python-docx

    document = docx.Document(str(path))
    parts = [p.text for p in document.paragraphs if p.text.strip()]
    for table in document.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells]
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
