"""Split a file's text into small pieces ("chunks") for searching.

Each chunk covers a range of lines, so search results and Claude's answers
can say exactly where something is (``app.py`` lines 40-80). Chunks overlap
by a few lines so a function split across a boundary still matches.
"""

from __future__ import annotations

from dataclasses import dataclass

CHUNK_LINES = 60
OVERLAP_LINES = 10
MAX_CHUNK_CHARS = 4000  # very long lines (minified files) are cut here


@dataclass
class Chunk:
    start_line: int  # 1-based, inclusive
    end_line: int
    text: str


def chunk_text(text: str, lines_per_chunk: int = CHUNK_LINES,
               overlap: int = OVERLAP_LINES) -> list[Chunk]:
    """Split ``text`` into overlapping, line-numbered chunks."""
    lines = text.splitlines()
    if not lines:
        return []
    step = max(1, lines_per_chunk - overlap)
    chunks: list[Chunk] = []
    for start in range(0, len(lines), step):
        piece = lines[start:start + lines_per_chunk]
        body = "\n".join(piece)[:MAX_CHUNK_CHARS]
        if body.strip():
            chunks.append(Chunk(start + 1, start + len(piece), body))
        if start + lines_per_chunk >= len(lines):
            break
    return chunks
