# Build the core

Status: in progress

## What and why

Build the core of `ai-code-review`: the program that reviews a change on a person's
machine and writes a findings file. It is the first of the three areas in
`docs/SPEC.md`. The replay on past changes and the GitHub wrapper come after it and are
separate pieces of work.

## Spec

The core does what "The core" and "Settings" in `docs/SPEC.md` describe. This work adds
nothing to them. It is done when:

- `ai-code-review run` reviews the change between a base commit and a head commit in a
  checkout and writes a findings file.
- `ai-code-review gate` reads a findings file and exits with pass or fail.
- A second `run` that is given the first run's findings file settles a finding only when
  its stored reproduction passes.
- Every part that needs no model has tests, and `npm run check` passes.
- One real review has run on a small change in this repo, with the models and the
  expected cost approved by the user first.

Out of this work: `ai-code-review stats`, anything specific to GitHub, the container for
test runs, and the lookup that checks whether a package version or a URL exists.

It uses the standard library only: `tomllib` for settings, `urllib` for the model calls,
`concurrent.futures` to run the reviewers at the same time, `subprocess` for git and for
test runs.

### Files

All under `ai_code_review/`, each with a test file of the same name under `tests/`.

| File | What it does |
|---|---|
| `settings.py` | Reads `.ai-code-review.toml` from the base commit, fills in the defaults, and refuses a value that would break one of the three fixed rules |
| `scope.py` | Computes the diff, and reads the standards, spec, decisions, area notes and the work's file from the base commit |
| `weakened_checks.py` | Flags, without a model, edits that weaken the project's checks |
| `findings.py` | The findings file: its shape, reading and writing it, checking it is well formed, and folding candidates about the same defect into one finding |
| `gate.py` | Decides pass or fail from a findings file, and counts rounds |
| `test_runs.py` | Runs one test file with an allowed test command on the head commit and on the base, each in its own copy of the code, with the model keys removed |
| `models.py` | Calls a model through OpenRouter or the Anthropic API, offers it the file-reading tools and the test-run tool, and adds up what the calls cost |
| `review.py` | Runs every reviewer at the same time and collects their candidate findings |
| `verify.py` | Has the verifier write a reproduction for each critical candidate, and sets each finding's kind from the result |
| `cli.py` | The `run` and `gate` commands |
| `prompts/reviewer.md`, `prompts/verifier.md` | The two prompts |

## Plan

Parts that need no model come first, so most of the core is tested before any paid call.

- [x] `settings.py`: defaults, reading from the base commit, the three fixed rules
- [ ] `findings.py`: the findings file's shape, reading, writing and checking it
- [ ] `gate.py`: pass or fail, an incomplete review is never a pass, rounds, warning at
      three and failing at six
- [ ] `scope.py`: the diff and the project's files as they are at the base commit
- [ ] `weakened_checks.py`: changed lint or coverage settings, added skips, deleted tests
- [ ] `test_runs.py`: a test file run on head and on base, in separate copies of the
      code, limited to the allowed test commands
- [ ] `findings.py`: folding candidates about the same defect into one finding
- [ ] `models.py`: one model call with tools, tested against a made-up server reply
- [ ] The two prompts
- [ ] `review.py`: the reviewers at the same time, the test-run limit per model, the
      spending caps, and a review that is not completed when a reviewer does not answer
- [ ] `verify.py`: critical, `pre_existing` or suggestion from a reproduction's two
      results
- [ ] The second round: settle a finding by rerunning its reproduction, and allow a new
      critical only on lines changed since the last reviewed commit
- [ ] `cli.py`, and the `ai-code-review` command in `pyproject.toml`
- [ ] One real review of a small change in this repo, after the user approves the models
      and the expected cost
- [ ] Review the work as `docs/agents/REVIEW.md` describes, then close this file

## Open questions

- The names of the settings in `.ai-code-review.toml` are the field names of `Settings`
  in `settings.py`. The user has not yet confirmed them.

## Notes for the next session

`settings.py` is built and tested. Next is the findings file in `findings.py`.

The two keys, `OPENROUTER_API_KEY` and `ANTHROPIC_API_KEY`, come from the environment
or from `.env` at this repo's root, which git ignores. `.env.example` lists them.
`models.py` will read them; nothing reads them yet.
