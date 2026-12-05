# Spec

How the whole app works. Update it in the same change that alters how the app works.

## Keeping this file short

This file stays an overview that can be read in one sitting. When a section grows past
about a page, move its detail to `docs/spec/<area>.md` and leave here a short summary with
a link to that file. A reader starts here and opens only the area files the task needs.

## What the app does

`ai-code-review` reviews a code change with AI models and reports findings the way a
person's review does. It is for repos started from `agent-repo-template`, where coding
agents write most of the code with one person.

It runs in two places with the same program and the same rules:

- On a person's machine before a push. It prints the findings.
- On GitHub for every pull request. It posts the findings as review comments and posts a
  pass or fail check named `AI code review`.

A finding is one of three kinds:

- `critical`: a defect the change introduces, shown by evidence the program checked
  itself. A critical fails the check.
- `suggestion`: anything else worth saying. It never fails the check.
- `pre_existing`: a defect that was there before the change. It never fails the check.

The review never merges, never pushes and never approves. The person merges.

## What is built

The core is built: `ai-code-review run` and `ai-code-review gate` work on a person's
machine. The rest of this file describes the whole app as designed. These parts of it do
not exist yet:

- The workflows of the GitHub wrapper. The code that fetches the last findings file,
  posts the review and sets the check is built in `github_wrapper/`, and no workflow
  runs it yet, so nothing is posted and no check is set.
- `ai-code-review stats`.
- The container for test runs is built in `github_wrapper/` and no workflow uses it
  yet. A test run is made directly on the machine, unless the environment names a test
  launcher, as `docs/spec/core.md` describes.
- The lookup for a claim that a package version or a URL does not exist. Every such
  claim is dropped.

Update this list in the change that builds one of them.

## How it works

There are two layers. The core does the reviewing and knows nothing about GitHub. The
GitHub wrapper starts the core and publishes its result.

### The core

`ai-code-review run` takes a checkout, a base commit and a head commit, and writes a
findings file. It works in this order:

1. Scope. It computes the diff and reads the project's standards, spec, decisions and
   area notes from the base commit, so a change cannot relax its own review. It reads
   the work's file from `docs/work/` as it last existed, because that file is deleted
   before a merge.
2. Weakened checks. Without a model, it flags edits that weaken the project's checks:
   changed lint or coverage settings, added skips, deleted tests.
3. Review. Each reviewer model reads the whole diff, with read-only access to the repo's
   files, and returns candidate findings. The reviewers run at the same time and do not
   see each other's findings. The review completes only when every reviewer has
   answered. They have no shell and no web access. They have one tool that runs code: a
   reviewer writes a test file and the core runs it with an allowed test command, on
   the head commit and on the base, and returns both results. The verifier has the same
   tool.
4. Merge. Candidates about the same defect are folded into one finding.
5. Verification. A critical candidate stays critical only if the core confirms its
   evidence:
   - a test or command that the core runs itself, which fails on the head commit and
     passes on the base, and whose input names where it comes from: a fixture, a line of
     the spec, a schema at a public entry point or an existing caller;
   - or a weakened check from step 2.

   A reproduction that also fails on the base makes the finding `pre_existing`. A
   candidate without confirmed evidence becomes a suggestion. A claim that a package
   version or a URL does not exist is dropped unless the core's own lookup confirms it.
6. Findings log. The findings file of one run is the input of the next. A finding is
   settled when its stored reproduction passes, never because a model stopped mentioning
   it. From the second round, a new critical is allowed only on lines changed since the
   last reviewed commit.

`ai-code-review gate` reads a findings file and decides pass or fail. It passes only when
the review completed and no critical is open. A round is a completed review of a new
commit that ends with an open critical. The gate warns at three rounds and fails at six
until a person overrides it.

A review that did not complete is its own result and is never a pass.

The commands' options, how each step decides, and the limits of the rules as built are
in `docs/spec/core.md`.

### The GitHub wrapper

One reusable workflow, called from a thin workflow in each project. It runs from the
default branch's copy, so a pull request cannot edit the review that judges it. It has
two jobs:

- The review job holds the model keys and no GitHub write access. Code from the pull
  request runs only inside a container that holds no keys and has no network. The core
  starts that container for each test run a model asks for and for each reproduction.
- The gate job holds GitHub write access and no model keys, and never checks out the
  pull request's code. It posts the review comments and the check.

Nothing is posted for a draft. The findings log is kept as an artifact of the workflow
run. The override is a manual start of the workflow by a person, tied to one commit.

The check starts as advisory: it is visible and does not block a merge. The person makes
it required in the branch rules once 20 pull requests and 15 checked criticals show at
most 1 wrong critical in 10. `ai-code-review stats` reports those numbers.

### What differs between the two places

The rules and the program are the same. Three things around them differ:

- On GitHub, reproductions run in a container with no network. On a person's machine
  they run directly, with the model keys removed from their environment.
- On GitHub the findings are posted and the check is set. Locally they are printed.
- On GitHub the findings log is fetched and saved by the wrapper. Locally it is a file.

## Settings

A project may carry one settings file, `.ai-code-review.toml`, at its root. The file is
optional. Each setting is a plain value, and there are no named levels that set several
at once.

| Setting | Without the file |
|---|---|
| Reviewers: the models that each read the whole diff | `openai/gpt-6.2-sol`, `google/gemini-4-carbon` and `moonshotai/kimi-k3.1-pro`, through OpenRouter |
| Which kinds of evidence can make a critical | A test or command the core runs, and a weakened check |
| Round cap and round warning | 6 and 3 |
| Spending caps: for one review of a commit, and for one pull request across its rounds | $2 and $10. A review that reaches a cap stops as not completed |
| Most findings per round | No limit on criticals, 15 suggestions, 5 pre-existing defects. The round says how many were left out |
| Excluded paths: the paths the review skips | None |
| Test commands: what the core may run as a reproduction | pytest and Vitest, each on one test file. The pytest command sets the project's own pytest options aside |
| Test runs one model may ask for in one review | 3 |
| Verifier: the model that writes the reproduction for a critical candidate | `claude-opus-5-5`, through the Anthropic API |

Three rules hold whatever the file says:

- A review that did not complete is never a pass.
- A critical always needs evidence the core checked.
- Settings are read from the base branch, so a change cannot relax its own review.

## Versions

The version is a date, such as `2026.12.4`, set in `pyproject.toml`. A change gets a new
version when it alters how a review behaves: the rules, the default settings, the prompts
or the findings file. A second version on the same day adds a number, as in
`2026.12.4.1`. Each version has a git tag of the same name.

`ai-code-review --version` prints the version, and each findings file records the version
that wrote it.

## Areas

- Core: `ai_code_review/`. Built first, on a person's machine. Detail in
  `docs/spec/core.md`.
- GitHub wrapper: `github_wrapper/` and `.github/workflows/`. Partly built. Its design
  is in `docs/work/github-wrapper.md` while it is being built.
