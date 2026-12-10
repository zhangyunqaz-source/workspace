"""Tests for diff parsing and budget control."""

from src.diff_parser import (
    build_map_reduce_chunks,
    filter_files,
    parse_unified_diff,
    prepare_diff_context,
    within_budget,
)

SAMPLE_DIFF = """diff --git a/src/app.py b/src/app.py
index 1234567..abcdefg 100644
--- a/src/app.py
+++ b/src/app.py
@@ -1,4 +1,5 @@
 def hello():
-    return "hi"
+    return "hello"
+    # new line
diff --git a/package-lock.json b/package-lock.json
index 111..222 100644
--- a/package-lock.json
+++ b/package-lock.json
@@ -1,2 +1,2 @@
-{"v":1}
+{"v":2}
"""


def test_parse_diff_extracts_files():
    files = parse_unified_diff(SAMPLE_DIFF)
    assert len(files) == 2
    assert files[0].path == "calc.py" or files[0].path == "src/app.py"
    assert files[0].added == 2
    assert any("src/app.py" in f.path for f in files)


def test_filter_excludes_lock_files():
    files = parse_unified_diff(SAMPLE_DIFF)
    filtered = filter_files(files)
    assert len(filtered) == 1
    assert filtered[0].path == "src/app.py"


def test_budget_control():
    files = parse_unified_diff(SAMPLE_DIFF)
    assert within_budget(files, budget=100_000) is True
    assert within_budget(files, budget=10) is False


def test_map_reduce_chunks_capped():
    files = [
        type("F", (), {"path": f"f{i}.py", "patch": "x" * 100, "added": 1, "removed": 0})()
        for i in range(20)
    ]
    chunks = build_map_reduce_chunks(files, max_files=8)
    assert len(chunks) <= 8


def test_prepare_diff_context_applies_filter():
    context, used_mr = prepare_diff_context(SAMPLE_DIFF, budget=100_000)
    assert "package-lock" not in context
    assert used_mr is False
