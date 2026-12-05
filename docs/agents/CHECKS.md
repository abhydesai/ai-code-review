# Checks

Set these up once, when the repo is started from this template.

These are the default tools for a TypeScript and React frontend with a Python backend. A
repo with only a frontend or only a backend sets up only that half. For another stack, set
up the equivalent checks and confirm the tools with the user.

## Commands

`npm run check` runs all of these and fails if any of them fails:

- Prettier and ESLint for the frontend, using the recommended TypeScript, React Hooks and
  accessibility rules.
- `ruff format` and `ruff check` for the backend.
- A maximum cyclomatic complexity of 15 per function, using ESLint's `complexity` rule and
  ruff's `C901` rule.
- `tsc` for the frontend and `ty` for the backend.
- Gitleaks across the repo, to find committed secrets.
- In the same Gitleaks run, a rule in `.gitleaks.toml` that flags a path inside a
  person's home folder, on macOS, Linux and Windows.
- `npm test`, with unit test coverage of at least 80%. Unit tests use Vitest for the
  frontend and pytest for the backend; e2e tests use Playwright.

`npm run check:quick` runs the same checks without the e2e tests.

`npm run format` fixes the formatting.

## Configuration

- Set the line length to 90 characters in Prettier and in ruff, to match
  `docs/agents/STANDARDS.md`.

## Hooks

Add three hooks:

- A lefthook pre-commit hook that formats the staged files, then runs lint, types and
  gitleaks. It skips the tests, so that it stays quick.
- A hook for the coding agent in use that runs `npm run check:quick` when the agent
  finishes a turn and sends any failure back to the agent to fix. It blocks once and then
  lets the agent stop, so it can't loop forever.
- A hook for the coding agent in use that blocks any edit to `.env`.

If the coding agent doesn't support one of these hooks, tell the user.

## CI

Add `.github/workflows/ci.yaml` with one job named `check` that runs on every push to any
branch.

- It installs gitleaks and runs it across the repo first, so a leaked secret fails the run
  straight away.
- Then it installs Node, uv and Playwright's Chromium, and runs `npm run check`.
- If the run fails, it uploads the Playwright report.
- Add no secrets.
- `astral-sh/setup-uv` has no major version tags like `v10`, so use the full version
  number of its latest release, and let it install the latest uv.

## Fixing what the checks find

Fix what the checks find, without weakening any rule. If a rule doesn't suit this project,
ask first.
