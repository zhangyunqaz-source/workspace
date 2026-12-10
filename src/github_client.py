"""Minimal GitHub REST API client for PR operations."""

from __future__ import annotations

from dataclasses import dataclass

import requests


@dataclass
class PRInfo:
    number: int
    title: str
    body: str | None
    base_sha: str
    head_sha: str


class GitHubClient:
    def __init__(self, token: str, api_url: str, repo: str, timeout: int = 60) -> None:
        self.token = token
        self.api_url = api_url.rstrip("/")
        self.repo = repo
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update(
            {
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            }
        )

    def _url(self, path: str) -> str:
        return f"{self.api_url}/repos/{self.repo}{path}"

    def get_pr(self, number: int) -> PRInfo:
        resp = self.session.get(self._url(f"/pulls/{number}"), timeout=self.timeout)
        resp.raise_for_status()
        data = resp.json()
        return PRInfo(
            number=data["number"],
            title=data.get("title", ""),
            body=data.get("body"),
            base_sha=data["base"]["sha"],
            head_sha=data["head"]["sha"],
        )

    def get_diff(self, number: int) -> str:
        resp = self.session.get(
            self._url(f"/pulls/{number}"),
            headers={"Accept": "application/vnd.github.v3.diff"},
            timeout=self.timeout,
        )
        resp.raise_for_status()
        return resp.text

    def get_file_content(self, ref: str, path: str) -> str | None:
        resp = self.session.get(
            self._url(f"/contents/{path}"),
            params={"ref": ref},
            timeout=self.timeout,
        )
        if resp.status_code == 404:
            return None
        resp.raise_for_status()
        import base64

        return base64.b64decode(resp.json()["content"]).decode("utf-8", errors="replace")

    def should_write(self, body: str | None, marker: str) -> bool:
        """Return True only if body is empty or contains our marker."""
        if not body or not body.strip():
            return True
        return marker in body

    def update_pr_body(self, number: int, body: str) -> None:
        resp = self.session.patch(
            self._url(f"/pulls/{number}"),
            json={"body": body},
            timeout=self.timeout,
        )
        resp.raise_for_status()

    def add_labels(self, number: int, labels: list[str]) -> None:
        if not labels:
            return
        resp = self.session.post(
            self._url(f"/issues/{number}/labels"),
            json={"labels": labels},
            timeout=self.timeout,
        )
        resp.raise_for_status()
