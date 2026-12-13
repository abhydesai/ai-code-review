# The core in detail

What `docs/SPEC.md` leaves out about the core: the two commands, how each step decides,
the limits of the rules as built, and what the reviews of new changes have to count.

## The two commands

`ai-code-review run --base <commit> [--head <commit>] [--out <file>] [--previous <file>]
[--settings <file>] [--pull-request <number>]`
reviews the change and writes the findings file. It prints a line on standard error as
each step ends and the findings on standard output. It exits with 0 when the review
completed, with or without criticals, and with 1 when it did not.

- The last review's findings file is the one given with `--previous`. Without it, `run`
  uses the file at `--out` when it exists and its commit leads to the one under review.
- The findings file records what the review cost and how long it took, in total and
  for each model, and the version of the core that wrote it. Each finding names the
  reviewers that raised it and, in `raised_as_critical_by`, those that called it
  critical. The check for weakened checks is named there for a critical it makes. A
  finding written before this was recorded reads with no such list. A model's time runs from
  the question to its answer, tool calls included. A findings file in an earlier format
  is refused; one written before the times were recorded reads with no time.
- Each reviewer's answer is written, as the model returned it, to a folder named after
  the `--out` file: `findings.answers/` for `findings.json`, one `.txt` file per
  reviewer. The file is written when the answer arrives, before the core reads it, so
  it is there when the review stops later or the run is killed. Just before it asks
  the reviewers, a review removes the answers an earlier review left in the folder. A
  run that asks no reviewer leaves them. Nothing reads these files, and
  an answer that cannot be saved is reported and does not stop the review. The
  verifier's answers are not saved.
- Records. `AI_CODE_REVIEW_RECORDS_DIR` names the records folder. It is read from the
  environment, or from `.env` at this repo's root, as the model keys are. Without it
  nothing is recorded. A review on GitHub does not set it.
  - Before it calls any model, `run` checks the folder. A folder inside a git work
    tree that git does not ignore there stops `run` with an error that names the
    folder and the repo. This holds for any repo: the project under review, this repo
    or another. A folder that does not exist yet is checked from its nearest existing
    parent. The check asks git about the folder itself and does not look for files
    inside it that were committed before it was ignored.
  - At the end of every review, completed or not, `run` copies the findings file to
    `<records>/<project>/<change>/<time>-<commit>.json` and the answers folder beside
    it, with the suffix `.answers`. The project is the name of the checkout's folder.
    The change is a branch that points at the head commit, the checked out one first,
    with `/` written as `_`; it is the first 12 characters of the commit when no
    branch points at it. The commit is the one the findings file names, also when
    the checkout moved during the review. The time is UTC. `--pull-request <number>`
    puts `-pr<number>` before the suffix. A second record under the same name gets
    `-2` after the commit.
  - A copy that cannot be written is reported on standard error. The review's exit
    code and its findings file stay as they were.
  - Nothing in a review reads the records. A run that asks no reviewer leaves the
    answers of the review before it in place, and they are copied with its record.

`ai-code-review gate --findings <file> [--head <commit>] [--override-commit <commit>]
[--settings <file>]`
prints PASS or FAIL with the reasons, and exits with 0 or 1.

- It fails a findings file that is not a review of the commit given as `--head`.
- An override lifts the round cap for the commit it names and nothing else. It does not
  pass an open critical or a review that did not complete.

## The commands that read the records

Both need `AI_CODE_REVIEW_RECORDS_DIR` and stop with an error without it, or when
git would track the folder it names.

`ai-code-review taken [--checkout <folder>] [--change <name>] <finding id>...` records
that the findings were taken into the code.

- The project is the name of the checkout's folder. Each id is looked up in that
  project's recorded reviews and added to `taken.json` in the folder of the change
  that holds it.
- An id that no recorded review holds is refused. An id that several changes hold is
  refused until `--change` names one, because a finding's id comes from its file and
  line, which two changes can share. `--change` takes the folder's name or the
  branch's.
- When one id is refused, none of the ids given is recorded.

`ai-code-review stats [--project <name>]` prints one row for each project, change,
recorded review and model.

| Column | What it counts |
|---|---|
| PR | The number given to `run` with `--pull-request` |
| Round | A completed review of a new head commit of the change, numbered in order of time. A later completed review of the same commit has the same number. A review that did not complete says so here and counts no findings |
| Reviewed | The time in the record's name, which tells two reviews of one round apart |
| Criticals raised | Findings the model called critical, as each finding's `raised_as_critical_by` names them |
| Criticals confirmed | Of those, the ones that ended as `critical` |
| Suggestions | Findings the model raised that ended as suggestions, the criticals that were not confirmed among them |
| Suggestions taken | Of those, the ones listed in the change's `taken.json` |
| Shared | The model's findings that another model also raised |
| Cost, Seconds | The model's cost and time in the findings file |

- A finding counts in the review that first reported it. A later review carries it in
  its findings file and does not count it again.
- A finding several models raised counts for each of them.
- Anything that raised a finding has a row. The check for weakened checks, which calls
  no model, appears as `ai-code-review`.
- A file in the records folder that this version cannot read as a findings file is
  left out and named on standard error.
- Two findings about the same defect on different lines are two findings, as in the
  review itself.
- A finding written before version 2026.12.13.2 does not name who called it critical.
  For such a finding every model that raised it is counted, when it ended as
  `critical` or `pre_existing`, or as a suggestion in which a line starts with
  "Raised as critical.". That reading covers the ways the core wrote the note, and a
  reviewer's own line that starts with it is counted too.
- A change is a branch's name. A branch name used again for a later pull request
  continues the earlier one's rounds and its taken findings.
- A suggestion that a later review reports again is counted for the models of the
  review that first reported it.

## How each step decides

- Scope. The diff starts at the commit where the change left the base branch. The
  project's rules are read from the base commit given to `run`. Settings are read from
  the file named with `--settings`, or else from `.ai-code-review.toml` in the checkout
  as it is on disk, uncommitted edits included; `gate` reads them the same way.
- Weakened checks. An added skip is a critical. A deleted test file, a test file
  renamed so that it is no longer run, and a test file that loses more tests than it
  gains are reported as suggestions. Any change to a lint
  or coverage settings file is reported as a suggestion, and so is a change under the
  lint, coverage or test tables of `pyproject.toml` and the scripts of `package.json`.
  The comparison does not look at which setting changed or in which direction, so a
  changed setting never fails the gate. Settings added where the base had none for
  that tool are not
  flagged: a new settings file, or a table the base's file did not have, when the base
  holds no settings for the same tool in that folder or a folder above it. A new
  `pytest.ini` beside a `pyproject.toml` with pytest settings is flagged, because it
  takes over from them. A skip that was only moved, a test that was renamed and a test
  that moved to another file are not flagged.
- Review. A reviewer whose answer is empty, is not the JSON object asked for, or holds
  a finding without a path or a title is asked once more, in the same conversation,
  with the problem named. Its first answer is saved beside its second, as
  `<model>.first-answer.txt`. If the second answer has a problem too, the reviewer
  counts as not answering. A reviewer that OpenRouter reports as stopped by its output
  limit, by a content filter or by an error counts as not answering and is not asked
  again. A model key in a saved answer is replaced by the variable's name.
- Merge. Two candidates are the same defect when they are about the same line of the
  same file.
- Test runs. A copy of the code holds only committed files, written with
  `git read-tree` and `git checkout-index` through an index of its own. It borrows the
  checkout's `node_modules` folder when there is one. The test file must be new, at a
  plain path inside the copy. The default pytest command is
  `uv run pytest -o addopts=""`, because a project's own pytest options can fail a run
  whose one test passed, for example on a coverage threshold.
- Test launcher. When the environment variable `AI_CODE_REVIEW_TEST_LAUNCHER` names an
  executable, by its full path or by a name on `PATH`, the core starts each test run
  through it, in the copy's folder, as `<launcher> <side> <test command...>`, where the
  side is `head` or `base`. The launcher gets the time limit in
  `AI_CODE_REVIEW_TEST_TIME_LIMIT_SECONDS` and leaves with the test command's exit code.
  An exit code of 125, 126 or 127 means the launcher could not run the test at all, and
  is treated like a command that will not start. The GitHub wrapper uses this to run
  tests in a container. Without the variable, test runs are made directly.
- Verification. A run counts as a failed test only when it leaves with exit code 1
  inside the time limit. A test run the core cannot make at all, such as a command that
  will not start, stops the review as not completed, whether a reviewer asked for the
  run, it is the verifier's reproduction or it is the rerun of an earlier critical.
  When the rerun stops the review, no model is called and the earlier criticals stay
  as the last review left them. A run refused for what the model asked is reported to
  the reviewer that asked, makes the verifier's candidate a suggestion, and leaves an
  earlier critical open. A refusal by the verifier's
  model stops the review as not completed. The file a reproduction names as the source
  of its input must exist at the head commit or be one the verifier was given, such as
  the work's file after its deletion.
- Findings log. Every earlier critical is checked again at each review, a settled one
  included, so a defect that comes back is open again without a model saying so. A
  weakened check is open while the change still weakens it.
- Most findings per round. Every critical is kept. Suggestions and pre-existing defects
  past the limit are left out and counted.

The two keys, `OPENROUTER_API_KEY` and `ANTHROPIC_API_KEY`, come from the environment
or from `.env` at this repo's root, which git ignores. `.env.example` lists them.
Whitespace around a key is removed. A key that holds a character an HTTP header
cannot carry stops the review with an error that names the variable. The reason a
review did not complete never shows a key: an error raised while a request is built or
sent is reported by its kind, and the keys' values are replaced by the variables' names
before the reason is written to the findings file.

## Limits of the rules as built

- A reproduction must pass on the base. A test of a function the change adds cannot, so
  a defect in new code that no existing entry point reaches ends as a suggestion.
- A critical is settled only while its reproduction passes on the new head. If the fix
  removes the code the reproduction imports, the critical stays open.
- A reproduction passes when its command leaves with 0, and the rerun uses the head's
  own test setup. A head that makes every test pass or skip would settle a critical.
- "A test failed" is read as exit code 1. Vitest also leaves with 1 when it cannot load
  the file, so a broken Vitest run on head with a passing base would make a critical.
- The model keys and `AI_CODE_REVIEW_RECORDS_DIR` are removed from a test run's
  environment. On a person's machine the run can still open this repo's `.env` by its
  path.
- A review that stops reports none of the findings its reviewers returned, although
  they were paid. The answers saved beside the findings file are not checked, and a
  second review of the same commit pays every reviewer again.
- The spending cap is checked before each call. Reviewers that are mid-call when it is
  reached each finish that call, so a review can end a little over its cap.
- A change that loosens an existing check's settings, such as a lowered coverage
  floor, does not fail the gate. It is reported as a suggestion that says which
  settings changed, and a person has to read it.
- A change that deletes tests does not fail the gate. It is reported as a suggestion
  that names the file or the tests, and a person has to read it.
- A critical that an earlier version raised for a changed setting or a deleted test is
  settled by the next review of that pull request, and that review does not post the
  new suggestion in its place.
- Settings added where the base had none for that tool are not flagged, whatever they
  hold. A project that ran a tool on its defaults can loosen it with a first settings
  file, and only a reviewer model would report that. The reviewer's prompt asks for it.
- The check for settings the base already has reads a tool's own files, the tables of
  `pyproject.toml` and `package.json`, and the pytest and coverage sections of
  `setup.cfg` and `tox.ini`. Settings kept anywhere else, such as Vitest's in
  `vite.config.ts`, are not seen, so a new file that takes over from them is not
  flagged. The check handles the common cases and is not tested against someone
  trying to get past it. A folder whose name is not valid UTF-8 hides its settings
  from it.
- A settings file renamed so that its tool no longer reads it, such as `ruff.toml` to
  `ruff.toml.bak`, is not flagged. A deleted settings file is.
- An empty `package.json` added in a folder hides the scripts of the one above it from
  the check for settings the base already has.
- `_work_files` in `scope.py` and `list_files` in `tools_for_models.py` read file names
  from git without `-z`, so a name git puts in quotes is not read as it is on disk.

## Not yet shown by a real review

- The Anthropic prices in `models.py` against a bill.
- A second review that calls the models, with a new critical limited to changed lines.

## What the reviews of new changes must count

These two counts decide whether a critical needs a second kind of evidence:

- How many real defects ended as suggestions because no reproduction could be written.
- Of the findings that every reviewer raised and that had no reproduction, how many were
  real. A finding's `raised_by` names its reviewers.
