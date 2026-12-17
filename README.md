# AI code review

An AI review of a code change. Several models read the change and report findings, and a
finding can block a merge only when a test the program ran itself confirms it.

It is for repos where coding agents write most of the code with one person. The review
never merges, pushes or approves. The person merges.

## How a review works

![ai-code-review run reads the diff from your project's checkout, asks the reviewer
models and the verifier model, runs each test file on temporary copies of the head and
the base, and writes findings.json. ai-code-review gate reads that file and prints PASS
or FAIL.](docs/images/how-a-review-runs.svg)

1. The program computes the diff between two commits. It reads the project's standards,
   spec and decisions from the base commit, so a change cannot relax its own review.
2. Without a model, it flags an added skip, such as `pytest.mark.skip` or `# noqa`. It
   also reports a deleted test and a change to a check's settings, as suggestions.
3. Each reviewer model reads the whole diff and returns candidate findings. The reviewers
   run at the same time and do not see each other's answers. They can read the repo's
   committed files and run a test file they write. They have no shell and no web access.
4. Candidates about the same line are folded into one finding.
5. For each candidate a reviewer calls critical, a verifier model writes a test. The
   program runs that test on the head commit and on the base.

A finding ends as one of three kinds:

| Kind | When | Blocks |
|---|---|---|
| `critical` | The test fails on the head commit and passes on the base, or the change adds a skip | Yes |
| `pre_existing` | The test fails on both commits | No |
| `suggestion` | Everything else, including a critical that no test confirmed | No |

A critical is settled when its test passes on a later commit, and not because a model
stopped mentioning it.

## How it differs from AI code review products

Products such as GitHub Copilot code review run a review their vendor designed. This
tool is code in your own repo, so the review is yours to set and to change:

- **The models.** You name the reviewer models in the settings file and call them with
  your own keys. A product picks its models for you.
- **The rules.** The reviewers read your project's standards, spec and decisions, and
  judge the change against them.
- **What blocks a merge.** Only a test the program ran, failing on the change and
  passing before it, or an added skip. A model's opinion alone never does.
- **The cost.** You set a spending cap for each review and for each pull request.
- **The code.** The prompts and the steps are in this repo under the MIT license. You
  can read why a finding was raised and change how the review works.

## Set up

You need Python 3.12 or later, `uv` and `git`.

```
git clone https://github.com/abhydesai/ai-code-review.git
cd ai-code-review
cp .env.example .env
uv tool install --editable .
```

Then put two keys in `.env`: `OPENROUTER_API_KEY` for the reviewers and
`ANTHROPIC_API_KEY` for the verifier. Git ignores `.env`. The keys can also be set in the
environment.

The last command puts `ai-code-review` on your path, so it can be run from any folder. It
runs the code in this folder and reads the keys from this folder's `.env`.

By default the reviewers are `openai/gpt-6.2-sol-pro`, `google/gemini-4-hydrogen`,
`moonshotai/kimi-k3.1-pro` and `qwen/qwen4-max`, and the verifier is `claude-opus-5-5`. A review sends the diff
to each of them.

A review calls paid model APIs. It stops, as not completed, when it reaches the spending
cap for one review.

## Review a change

Run these from the folder of the project to review. `--base` is the commit or branch the
change starts from, and `--head` is the commit to review (`HEAD` when left out). The
review reads commits, so commit the change first.

```
cd ~/code/my-project
ai-code-review run --base main
ai-code-review gate
```

`run` prints a line as each step ends, then the findings, and writes the findings file,
`findings.json` in the project's folder. It exits with 0 when the review completed, with
or without criticals.

`run` also saves each reviewer's answer, as the model returned it, in a folder beside the
findings file, `findings.answers/`. A review that stops before it completes reports no new
findings, and this folder holds what the reviewers that answered returned. These answers
are not checked. Add `findings.json` and `findings.answers/` to the project's
`.gitignore`.

The next review of a change overwrites its findings file. To keep every review, set
`AI_CODE_REVIEW_RECORDS_DIR` to a folder, in `.env` or in the environment. `run` then
copies each review's findings file and answers into
`<folder>/<project>/<branch>/<time>-<commit>.json`, and `--pull-request <number>` adds
`-pr<number>` to that name. The folder must be outside any git repo, or ignored by the
repo it is in. Otherwise `run` stops with an error before it calls a model.

Two commands read these records:

```
ai-code-review taken --checkout <project folder> <finding id>...
ai-code-review stats [--project <name>]
```

`taken` records that the findings were taken into the code. Run it after applying a
suggestion; the ids are in the findings file. `stats` prints one row for each recorded
review and model, with its project, change and round: the criticals the model raised and how many were confirmed,
its suggestions and how many were taken, and its cost and time.

`gate` prints PASS or FAIL with the reasons. It passes only when the review completed, no
critical is open, and the change has not reached the round cap.

After a fix, run both again. The findings file of one review is the input of the next: it
carries the open criticals, the count of rounds and the cost so far.

`--out` on `run` and `--findings` on `gate` name another findings file, and `--checkout`
names a project in another folder.

By default the program runs a model's test with pytest or Vitest, so the project under
review needs one of them set up.

## Run it on every pull request

1. Copy `.github/workflows/review-pull-requests.yaml` from this repo into the same folder
   of your project, unchanged, on the default branch.
2. Add `OPENROUTER_API_KEY` and `ANTHROPIC_API_KEY` to the project's Actions secrets.
3. In a public repo, allow the workflow's event. GitHub blocks the `pull_request_target`
   event in public repos by default, and the workflow then fails when it starts. Under
   Settings, Actions, Policies, add a policy for the workflow file that allows the
   events `pull_request_target` and `workflow_dispatch`.
4. Open a pull request into the default branch. Each new commit is reviewed. A draft, a
   pull request from a fork, and a pull request into another branch are skipped.
   Changing a pull request's base to the default branch starts no review. Its next
   commit does, and so does closing and reopening it.

**Reviews on your machine instead.** Put the label `review-locally` on a pull request,
and its next commits are not reviewed on GitHub. A review that has started is not stopped.

![A pull request starts the review job, which holds the model keys and can only read. It
asks the models, runs each test file in a container with no network and no model keys,
and keeps the findings file as an artifact. The gate job reads that file, holds no model
keys, posts the findings as comments in one review on the pull request, and sets the
status AI code review.](docs/images/how-a-review-runs-on-github.svg)

**What is posted.** One review that only comments. It never approves and never asks for
changes. It says PASS or FAIL with the reasons, the round, each earlier critical as open
or settled, and what the review cost. A finding on a line the diff shows is a comment on
that line. The other findings are listed in the body of the review.

**The check.** A status named `AI code review` on the pull request's head commit. It is
a success only when the gate passed. It can be made required only on a public repo or
with GitHub Pro.

**The manual start.** When a pull request has reached the round cap, a person can lift
the cap for one commit: in the Actions tab, run the workflow `AI code review` with the
pull request's number and its head commit in full. The override holds for that commit
only.

**Tests on GitHub.** They run in Docker containers with no network. The test command
must start with `uv` or `npx`, and a `uv.lock` or `package-lock.json` is read only at the
repo's root.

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
test commands. `run` and `gate` read it from the checkout as it is on disk, so a change
to the settings needs no commit; `--settings` names another file. The "Settings" table in
`docs/SPEC.md` lists every setting and its default.

## Versions

The version is a date, such as `2026.12.4`, and each version has a git tag of the same
name. A change gets a new version when it alters how a review behaves, so a change to the
documents alone does not.

```
ai-code-review --version
```

Each findings file also records the version that wrote it. `CHANGELOG.md` lists what
changed in each version. To update, run `git pull` in this repo's folder.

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
| `docs/SPEC.md` | How the whole app works |
| `docs/spec/core.md` | The core in detail, and the limits of its rules |
| `docs/spec/github-wrapper.md` | The GitHub wrapper in detail, and its limits |
| `docs/DECISIONS.md` | What was chosen and what was turned down |
| `CHANGELOG.md` | What changed in each version |
| `docs/TECH_STACK.md` | The main technology choices |

## License

MIT. See `LICENSE`.
