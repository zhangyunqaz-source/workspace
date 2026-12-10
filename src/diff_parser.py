"""Diff ingestion: filtering, budget control, and chunking for map-reduce."""

from __future__ import annotations

import fnmatch
import re
from dataclasses import dataclass

DEFAULT_EXCLUDES = [
    "package-lock.json",
    "*.lock",
    "**/dist/**",
    "**/node_modules/**",
    "**/__pycache__/**",
    "*.min.js",
    "*.svg",
    "*.png",
    "*.jpg",
    "*.gif",
    "*.pdf",
]

# Default character budget. Chosen to fit comfortably in most model contexts
# while leaving room for the system prompt and structured output.
DEFAULT_DIFF_BUDGET = 24_000


@dataclass
class DiffFile:
    path: str
    patch: str
    old_source: str | None = None
    new_source: str | None = None
    added: int = 0
    removed: int = 0


def _matches(path: str, patterns: list[str]) -> bool:
    for pattern in patterns:
        if fnmatch.fnmatch(path, pattern) or fnmatch.fnmatch(path, pattern.lstrip("*")):
            return True
        if pattern.startswith("**/") and fnmatch.fnmatch(path, pattern[3:]):
            return True
    return False


def parse_unified_diff(diff_text: str) -> list[DiffFile]:
    """Parse a unified diff into per-file records with old/new source text."""
    files: list[DiffFile] = []
    current: DiffFile | None = None
    old_lines: list[str] = []
    new_lines: list[str] = []

    def flush() -> None:
        nonlocal current, old_lines, new_lines
        if current is not None:
            current.old_source = "\n".join(old_lines) or None
            current.new_source = "\n".join(new_lines) or None
            files.append(current)
        current = None
        old_lines, new_lines = [], []

    for line in diff_text.splitlines():
        if line.startswith("diff --git "):
            flush()
            match = re.search(r" b/(.+)$", line)
            path = match.group(1) if match else "unknown"
            current = DiffFile(path=path, patch="")
        elif current is None:
            continue
        elif line.startswith("--- ") or line.startswith("+++ ") or line.startswith("@@"):
            current.patch += line + "\n"
        elif line.startswith("-") and not line.startswith("---"):
            old_lines.append(line[1:])
            new_lines_placeholder = ""  # keep symmetry; new side handled below
            current.patch += line + "\n"
            current.removed += 1
        elif line.startswith("+") and not line.startswith("+++"):
            new_lines.append(line[1:])
            current.patch += line + "\n"
            current.added += 1
        elif line.startswith(" "):
            content = line[1:]
            old_lines.append(content)
            new_lines.append(content)
            current.patch += line + "\n"
    flush()
    return files


def filter_files(files: list[DiffFile], excludes: list[str] | None = None) -> list[DiffFile]:
    """Drop files matching exclude patterns."""
    patterns = excludes if excludes is not None else DEFAULT_EXCLUDES
    return [f for f in files if not _matches(f.path, patterns)]


def within_budget(files: list[DiffFile], budget: int = DEFAULT_DIFF_BUDGET) -> bool:
    total = sum(len(f.patch) for f in files)
    return total <= budget


def summarize_file(file: DiffFile, max_chars: int = 3_000) -> str:
    """Create a compact summary of one file for the map phase."""
    patch = file.patch[:max_chars]
    if len(file.patch) > max_chars:
        patch += "\n... (truncated)"
    return f"File: {file.path} (+{file.added}/-{file.removed})\n{patch}"


def build_map_reduce_chunks(files: list[DiffFile], max_files: int = 8) -> list[str]:
    """Chunk files into at most `max_files` groups for the map phase."""
    if len(files) <= max_files:
        return [summarize_file(f) for f in files]
    step = (len(files) + max_files - 1) // max_files
    chunks = []
    for i in range(0, len(files), step):
        group = files[i : i + step]
        chunks.append("\n\n".join(summarize_file(f) for f in group))
    return chunks[:max_files]


def prepare_diff_context(
    diff_text: str,
    excludes: list[str] | None = None,
    budget: int = DEFAULT_DIFF_BUDGET,
) -> tuple[str, bool]:
    """Return (context string, used_map_reduce flag)."""
    files = filter_files(parse_unified_diff(diff_text), excludes)
    if not files:
        return "(No relevant diff content after filtering.)", False
    if within_budget(files, budget):
        return "\n".join(f.patch for f in files), False
    chunks = build_map_reduce_chunks(files)
    header = f"(Diff too large: {len(files)} files. Summarized in {len(chunks)} chunks.)\n"
    return header + "\n\n--- CHUNK ---\n\n".join(chunks), True
