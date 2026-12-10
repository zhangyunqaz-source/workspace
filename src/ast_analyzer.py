"""AST-based semantic analysis of Python source changes.

This is the core differentiator: instead of dumping raw diffs to an LLM,
we parse Python source with the stdlib `ast` module and extract structured
semantic facts about what changed. These facts are then injected into the
prompt so the LLM describes *what the code does*, not just *what lines moved*.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Signature:
    """Function or method signature."""

    name: str
    args: list[str]
    defaults: list[str]
    returns: str | None

    def render(self) -> str:
        parts = []
        for arg, default in zip(self.args, [None] * (len(self.args) - len(self.defaults)) + self.defaults):
            parts.append(f"{arg}={default}" if default else arg)
        ret = f" -> {self.returns}" if self.returns else ""
        return f"{self.name}({', '.join(parts)}){ret}"


@dataclass
class ApiChange:
    """A semantic change to a public API."""

    kind: str  # added | removed | modified | renamed
    symbol: str
    detail: str
    breaking: bool = False


@dataclass
class FileAnalysis:
    """Structured facts extracted from one Python file."""

    path: str
    functions: list[str] = field(default_factory=list)
    classes: list[str] = field(default_factory=list)
    signatures: list[Signature] = field(default_factory=list)
    docstring_changes: list[str] = field(default_factory=list)
    api_changes: list[ApiChange] = field(default_factory=list)
    parse_error: str | None = None

    def to_prompt_block(self) -> str:
        """Render as a compact block for LLM prompting."""
        lines = [f"### {self.path}"]
        if self.parse_error:
            lines.append(f"  (parse error: {self.parse_error})")
            return "\n".join(lines)
        if self.classes:
            lines.append(f"  classes: {', '.join(self.classes)}")
        if self.functions:
            lines.append(f"  functions: {', '.join(self.functions)}")
        if self.signatures:
            lines.append("  signatures:")
            for sig in self.signatures:
                lines.append(f"    - {sig.render()}")
        if self.docstring_changes:
            lines.append("  docstrings:")
            for doc in self.docstring_changes:
                lines.append(f"    - {doc}")
        for change in self.api_changes:
            flag = " [BREAKING]" if change.breaking else ""
            lines.append(f"  API {change.kind}: {change.symbol} — {change.detail}{flag}")
        return "\n".join(lines)


def _extract_name(node: ast.AST) -> str:
    """Render an AST node as a source-like string."""
    try:
        return ast.unparse(node)
    except Exception:
        return "<expr>"


def _parse_signature(node: ast.FunctionDef | ast.AsyncFunctionDef) -> Signature:
    args: list[str] = []
    defaults: list[str] = []
    a = node.args
    all_args = list(a.posonlyargs) + list(a.args)
    num_defaults = len(a.defaults)
    pad = [None] * (len(all_args) - num_defaults)
    for arg, default in zip(all_args, pad + list(a.defaults)):
        args.append(arg.arg)
        if default is not None:
            defaults.append(_extract_name(default))
    if a.vararg:
        args.append(f"*{a.vararg.arg}")
    if a.kwarg:
        args.append(f"**{a.kwarg.arg}")
    for arg, default in zip(a.kwonlyargs, a.kw_defaults):
        args.append(arg.arg)
        if default is not None:
            defaults.append(_extract_name(default))
    returns = _extract_name(node.returns) if node.returns else None
    return Signature(name=node.name, args=args, defaults=defaults, returns=returns)


def _collect_symbols(tree: ast.Module) -> tuple[set[str], dict[str, Signature], dict[str, str | None]]:
    """Return (public symbol names, signature map, docstring map)."""
    symbols: set[str] = set()
    signatures: dict[str, Signature] = {}
    docs: dict[str, str | None] = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and not node.name.startswith("_"):
            symbols.add(node.name)
            signatures[node.name] = _parse_signature(node)
            docs[node.name] = ast.get_docstring(node)
        elif isinstance(node, ast.ClassDef) and not node.name.startswith("_"):
            symbols.add(node.name)
            docs[node.name] = ast.get_docstring(node)
            for child in node.body:
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) and not child.name.startswith("_"):
                    qualified = f"{node.name}.{child.name}"
                    symbols.add(qualified)
                    sig = _parse_signature(child)
                    sig.name = qualified
                    signatures[qualified] = sig
                    docs[qualified] = ast.get_docstring(child)
    return symbols, signatures, docs


def analyze_file(path: str, before: str | None, after: str | None) -> FileAnalysis:
    """Compare two versions of a Python file and extract semantic changes.

    Args:
        path: File path, used for reporting.
        before: Source text of the old version (None if file is new).
        after: Source text of the new version (None if file is deleted).
    """
    result = FileAnalysis(path=path)

    def parse(source: str | None) -> ast.Module | None:
        if source is None:
            return None
        try:
            return ast.parse(source)
        except SyntaxError as exc:
            result.parse_error = f"line {exc.lineno}: {exc.msg}"
            return None

    old_tree = parse(before)
    new_tree = parse(after)
    if result.parse_error:
        return result

    if new_tree is None:
        result.api_changes.append(ApiChange("removed", path, "file deleted", breaking=True))
        return result

    if old_tree is None:
        result.api_changes.append(ApiChange("added", path, "new file", breaking=False))

    new_symbols, new_sigs, new_docs = _collect_symbols(new_tree)
    old_symbols = old_sigs = old_docs = set()
    if old_tree is not None:
        old_symbols, old_sigs, old_docs = _collect_symbols(old_tree)

    result.functions = sorted(n for n, s in new_sigs.items() if "." not in n)
    result.classes = sorted(
        n.name for n in new_tree.body if isinstance(n, ast.ClassDef) and not n.name.startswith("_")
    )
    result.signatures = [new_sigs[n] for n in sorted(new_symbols) if n in new_sigs]

    for name in sorted(new_symbols - old_symbols):
        result.api_changes.append(ApiChange("added", name, "new public symbol", breaking=False))

    for name in sorted(old_symbols - new_symbols):
        result.api_changes.append(ApiChange("removed", name, "public symbol removed", breaking=True))

    for name in sorted(old_symbols & new_symbols):
        old_sig = old_sigs.get(name)
        new_sig = new_sigs.get(name)
        if old_sig and new_sig and old_sig.render() != new_sig.render():
            result.api_changes.append(
                ApiChange(
                    "modified",
                    name,
                    f"{old_sig.render()} -> {new_sig.render()}",
                    breaking=True,
                )
            )
        old_doc = old_docs.get(name)
        new_doc = new_docs.get(name)
        if old_doc != new_doc:
            if new_doc is None:
                result.docstring_changes.append(f"{name}: docstring removed")
            elif old_doc is None:
                result.docstring_changes.append(f"{name}: docstring added")
            else:
                result.docstring_changes.append(f"{name}: docstring updated")
    return result


def analyze_changes(changes: dict[str, tuple[str | None, str | None]]) -> list[FileAnalysis]:
    """Analyze multiple files. `changes` maps path -> (before, after)."""
    results = []
    for path, (before, after) in changes.items():
        if path.endswith(".py"):
            results.append(analyze_file(path, before, after))
    return results


def breaking_changes(analyses: list[FileAnalysis]) -> list[ApiChange]:
    """Flatten all breaking API changes."""
    return [c for a in analyses for c in a.api_changes if c.breaking]


def facts_to_prompt(analyses: list[FileAnalysis]) -> str:
    """Convert a list of analyses into a single prompt block."""
    if not analyses:
        return "(No Python source changes detected.)"
    blocks = [a.to_prompt_block() for a in analyses]
    breaking = breaking_changes(analyses)
    if breaking:
        lines = ["SEMANTIC ANALYSIS (Python AST):", *blocks, "", "BREAKING CHANGES DETECTED:"]
        lines.extend(f"  - {c.symbol}: {c.detail}" for c in breaking)
        return "\n".join(lines)
    return "\n".join(["SEMANTIC ANALYSIS (Python AST):", *blocks])
