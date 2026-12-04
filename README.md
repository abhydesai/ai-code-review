# AI code review

An AI review of a code change. Several models read the change and report findings, and a
finding can block a merge only when a test the program ran itself confirms it.

It is for repos where coding agents write most of the code with one person. The review
never merges, pushes or approves. The person merges.

## What is built

The core is built and runs on your machine: two commands, `ai-code-review run` and
`ai-code-review gate`. The GitHub wrapper, which would run the same review on every pull
request and post the result, is not built yet. `docs/SPEC.md` lists what exists and what
does not under "What is built".

## How a review works

![ai-code-review run reads the diff from your project's checkout, asks the reviewer
models and the verifier model, runs each test file on temporary copies of the head and
the base, and writes findings.json. ai-code-review gate reads that file and prints PASS
or FAIL.](docs/images/how-a-review-runs.svg)

1. The program computes the diff between two commits. It reads the project's standards,
   spec and decisions from the base commit, so a change cannot relax its own review.
2. Without a model, it flags edits that weaken the project's checks: changed lint or
   coverage settings, added skips, deleted tests.
3. Each reviewer model reads the whole diff and returns candidate findings. The reviewers
   run at the same time and do not see each other's answers. They can read the repo's
   committed files and run a test file they write. They have no shell and no web access.
4. Candidates about the same line are folded into one finding.
5. For each candidate a reviewer calls critical, a verifier model writes a test. The
   program runs that test on the head commit and on the base.

A finding ends as one of three kinds:

| Kind | When | Blocks |
|---|---|---|
| `critical` | The test fails on the head commit and passes on the base, or the change weakens a check | Yes |
| `pre_existing` | The test fails on both commits | No |
| `suggestion` | Everything else, including a critical that no test confirmed | No |

A critical is settled when its test passes on a later commit, and not because a model
stopped mentioning it.

## Set up

You need Python 3.12 or later, `uv` and `git`.

```
git clone https://github.com/abhydesai/ai-code-review.git
cd ai-code-review
uv sync
cp .env.example .env
```

Then put two keys in `.env`: `OPENROUTER_API_KEY` for the reviewers and
`ANTHROPIC_API_KEY` for the verifier. Git ignores `.env`. The keys can also be set in the
environment.

By default the reviewers are `openai/gpt-6.2-sol`, `google/gemini-4-carbon` and
`moonshotai/kimi-k3.1-pro`, and the verifier is `claude-opus-5-5`. A review sends the diff
to each of them.

A review calls paid model APIs. It stops, as not completed, when it reaches the spending
cap for one review.

## Review a change

Run these from this repo's folder. `--checkout` is the project to review, `--base` is the
commit or branch the change starts from, and `--head` is the commit to review (`HEAD` when
left out).

```
uv run ai-code-review run --checkout ~/code/my-project --base main --out findings.json
uv run ai-code-review gate --checkout ~/code/my-project --findings findings.json
```

`run` prints a line as each step ends, then the findings, and writes the findings file.
It exits with 0 when the review completed, with or without criticals.

`gate` prints PASS or FAIL with the reasons. It passes only when the review completed, no
critical is open, and the change has not reached the round cap.

After a fix, run both again with the same `--out`. The findings file of one review is the
input of the next: it carries the open criticals, the count of rounds and the cost so far.

By default the program runs a model's test with pytest or Vitest, so the project under
review needs one of them set up.

## Good practice

**Review a small change.** Each reviewer reads the whole diff at once, and a reviewer
given too much to read can make mistakes. For large work, review each stage as it is
finished.

**Say in the code what it is not meant to handle.** After a fix, reviewers tend to look
further into the same kind of defect, for example more and more unusual file names. Where
the code is not meant to handle a case, say so in a comment beside it. The reviewers read
the comment and take it into account.

A critical that is already open stays open until its test passes, whatever a comment
says. To have the reviewers judge the change again with the comment in place, run the
review with a new findings file.

## Settings

A project may carry one optional file, `.ai-code-review.toml`, at its root. It can set the
reviewer and verifier models, the spending caps, the round cap, the excluded paths and the
test commands. It is read from the base commit. The "Settings" table in `docs/SPEC.md`
lists every setting and its default.

## Versions

The version is a date, such as `2026.12.4`, and each version has a git tag of the same
name. A change gets a new version when it alters how a review behaves, so a change to the
documents alone does not.

```
uv run ai-code-review --version
```

Each findings file also records the version that wrote it. `CHANGELOG.md` lists what
changed in each version. To update, run `git pull` and `uv sync` in this repo's folder.

## Work on this repo

```
npm run check
```

That runs the formatter, the linter, the type checker, the secrets scan and the tests.
It needs Node for the `npm` scripts and `gitleaks` for the scan. The tests use made-up
model replies and call no paid API.

| File | What it holds |
|---|---|
| `AGENTS.md` | How to work in this repo |
| `docs/SPEC.md` | How the whole app works, and what is built |
| `docs/spec/core.md` | The core in detail, and the limits of its rules |
| `docs/DECISIONS.md` | What was chosen and what was turned down |
| `CHANGELOG.md` | What changed in each version |
| `docs/TECH_STACK.md` | The main technology choices |

## License

MIT. See `LICENSE`.
