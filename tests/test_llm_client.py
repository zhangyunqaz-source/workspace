"""Tests for LLM structured output parsing (no network calls)."""

from src.llm_client import Description, _clamp_labels, _extract_json


def test_extract_json_from_plain():
    raw = '{"title": "Fix bug", "summary": "test"}'
    assert _extract_json(raw)["title"] == "Fix bug"


def test_extract_json_from_markdown_fence():
    raw = '```json\n{"title": "Add feature"}\n```'
    assert _extract_json(raw)["title"] == "Add feature"


def test_label_clamp_removes_invalid():
    assert _clamp_labels(["bug", "urgent-pls", "feature", "bug"]) == ["bug", "feature"]


def test_label_clamp_max_three():
    assert len(_clamp_labels(["bug", "feature", "docs", "chore", "refactor"])) == 3


def test_description_to_markdown():
    desc = Description(
        title="Add feature",
        summary="Adds a new thing.",
        changes=["New function"],
        testing="Not specified",
        labels=["feature"],
    )
    md = desc.to_markdown(marker="<!-- test -->")
    assert "<!-- test -->" in md
    assert "## Summary" in md
    assert "New function" in md
    assert "`feature`" in md
