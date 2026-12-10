"""Tests for AST semantic analysis."""

from src.ast_analyzer import analyze_file, breaking_changes, facts_to_prompt


def test_new_file_detects_added_symbols():
    after = '''
"""Module docstring."""

def add(a: int, b: int = 0) -> int:
    """Add two numbers."""
    return a + b

class Calculator:
    """A calculator."""
    def multiply(self, x, y):
        return x * y
'''
    result = analyze_file("calc.py", None, after)
    assert result.parse_error is None
    assert "add" in result.functions
    assert "Calculator" in result.classes
    assert any(c.kind == "added" and c.symbol == "add" for c in result.api_changes)
    rendered = [sig.render() for sig in result.signatures]
    assert any("Calculator.multiply" in r for r in rendered)
    assert any("b=0" in r for r in rendered)


def test_signature_change_is_breaking():
    before = "def greet(name: str) -> str:\n    return f'Hi {name}'\n"
    after = "def greet(name: str, title: str) -> str:\n    return f'Hi {title} {name}'\n"
    result = analyze_file("greet.py", before, after)
    breaking = breaking_changes([result])
    assert len(breaking) == 1
    assert breaking[0].symbol == "greet"
    assert breaking[0].breaking is True
    assert "title" in breaking[0].detail


def test_docstring_added():
    before = "def foo():\n    pass\n"
    after = 'def foo():\n    """Now documented."""\n    pass\n'
    result = analyze_file("foo.py", before, after)
    assert any("docstring added" in d for d in result.docstring_changes)


def test_symbol_removed_is_breaking():
    before = "def old_api():\n    pass\n"
    after = "def new_api():\n    pass\n"
    result = analyze_file("api.py", before, after)
    breaking = breaking_changes([result])
    assert any(c.symbol == "old_api" and c.breaking for c in breaking)
    assert any(c.kind == "added" and c.symbol == "new_api" for c in result.api_changes)


def test_parse_error_reported():
    result = analyze_file("broken.py", None, "def broken(:\n")
    assert result.parse_error is not None


def test_non_python_ignored_by_analyze_changes():
    from src.ast_analyzer import analyze_changes

    results = analyze_changes({"readme.md": (None, "# hi"), "a.py": (None, "x = 1\n")})
    assert len(results) == 1
    assert results[0].path == "a.py"


def test_facts_to_prompt_includes_breaking():
    before = "def api(x):\n    pass\n"
    after = "def api(x, y):\n    pass\n"
    result = analyze_file("api.py", before, after)
    text = facts_to_prompt([result])
    assert "BREAKING CHANGES DETECTED" in text
    assert "api" in text
