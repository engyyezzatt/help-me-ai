from helpmeai.filetree import build_tree


def test_tree_orders_folders_first_and_skips_ignored(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "main.py").write_text("")
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "README.md").write_text("")
    nodes, truncated = build_tree(tmp_path)
    assert not truncated
    assert [n["label"] for n in nodes] == ["src", "README.md"]
    assert nodes[0]["children"][0]["label"] == "main.py"


def test_tree_truncates(tmp_path):
    for i in range(20):
        (tmp_path / f"f{i}.txt").write_text("")
    nodes, truncated = build_tree(tmp_path, max_entries=5)
    assert truncated and len(nodes) == 5
