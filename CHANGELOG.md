# Changelog

What changed in each version that a user of `ai-code-review` would notice. The newest
version is first.

## 2026.12.16

- The default reviewers are now `openai/gpt-6.2-sol-pro`, `google/gemini-4-hydrogen`,
  `moonshotai/kimi-k3.1-pro` and `qwen/qwen4-max`: `google/gemini-4-hydrogen` replaces
  `google/gemini-4-carbon`. A project that names its reviewers in `.ai-code-review.toml`
  is not changed.

## 2026.12.13.2

- Each finding in the findings file names the reviewers that called it critical, in
  `raised_as_critical_by`, whatever kind it ended as. A findings file from an earlier
  version still reads. A version before this one refuses a findings file that this
  one wrote.
- `stats` counts a critical for the models the finding names, so a model that raised
  the same finding as a suggestion is not counted. For a finding from an earlier
  version, it counts every model that raised it, and takes a suggestion as raised as
  critical when a line of its text starts with the note that says so; a suggestion
  that quoted the note inside a sentence was counted too.
- `stats` shows when each review was recorded, in the column `Reviewed`. A commit
  reviewed again after another one keeps its round number. Two records under the
  same time, commit and pull request are read in the order they were written. A model
  that spent time and no money has a row.
- `taken` and `stats` refuse a records folder git would track, as `run` does, and
  `--change` takes a branch name with a slash.

## 2026.12.13.1

- `ai-code-review taken <finding id>...` records the findings of a recorded review that
  were taken into the code. `ai-code-review stats` prints, for each project, change,
  round and model, the criticals the model raised and how many were confirmed, its
  suggestions and how many were taken, and its cost and time. Both read the folder
  that `AI_CODE_REVIEW_RECORDS_DIR` names.
- A record is filed under the commit its findings file names, also when the checkout
  moved during the review. A detached checkout is no longer taken for a branch. A
  second record under the same name is kept beside the first.

## 2026.12.13

- `run` keeps a copy of every review when `AI_CODE_REVIEW_RECORDS_DIR` names a folder,
  in the environment or in `.env`: the findings file and the reviewers' answers, under
  the project and the branch. `--pull-request <number>` adds the number to the copy's
  name. A folder inside a git repo that the repo does not ignore stops `run` with an
  error before any model is called. Without the variable nothing changes.

## 2026.12.9

- On GitHub, a pull request with the label `review-locally` is not reviewed, from its next
  commit on. Projects need no new copy of the workflow file.
- The default spending cap for one pull request across its rounds is $20. It was $10. A
  project that sets `spending_cap_per_pull_request_usd` is not affected.

## 2026.12.8

- The default reviewers are now `openai/gpt-6.2-sol-pro`, `google/gemini-4-carbon`,
  `moonshotai/kimi-k3.1-pro` and `qwen/qwen4-max`: `openai/gpt-6.2-sol` is replaced by
  its pro model, and `qwen/qwen4-max` is added as a fourth. A project that sets
  `reviewers` in `.ai-code-review.toml` is not affected.
- The default spending cap for one review is $6. It was $2.50. A project that sets
  `spending_cap_per_review_usd` is not affected.

## 2026.12.7

- `run` and `gate` read `.ai-code-review.toml` from the checkout as it is on disk, with
  uncommitted edits, in place of the base commit. `--settings <file>` names another
  file. On GitHub the workflow checks out the default branch, so a pull request still
  cannot change its own review.

## 2026.12.6

- The findings file records how long the review took, in `seconds`, and how long each
  model took, in `seconds_by_model`. A model's time runs from the question to its
  answer, with its tool calls and a second ask; the verifier's time adds up over every
  critical it checked. A findings file written before this version has neither field
  and reads with no time.

## 2026.12.5.3

- A reviewer whose answer cannot be read is asked once more, in the same conversation,
  with the problem named. The review stops as not completed only when the second
  answer cannot be read either. The first answer is saved beside the second, as
  `<model>.first-answer.txt`.
- A reviewer that stopped at its output limit, at a content filter or on an error is
  reported with that reason, for example "stopped without an answer: length". It was
  reported as an answer that was not the JSON object asked for. An empty answer is
  reported as empty.
- On GitHub, the reviewers' answers are kept as a second artifact of the run,
  `ai-code-review-answers-pr-<number>`. A model key in a saved answer is replaced by
  the variable's name.

## 2026.12.5.2

- A model key written in an escaped form, as Python or JSON writes it, is also
  replaced in the reason a review did not complete. A key in a server's reply is
  replaced before the reply is cut to its first 300 characters.
- A reply from a model's server that is not JSON is reported as such, with where the
  JSON broke.
- A `.env` file that cannot be read stops the review with an error that names the
  file. It ended the run with a traceback before.

## 2026.12.5.1

- A model key no longer appears in the reason a review did not complete. A review on
  Dec 5 2026 posted an OpenRouter key in its comment on a pull request, because the
  key's secret ended with a newline and the error that refused it quoted the key.
  Three things changed:
  - An error raised while a request to a model is built or sent is reported by its
    kind, without the error's own text.
  - Whitespace around a key is removed when the key is read, so a secret saved with a
    newline at its end works. A key that still holds a character an HTTP header
    cannot carry stops the review with an error that names the variable and does not
    show its value.
  - The values of `OPENROUTER_API_KEY` and `ANTHROPIC_API_KEY` are replaced by the
    variables' names in the reason before it is written to the findings file, which
    the review comment and the commit status are built from.

## 2026.12.5

- The gate job no longer fails when GitHub answers the post of the review with a
  server error and has kept the review. After a server error or no answer, the job
  looks for the review on the pull request. It posts once more only when the review is
  not there, and fails only when it is still not there after that.

## 2026.12.4.8

- The default spending cap for one review is $2.50. It was $2. A project that sets
  `spending_cap_per_review_usd` in its settings file keeps its own value.

## 2026.12.4.7

- `run` saves each reviewer's answer, as the model returned it, in a folder beside the
  findings file: `findings.answers/` for `findings.json`. A review that stops before
  it completes still reports no new findings, and the folder holds what the reviewers
  that answered returned.

## 2026.12.4.6

- A deleted test file, a test file renamed so that it is no longer run, and a test
  file that loses more tests than it gains are now reported as suggestions and no
  longer fail the gate. Of the checks made without a model, only an added skip still
  does.
- A critical that an earlier version raised for a deleted test is settled by the next
  review of the same pull request.

## 2026.12.4.5

- This is the first version that holds the GitHub wrapper. A project copies
  `.github/workflows/review-pull-requests.yaml` and adds the two model keys to its
  Actions secrets, and every pull request into its default branch is reviewed: the
  findings are posted as one review and a status named `AI code review` is set. "Run
  it on every pull request" in `README.md` has the steps.
- A change to the settings of a lint, coverage or test tool is now reported as a
  suggestion and no longer fails the gate. Before, any such change was a critical that
  only undoing the change could settle, also when it made the check stricter. An added
  skip and a deleted test still fail the gate.
- A critical that an earlier version raised for a changed setting is settled by the
  next review of the same pull request.

## 2026.12.4.4

- The environment variable `AI_CODE_REVIEW_TEST_LAUNCHER` can name an executable that
  starts each test run in place of the core, for example in a container. Without it,
  nothing changes.
- A test run that cannot be made at all, such as a test command that is not installed,
  now stops the review as not completed wherever it happens. Before, a reviewer was
  told its run was refused and the review went on, and an earlier critical whose rerun
  could not start was reopened.

## 2026.12.4.3

- Lint, coverage and test settings added where the base had none are no longer flagged
  as a weakened check. Before, the change that first set up a project's checks ended
  with criticals that only removing the checks could settle. A new settings file is
  still flagged when it takes over from settings the base has for the same tool.
- A reviewer reports a new settings file or table that loosens a tool.
- A review no longer looks for every way a value the project controls could go wrong,
  such as an unusual file name or a malformed response, unless the project's standards
  or spec ask for it.

## 2026.12.4.2

- A reproduction may take its input from a file the verifier was given, such as the
  work's file after its deletion. Before, such a reproduction was rejected and its
  critical became a suggestion.

## 2026.12.4.1

- The reviewer and verifier prompts were brought in line with the code. The verifier now
  returns a test that fails on both commits, so the finding is recorded as pre-existing.
- A reviewer reports a defect that was there before the change, as a suggestion.

## 2026.12.4

- The first dated version. `ai-code-review --version` prints the version.
- Each findings file records the version that wrote it. A findings file written before
  this version is refused.
