# Py PR Describer

> AST-aware pull request descriptions for Python projects.
> It reads your code's *semantics*, not just the diff — and it never overwrites what you wrote by hand.

Most PR-description bots dump a raw diff into an LLM and hope for the best. Py PR Describer parses your Python files with the standard-library `ast` module first, extracting:

- Changed functions and classes
- Function signature changes (with old → new comparison)
- Docstring added / removed / updated
- **Breaking API changes**, flagged explicitly in the output

The LLM receives these structured facts as ground truth, so the description describes *what the code does* instead of *which lines moved*.

## Quick start

### 1. Get an LLM API key

Works with any OpenAI-compatible endpoint:

- OpenAI (`https://api.openai.com/v1`)
- OpenRouter (`https://openrouter.ai/api/v1`)
- Ollama (`http://localhost:11434/v1`) — runs fully local, your code never leaves the network
- LM Studio, LocalAI, etc.

### 2. Add the workflow

Create `.github/workflows/pr-description.yml`:

```yaml
name: PR Description
on:
  pull_request:
    types: [opened, synchronize]

permissions:
  contents: read
  pull-requests: write
  issues: write

jobs:
  describe:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0
      - uses: your-username/py-pr-describer@v0.1.0
        with:
          llm-api-key: ${{ secrets.LLM_API_KEY }}
          model: gpt-4o-mini
```

### 3. Add `LLM_API_KEY` to your repo secrets

That's it. Open a PR with an empty description and watch it fill itself in.

## Configuration

Optional `.py-pr-describer.yml` in your repo root:

```yaml
exclude:
  - "package-lock.json"
  - "*.lock"
  - "**/dist/**"
  - "**/migrations/**"
  - "**/*.pb2.py"

diff_budget: 24000   # characters; larger diffs use map-reduce
model: gpt-4o-mini
```

### Action inputs

| Input | Required | Default | Description |
|---|---|---|---|
| `github-token` | yes | `${{ github.token }}` | Token with `pull-requests:write` |
| `llm-api-key` | yes | — | API key for the LLM endpoint |
| `llm-base-url` | no | `https://api.openai.com/v1` | OpenAI-compatible base URL |
| `model` | no | `gpt-4o-mini` | Model name |

## Safety rules

The action follows a strict write policy:

- PR body is empty → writes a description
- PR body contains `<!-- py-pr-describer -->` (our marker) → updates its own output
- PR body contains anything else → **does nothing**

Your hand-written descriptions are never touched. If you edit a generated description, the marker is still there but your edits are gone on the next `synchronize` — remove the marker to make it permanent.

Other safeguards:

- Diff is filtered by exclude patterns and hard-capped at `diff_budget` characters
- Oversized diffs use map-reduce (per-file summaries, max 8 chunks) to avoid context blowup
- LLM output must match a strict JSON schema; labels are clamped to an allowlist
- Testing section says "Not specified" unless there's actual test evidence in the diff
- Labels are limited to: `bug`, `feature`, `chore`, `docs`, `refactor`, `test`, `perf`

## Example output

```markdown
<!-- py-pr-describer -->
## Summary
Adds an optional `title` parameter to `greet()` while preserving the original
call signature through a default value. **Breaking change:** the return type
annotation was removed from the internal helper.

## Changes
- `greet()` now accepts an optional `title` argument
- Docstring added to `greet()`
- Removed type annotation on internal `_format()` helper

## Testing
Not specified

## Labels
`refactor`
```

## Local development

```bash
pip install -e ".[dev]"
pytest
```

## Roadmap

- [ ] GitHub App version (works across repos without per-repo secrets)
- [ ] Support for TypeScript / Java via tree-sitter
- [ ] Configurable output template
- [ ] Slack / Teams notification on breaking changes

## License

MIT
