"""Entry point for the py-pr-describer GitHub Action."""

from __future__ import annotations

import logging
import sys

from .ast_analyzer import analyze_changes, facts_to_prompt
from .config import Config
from .diff_parser import build_map_reduce_chunks, filter_files, parse_unified_diff, within_budget
from .github_client import GitHubClient
from .llm_client import LLMClient, describe_with_map_reduce

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)


def run(cfg: Config) -> int:
    if not cfg.github_token:
        logger.error("GITHUB_TOKEN is required")
        return 1
    if not cfg.repo or not cfg.pr_number:
        logger.error("GITHUB_REPOSITORY and PR_NUMBER are required")
        return 1
    if not cfg.llm_api_key:
        logger.error("LLM API key is required")
        return 1

    gh = GitHubClient(cfg.github_token, cfg.api_url, cfg.repo)
    pr = gh.get_pr(cfg.pr_number)

    if not gh.should_write(pr.body, cfg.marker):
        logger.info("PR already has a hand-written description; skipping.")
        return 0

    logger.info("Fetching diff for PR #%d", cfg.pr_number)
    diff_text = gh.get_diff(cfg.pr_number)
    files = filter_files(parse_unified_diff(diff_text), cfg.excludes)

    # Fetch source for Python files so AST analysis can see full files.
    changes: dict[str, tuple[str | None, str | None]] = {}
    for f in files:
        if not f.path.endswith(".py"):
            continue
        before = gh.get_file_content(pr.base_sha, f.path)
        after = gh.get_file_content(pr.head_sha, f.path)
        changes[f.path] = (before, after)

    analyses = analyze_changes(changes)
    facts = facts_to_prompt(analyses)
    logger.info("Analyzed %d Python file(s)", len(analyses))

    llm = LLMClient(cfg.llm_base_url, cfg.llm_api_key, cfg.model)

    if within_budget(files, cfg.diff_budget):
        diff_context = "\n".join(f.patch for f in files)
        description = llm.describe(diff_context, facts)
    else:
        logger.info("Diff exceeds budget; using map-reduce")
        chunks = build_map_reduce_chunks(files)
        description = describe_with_map_reduce(llm, chunks, facts)

    body = description.to_markdown(marker=cfg.marker)
    gh.update_pr_body(cfg.pr_number, body)
    gh.add_labels(cfg.pr_number, description.labels)
    logger.info("Updated PR #%d with generated description", cfg.pr_number)
    return 0


def main() -> int:
    try:
        return run(Config.from_env())
    except Exception as exc:
        logger.exception("Failed: %s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
