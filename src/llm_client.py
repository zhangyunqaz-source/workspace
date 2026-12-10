"""LLM client using OpenAI-compatible protocol with structured output enforcement."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

import requests

ALLOWED_LABELS = ["bug", "feature", "chore", "docs", "refactor", "test", "perf"]


@dataclass
class Description:
    title: str
    summary: str
    changes: list[str]
    testing: str
    labels: list[str]

    def to_markdown(self, marker: str = "<!-- py-pr-describer -->") -> str:
        label_line = ", ".join(f"`{l}`" for l in self.labels) or "none"
        changes_md = "\n".join(f"- {c}" for c in self.changes)
        return (
            f"{marker}\n"
            f"## Summary\n{self.summary}\n\n"
            f"## Changes\n{changes_md}\n\n"
            f"## Testing\n{self.testing}\n\n"
            f"## Labels\n{label_line}\n"
        )


SYSTEM_PROMPT = """You are a senior engineer writing a pull request description.
You will receive:
1. A unified diff of the code changes.
2. A SEMANTIC ANALYSIS block from Python AST parsing, listing changed functions,
   classes, signatures, docstring changes, and any BREAKING CHANGES.

Rules:
- Use the semantic analysis as ground truth. It is more reliable than the raw diff.
- If BREAKING CHANGES are listed, call them out clearly in the summary.
- Do NOT claim tests were run unless the diff contains actual test evidence.
  Say "Not specified" if unsure. Never invent test results.
- Be concise and factual. No marketing language.
- labels must be a subset of: bug, feature, chore, docs, refactor, test, perf.

Respond with ONLY a JSON object matching this schema, no markdown fences:
{
  "title": "short imperative title, max 72 chars",
  "summary": "2-4 sentences explaining why, not just what",
  "changes": ["bullet point 1", "bullet point 2"],
  "testing": "what was tested or 'Not specified'",
  "labels": ["feature"]
}"""


def _extract_json(text: str) -> dict:
    """Extract the first JSON object from a model response."""
    text = text.strip()
    # Strip markdown fences if present.
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("No JSON object found in model response")
    return json.loads(text[start : end + 1])


def _clamp_labels(labels: list[str]) -> list[str]:
    """Keep only allowed labels, dedupe, preserve order."""
    seen: set[str] = set()
    result = []
    for label in labels:
        clean = str(label).strip().lower()
        if clean in ALLOWED_LABELS and clean not in seen:
            seen.add(clean)
            result.append(clean)
    return result[:3]


class LLMClient:
    """Talks to any OpenAI-compatible chat completions endpoint."""

    def __init__(
        self,
        base_url: str = "https://api.openai.com/v1",
        api_key: str = "",
        model: str = "gpt-4o-mini",
        timeout: int = 90,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout = timeout

    def describe(self, diff_context: str, facts_context: str) -> Description:
        user_content = (
            "=== DIFF ===\n"
            f"{diff_context}\n\n"
            "=== SEMANTIC ANALYSIS ===\n"
            f"{facts_context}\n\n"
            "Now produce the JSON description."
        )
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_content},
            ],
            "temperature": 0.1,
            "response_format": {"type": "json_object"},
        }
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_key}",
        }
        response = requests.post(
            f"{self.base_url}/chat/completions",
            json=payload,
            headers=headers,
            timeout=self.timeout,
        )
        response.raise_for_status()
        data = response.json()
        content = data["choices"][0]["message"]["content"]
        raw = _extract_json(content)
        return Description(
            title=str(raw.get("title", "Update"))[:72],
            summary=str(raw.get("summary", "No summary provided.")),
            changes=[str(c) for c in raw.get("changes", []) if c],
            testing=str(raw.get("testing", "Not specified")),
            labels=_clamp_labels(raw.get("labels", [])),
        )

    def summarize_chunk(self, chunk: str) -> str:
        """Map phase: summarize one diff chunk."""
        payload = {
            "model": self.model,
            "messages": [
                {
                    "role": "system",
                    "content": "Summarize these code changes in 2-3 factual sentences. Focus on behavior changes.",
                },
                {"role": "user", "content": chunk},
            ],
            "temperature": 0.1,
        }
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_key}",
        }
        response = requests.post(
            f"{self.base_url}/chat/completions",
            json=payload,
            headers=headers,
            timeout=self.timeout,
        )
        response.raise_for_status()
        return response.json()["choices"][0]["message"]["content"].strip()


def describe_with_map_reduce(
    client: LLMClient,
    chunks: list[str],
    facts_context: str,
) -> Description:
    """Run map-reduce: summarize chunks, then describe from summaries."""
    summaries = [client.summarize_chunk(chunk) for chunk in chunks]
    merged = "\n\n".join(f"- {s}" for s in summaries)
    return client.describe(merged, facts_context)
