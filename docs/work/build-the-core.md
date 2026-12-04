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
| `run_git.py` | Runs one git command in a checkout, for the files below |
| `scope.py` | Computes the diff, and reads the standards, spec, decisions, area notes and the work's file from the base commit |
| `weakened_checks.py` | Flags, without a model, edits that weaken the project's checks |
| `findings.py` | The findings file: its shape, reading and writing it, checking it is well formed, and folding candidates about the same defect into one finding |
| `gate.py` | Decides pass or fail from a findings file, and counts rounds |
| `test_runs.py` | Runs one test file with an allowed test command on the head commit and on the base, each in its own copy of the code, with the model keys removed |
| `models.py` | Calls a model through OpenRouter or the Anthropic API, runs the tools it calls, and adds up what the calls cost against the spending cap |
| `tools_for_models.py` | The tools a model gets: reading committed files at the head commit, and running a test file a limited number of times |
| `review.py` | Runs every reviewer at the same time and collects their candidate findings |
| `verify.py` | Has the verifier write a reproduction for each critical candidate, and sets each finding's kind from the result |
| `second_round.py` | Settles earlier criticals by rerunning their reproductions, and keeps new criticals to lines changed since the last reviewed commit |
| `run_review.py` | Runs one review from start to end and returns its findings file |
| `cli.py` | The `run` and `gate` commands |
| `prompts/reviewer.md`, `prompts/verifier.md` | The two prompts |

## Plan

Parts that need no model come first, so most of the core is tested before any paid call.

- [x] `settings.py`: defaults, reading from the base commit, the three fixed rules
- [x] `findings.py`: the findings file's shape, reading, writing and checking it
- [x] `gate.py`: pass or fail, an incomplete review is never a pass, rounds, warning at
      three and failing at six
- [x] `scope.py`: the diff and the project's files as they are at the base commit
- [x] `weakened_checks.py`: changed lint or coverage settings, added skips, deleted tests
- [x] `test_runs.py`: a test file run on head and on base, in separate copies of the
      code, limited to the allowed test commands
- [x] `findings.py`: folding candidates about the same defect into one finding
- [x] `models.py`: one model call with tools, tested against a made-up server reply
- [x] The two prompts
- [x] `review.py`: the reviewers at the same time, the test-run limit per model, the
      spending caps, and a review that is not completed when a reviewer does not answer
- [x] `verify.py`: critical, `pre_existing` or suggestion from a reproduction's two
      results
- [x] The second round: settle a finding by rerunning its reproduction, and allow a new
      critical only on lines changed since the last reviewed commit
- [x] The most findings per round: 15 suggestions and 5 pre-existing defects, with the
      count of those left out
- [x] `cli.py`, and the `ai-code-review` command in `pyproject.toml`
- [x] One real review of a small change in this repo, after the user approves the models
      and the expected cost
- [x] Review the work as `docs/agents/REVIEW.md` describes, and fix what it finds
- [ ] Close this file

## Open questions

- None.

## Notes for the next session

The first real review ran on Dec 4 2026, of commit `5116d17` against `a2b1425`. It
completed for $0.65 with three suggestions and no critical, and the gate passed.

What that run showed:

- All three reviewers answered with the JSON object asked for, and OpenRouter's replies
  carried the cost.
- Two reviewers raised the same two findings, and each pair was folded into one.
- The command printed nothing for several minutes, until the end.

A second real review ran the same day on a throwaway branch with one planted defect:
the round cap check in `gate.py` changed from `>=` to `>`. It cost $0.35.

- All three reviewers raised it, and the three candidates were folded into one finding.
- The verifier, called through the Anthropic API, wrote a pytest file that named
  `docs/SPEC.md:74` as the source of its input.
- The core ran that file itself: it failed on the head and passed on the base, so the
  finding was a critical and the gate failed.
- After the defect was undone, the next review reran the stored reproduction, settled
  the critical without a model call, and the gate passed.

Still not shown by a real run:

- A Vitest run. A copy of the code for a test run holds only committed files and borrows
  the checkout's `node_modules` folder when there is one.
- The Anthropic prices in `models.py` against a bill.
- A second review that calls the models, with a new critical limited to changed lines.

Small things to fix: the command prints nothing until the end, a clean review prints
"Round 0", the gate prints "1 open critical findings", and the findings file does not
record the cost of each model.

Limits of the rules as built, to look at in the replay on past changes:

- A reproduction must pass on the base. A test of a function the change adds cannot,
  so a defect in new code that no existing entry point reaches ends as a suggestion.
- A critical is settled only while its reproduction passes on the new head. If the fix
  removes the code the reproduction imports, the critical stays open.
- A reproduction passes when its command leaves with 0, and the rerun uses the head's
  own test setup. A head that makes every test pass or skip would settle a critical.
- "A test failed" is read as exit code 1. Vitest also leaves with 1 when it cannot load
  the file, so a broken Vitest run on head with a passing base would make a critical.
- The model keys are removed from a test run's environment. On a person's machine the
  run can still open this repo's `.env` by its path.
- The spending cap is checked before each call. Reviewers that are mid-call when it is
  reached each finish that call, so a review can end a little over its cap.
- Any change to a lint or coverage settings file is a critical, and only undoing the
  change settles it.
- Two candidates are the same defect when they are about the same line of the same file.

What the replay on past changes must report, to decide whether a critical needs a
second kind of evidence:

- How many real defects ended as suggestions because no reproduction could be written.
- Of the findings that every reviewer raised and that had no reproduction, how many were
  real. A finding's `raised_by` names its reviewers. If nearly all were real, "raised by
  every reviewer" becomes a kind of evidence a project can turn on in its settings.

How the parts fit:

- The base that the test runs and the weakened checks use is `Scope.merge_base`, the
  commit where the change left the base branch. Settings and the project's rules are
  read from the base commit given to `run`.
- A run counts as a failed test only when it leaves with exit code 1 inside the time
  limit. pytest leaves with another code when it cannot collect the file.
- The default pytest command is `uv run pytest -o addopts=""`. With the project's own
  options, a run of one passing test file failed on this repo's coverage threshold.
- `run` uses the file at `--out` as the last review's findings file when it exists and
  its commit leads to the one under review. A file given with `--previous` is always
  used.
- `gate` fails a findings file that is not a review of the commit given as `--head`.
- Every earlier critical is checked again at each review, a settled one included, so a
  defect that comes back is open again without a model saying so.
- A copy of the code is written through an index of its own with `git read-tree` and
  `git checkout-index`, so a commit's export settings cannot leave a file out.
- A test run the core cannot make at all, such as a command that will not start, stops
  the review as not completed. A run refused for what the model asked makes the
  candidate a suggestion.
- A refusal by the verifier's model stops the review as not completed. The request does
  not ask the Anthropic API to fall back to another model.

The two keys, `OPENROUTER_API_KEY` and `ANTHROPIC_API_KEY`, come from the environment
or from `.env` at this repo's root, which git ignores. `.env.example` lists them.
`models.py` reads them, and `test_runs.py` removes them from every test run.
