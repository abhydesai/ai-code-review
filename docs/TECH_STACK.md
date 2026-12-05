# Tech stack

The main technology choices for this repo: one line per choice, saying what it is and why
it was chosen. The dependency files list every package, so this file lists only the
choices a change should not go against.

Update it in the same change that adds or replaces a choice.

## Choices

- Python, standard library only at run time. The core holds the model keys, so it loads
  no third-party code.
- `uv` to run the core and the tests. It is already the Python tool in
  `docs/agents/CHECKS.md`.
- `uv_build` to install the `ai-code-review` command. It runs when the package is
  installed and not when the core runs.
- OpenRouter for the three reviewers. One key reaches every vendor.
- The Anthropic API, called directly, for the verifier.
- GitHub Actions for the wrapper. No service to host.
- A container with no network for running reproductions on GitHub. The images are
  public ones, `ghcr.io/astral-sh/uv:python3.13-bookworm-slim` and
  `node:24-bookworm-slim`, pinned by digest. This repo builds and ships no image.
- pytest, `ruff` and `ty` for the checks, as `docs/agents/CHECKS.md` gives for a Python
  backend. This repo has no frontend, so it sets up only that half.
