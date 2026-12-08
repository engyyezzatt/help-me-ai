"""Turn project files into searchable text.

* ``parsers``: extract plain text from code, text, Markdown, PDF and Word files.
* ``chunker``: split text into small, line-numbered pieces.
* ``index``: store the pieces in SQLite full-text search (FTS5) and search them.
* ``worker``: a background thread that keeps the index up to date.
"""
