"""Configuration loading from environment variables and .py-pr-describer.yml."""

from __future__ import annotations

import os
from dataclasses import dataclass, field

import yaml

from .diff_parser import DEFAULT_DIFF_BUDGET, DEFAULT_EXCLUDES


@dataclass
class Config:
    github_token: str = ""
    api_url: str = ""
    repo: str = ""
    pr_number: int = 0
    llm_base_url: str = "https://api.openai.com/v1"
    llm_api_key: str = ""
    model: str = "gpt-4o-mini"
    excludes: list[str] = field(default_factory=lambda: list(DEFAULT_EXCLUDES))
    diff_budget: int = DEFAULT_DIFF_BUDGET
    marker: str = "<!-- py-pr-describer -->"

    @classmethod
    def from_env(cls) -> "Config":
        cfg = cls(
            github_token=os.getenv("INPUT_GITHUB-TOKEN", os.getenv("GITHUB_TOKEN", "")),
            api_url=os.getenv("GITHUB_API_URL", "https://api.github.com"),
            repo=os.getenv("GITHUB_REPOSITORY", ""),
            pr_number=int(os.getenv("PR_NUMBER", "0")),
            llm_base_url=os.getenv("INPUT_LLM-BASE-URL", "https://api.openai.com/v1"),
            llm_api_key=os.getenv("INPUT_LLM-API-KEY", ""),
            model=os.getenv("INPUT_MODEL", "gpt-4o-mini"),
        )
        cfg.load_repo_config()
        return cfg

    def load_repo_config(self) -> None:
        """Load optional .py-pr-describer.yml from the workspace."""
        path = os.getenv("PY_PR_DESCRIBER_CONFIG", ".py-pr-describer.yml")
        if not os.path.exists(path):
            return
        try:
            with open(path, encoding="utf-8") as fh:
                data = yaml.safe_load(fh) or {}
        except (OSError, yaml.YAMLError):
            return
        if isinstance(data.get("exclude"), list):
            self.excludes = [str(x) for x in data["exclude"]]
        if isinstance(data.get("diff_budget"), int):
            self.diff_budget = data["diff_budget"]
        if isinstance(data.get("model"), str):
            self.model = data["model"]
