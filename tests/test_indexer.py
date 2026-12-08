import os
import time

import pytest

from helpmeai.db import Database
from helpmeai.indexer.chunker import chunk_text
from helpmeai.indexer.index import SearchIndex, build_match_query
from helpmeai.indexer.parsers import extract_text, is_supported
from helpmeai.indexer.worker import IndexWorker
from helpmeai.service import WorkspaceService


@pytest.fixture
def workspace(tmp_path):
    root = tmp_path / "work" / "shop"
    (root / "src").mkdir(parents=True)
    (root / "pyproject.toml").write_text("[project]\nname='shop'\n")
    (root / "src" / "auth.py").write_text(
        "def login_user(name, password):\n    '''Check the password hash.'''\n    return True\n")
    (root / "README.md").write_text("# Shop\nAn online store with a checkout flow.\n")
    (root / "logo.png").write_bytes(b"\x89PNG\x00\x00binary")
    db = Database(tmp_path / "t.db")
    service = WorkspaceService(db)
    service.add_folder(tmp_path / "work")
    project = service.projects()[0]
    return root, db, service, project


def test_chunk_text_line_numbers_and_overlap():
    text = "\n".join(f"line {i}" for i in range(1, 131))
    chunks = chunk_text(text, lines_per_chunk=60, overlap=10)
    assert [(c.start_line, c.end_line) for c in chunks] == [(1, 60), (51, 110), (101, 130)]
    assert chunks[0].text.startswith("line 1\n")


def test_chunk_text_empty():
    assert chunk_text("") == []


def test_parsers_text_and_binary(tmp_path):
    good = tmp_path / "a.py"
    good.write_text("print('hi')")
    binary = tmp_path / "b.txt"
    binary.write_bytes(b"abc\x00def")
    assert extract_text(good) == "print('hi')"
    assert extract_text(binary) is None
    assert not is_supported(tmp_path / "x.png")
    assert is_supported(tmp_path / "Dockerfile")


def test_parsers_pdf(tmp_path):
    pymupdf = pytest.importorskip("pymupdf")
    pdf = tmp_path / "spec.pdf"
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "Requirement: users can reset passwords")
    doc.new_page().insert_text((72, 72), "Second page about invoices")
    doc.save(str(pdf))
    doc.close()
    text = extract_text(pdf)
    assert "[page 1]" in text and "reset passwords" in text
    assert "[page 2]" in text and "invoices" in text


DOCX_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:body>
    <w:p><w:r><w:t>The client wants a </w:t></w:r><w:r><w:t>dark mode.</w:t></w:r></w:p>
    <w:tbl><w:tr>
      <w:tc><w:p><w:r><w:t>Deadline</w:t></w:r></w:p></w:tc>
      <w:tc><w:p><w:r><w:t>March</w:t></w:r></w:p></w:tc>
    </w:tr></w:tbl>
  </w:body>
</w:document>"""


def test_parsers_docx(tmp_path):
    import zipfile
    path = tmp_path / "brief.docx"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", DOCX_XML)
    text = extract_text(path)
    assert "The client wants a dark mode." in text and "Deadline | March" in text


def test_broken_docx_raises_cleanly(tmp_path):
    path = tmp_path / "bad.docx"
    path.write_bytes(b"not a zip")
    with pytest.raises(Exception):
        extract_text(path)


def test_build_match_query_is_safe():
    assert build_match_query('login AND "drop" OR (x') == '"login" OR "and" OR "drop" OR "or" OR "x"'
    assert build_match_query("!!!") is None


def test_index_and_search(workspace):
    root, db, service, project = workspace
    index = SearchIndex(db)
    assert index.index_project(project) == 3  # pyproject, auth.py, README (png skipped)
    hits = index.search("login password")
    assert hits[0].rel_path.endswith("auth.py")
    assert hits[0].start_line == 1 and hits[0].project_name == "shop"
    assert index.search("checkout")[0].rel_path == "README.md"
    assert index.search("checkout", project_id=project.id + 99) == []
    assert index.stats().files == 3


def test_index_is_incremental(workspace):
    root, db, service, project = workspace
    index = SearchIndex(db)
    index.index_project(project)
    assert index.index_project(project) == 0  # nothing changed

    readme = root / "README.md"
    readme.write_text("# Shop\nNow with gift cards.\n")
    os.utime(readme, (time.time() + 5, time.time() + 5))
    assert index.index_project(project) == 1
    assert index.search("gift")[0].rel_path == "README.md"
    assert index.search("checkout") == []

    (root / "src" / "auth.py").unlink()
    index.index_project(project)
    assert index.search("login") == []
    assert index.stats().files == 2


def test_egg_info_is_not_indexed(workspace):
    root, db, service, project = workspace
    (root / "shop.egg-info").mkdir()
    (root / "shop.egg-info" / "requires.txt").write_text("fastapi")
    index = SearchIndex(db)
    index.index_project(project)
    assert index.search("fastapi") == []


def test_broken_pdf_is_recorded_not_fatal(workspace):
    root, db, service, project = workspace
    (root / "broken.pdf").write_bytes(b"%PDF-1.4 not really a pdf")
    index = SearchIndex(db)
    index.index_project(project)
    assert index.stats().errors == 1
    assert index.search("login")  # the rest still indexed


def test_worker_indexes_in_background(workspace):
    root, db, service, project = workspace
    worker = IndexWorker(db, SearchIndex(db))
    worker.start()
    try:
        worker.enqueue(project.id)
        assert worker.wait_idle()
        assert project.id in worker.status.finished
        assert worker.index.stats().files == 3
    finally:
        worker.stop()


def test_service_reindexes_changed_project(workspace):
    root, db, service, project = workspace
    service.start_watching()
    try:
        assert service.indexer.wait_idle()
        (root / "src" / "orders.py").write_text("def refund_order():\n    pass\n")
        deadline = time.time() + 10
        while time.time() < deadline and not service.index.search("refund"):
            service.refresh_dirty_projects()
            service.indexer.wait_idle()
            time.sleep(0.2)
        assert service.index.search("refund")[0].rel_path.endswith("orders.py")
    finally:
        service.stop_watching()
