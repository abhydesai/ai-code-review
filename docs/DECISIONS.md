# Decisions

A dated log of decisions about this repo: what was chosen, and what was turned down or not
built.

## Keeping this log

- Add an entry when the user decides for or against something that someone might later
  question or redo, for example a feature that was considered and not built. Leave out
  routine implementation detail.
- Add new entries at the end. Don't edit old entries. To reverse a decision, add a new
  entry that names the one it replaces.
- Before proposing a new approach or feature, search this file for an earlier decision on
  it.
- When this file gets long, move the older entries to `docs/decisions/` and link to them
  from here.

## Entry format

```markdown
### YYYY-MM-DD: the decision in one sentence

- Why: the reason, in a sentence or two.
- Rejected or not built: what was turned down, and why.
```

## Log

### 2026-12-03: the project is named `ai-code-review`

- Why: it says what the thing does, and needs no explanation on a pull request.
- Rejected or not built: "Crosscheck", a coined name that would need explaining.

### 2026-12-03: a core with nothing GitHub-specific, and a GitHub wrapper around it

- Why: the same review runs on a person's machine before a push and on GitHub, under one
  set of rules.
- Rejected or not built: the review written as prompts inside a GitHub workflow.

### 2026-12-03: the gate fails at six rounds and warns at three

- Why: more than six rounds usually means the implementation or the spec has a problem,
  and a person should look.
- Rejected or not built: a cap of four.

### 2026-12-03: area notes live in one file, `docs/agents/AREAS.md`, in each project

- Why: one file is the least to maintain, and it is absent until a repeated finding
  needs it.
- Rejected or not built: a folder of notes with an index; an index inside a settings
  file.

### 2026-12-03: the check becomes required after 20 pull requests and 15 checked criticals with at most 1 wrong in 10

- Why: the check should block a merge only once its criticals are nearly always real.
  The person changes the branch rules by hand.
- Rejected or not built: 20 pull requests with 15 wrong in 100; 50 pull requests with 1
  wrong in 20.

### 2026-12-03: a project may carry one optional settings file, `.ai-code-review.toml`, and three rules no settings file can change

- Why: projects differ in their test commands, excluded paths and budgets. The three
  fixed rules (an incomplete review is never a pass, a critical needs evidence the core
  checked, settings are read from the base branch) keep a settings file from weakening
  the gate.
- Rejected or not built: named levels that set several settings at once; a risk paths
  setting, which nothing depends on while every change gets all three reviewers.

### 2026-12-03: the default spending caps are $2 for one review and $10 for one pull request

- Why: a review that runs away should stop on its own. Both amounts are estimates made
  before any review was measured, to be corrected after the replay on past changes.
- Rejected or not built: no default cap until the replay has measured the cost.

### 2026-12-03: by default a round reports every critical, at most 15 suggestions and at most 5 pre-existing defects

- Why: a critical has evidence the core checked, so none is left out. A long list of
  the other two kinds gets skimmed.
- Rejected or not built: a limit of 10 suggestions; one limit across all three kinds.

### 2026-12-03: by default the core runs only pytest and Vitest as reproductions

- Why: they are the unit test runners `docs/agents/CHECKS.md` gives every project
  started from the template. Any other command needs a line in the project's settings
  file.
- Rejected or not built: Playwright in the default, because end-to-end tests are slow
  and need a browser and a running app; no default, with every project listing its
  commands.

### 2026-12-03: by default three models review every change and a Claude model verifies

- Why: Claude Code writes most of the code, so a Claude reviewer would share the
  author's blind spots. The reviewers are `openai/gpt-6.2-sol`, `google/gemini-4-carbon`
  and `moonshotai/kimi-k3.1-pro`, and the verifier is `claude-opus-5-5`. Each OpenAI and
  Anthropic model is one tier below its vendor's most expensive. Every change is
  therefore sent to OpenAI, Google and Moonshot through OpenRouter.
- Rejected or not built: one reviewer with a second model only on risk paths; a Claude
  model among the reviewers; `openai/gpt-6.2-astra` and `anthropic/claude-fable-5.2`,
  for cost; `z-ai/glm-5.3`, which was slow in earlier use, and
  `deepseek/deepseek-v4-pro-0813`, most of whose criticals in an earlier review were not
  real.

### 2026-12-03: on GitHub the review runs from the default branch's copy of the workflow

- Why: a pull request that edits the workflow does not change the review that judges
  it, and cannot use it to post a passing result or print the model keys.
- Rejected or not built: running the pull request's own copy. The cost accepted is that
  a change to the review workflow takes effect only after it is merged.

### 2026-12-03: reviewers have no shell and no web access, and one tool that runs a test file

- Why: a reviewer needs to test a suspicion before raising it. The tool runs a test file
  the model wrote with an allowed test command, on the head commit and on the base, with
  no model keys and no network. A model cannot run any other command, so it cannot
  install packages, alter the checkout or send code out.
- Rejected or not built: a general shell; web access; reviewers that only read, with the
  verifier alone writing tests.

### 2026-12-04: a finding fails the check only with a reproduction the core ran, or a weakened check

- Why: a model states a wrong claim in the same words as a right one, and an agent that
  wrote the change fixes a wrong critical without disputing it. A test the core saw fail
  on the head and pass on the base needs no trust in a model. A finding without one is
  still reported, as a suggestion.
- Rejected or not built: "raised by every reviewer" as evidence, until the replay on
  past changes has counted how many such findings were real. The accepted cost is that
  a defect no single test file can show does not block.

### 2026-12-04: a person's override lifts the round cap and nothing else

- Why: the cap exists to make a person look. An open critical has evidence the core
  checked, and a review that did not complete is never a pass, so neither can be waved
  through.
- Rejected or not built: an override that also passes an open critical.

### 2026-12-04: a refusal by the verifier's model stops the review as not completed

- Why: the settings name one verifier, and a review that silently used another model
  would not be the review the project chose.
- Rejected or not built: the Anthropic API's fallback to another model on a refusal.

### 2026-12-04: a review prints its progress and exits with 0 when it completed, even with criticals

- Why: "the review ran" and "the change is clean" are two questions. `run` answers the
  first and `gate` the second, so a wrapper can tell a failed run from a failing change.
- Rejected or not built: one command that reviews and gates.

### 2026-12-04: the core is measured on reviews of new changes, and there is no replay on past changes

- Why: a replay pays to review changes that are already merged. A review of a new change
  costs the same and is of use to the change. This replaces the replay named in the
  entries of 2026-12-03 on the spending caps and 2026-12-04 on what fails the check: the
  caps are corrected, and "raised by every reviewer" is counted, from reviews of new
  changes.
- Rejected or not built: the replay on past changes.

### 2026-12-04: the version is a date, with a git tag of the same name

- Why: a change to the rules, the default settings or the prompts changes what a review
  reports, so a user needs to know which version ran. `ai-code-review --version`
  prints it and each findings file records it.
- Rejected or not built: a new version for a change to the documents alone.

### 2026-12-04: a reviewer reports a defect that was there before the change, as a suggestion

- Why: the person would want to know of it, and a suggestion never fails the check. Four
  models read the earlier prompt two ways on this, so the prompt now says it.
- Rejected or not built: telling reviewers to leave such a defect out.

### 2026-12-04: `CHANGELOG.md` lists what changed in each version

- Why: this is a command-line tool that others run, released in versions.
- Rejected or not built: notes on GitHub releases in place of the file.

### 2026-12-04: settings added where the base had none are not a weakened check

- Why: the first review of another project ended with three criticals for the
  change that set up its checks, and only removing the checks could settle them.
- Rejected or not built: reading a first settings file to judge whether it loosens a
  tool's defaults. A reviewer model can still report that.

### 2026-12-04: a review does not look for every way a value the project controls could go wrong

- Why: once a finding is fixed, model reviewers dig further into the same kind of defect.
  The review of the change to weakened checks went from folder names git puts in quotes
  to one with a carriage return, then to one that is not valid UTF-8, and each blocked
  the gate. A project's standards or spec can still ask for such values to be handled.
- Rejected or not built: fixing each such finding as it is raised.

### 2026-12-04: a renamed settings file is left unflagged

- Why: renaming `ruff.toml` to `ruff.toml.bak` is an unusual file name case, and
  handling such cases one by one is the rabbit hole the review of the change to weakened
  checks went down. It is listed as a limit in `docs/spec/core.md`.
- Rejected or not built: a rule that flags a rename whose old name is a tool's settings
  file and whose new name is not.

### 2026-12-04: the tool is built for people who use it in good faith

- Why: people who run a review are not trying to get past it or doing odd things to
  their repo on purpose. A defect that needs that is written down as a limit in
  `docs/spec/core.md` and left.
- Rejected or not built: fixes for three suggestions from the reviewers. An empty nested
  `package.json` hides the scripts above it. `_work_files` in `scope.py` and
  `list_files` in `tools_for_models.py` read git file names without `-z`. The lookup
  reads the merge base and not the target branch's tip, which is what the spec says it
  does.

### 2026-12-04: the GitHub wrapper is built now, before the count of wrong criticals

- Why: the check starts as advisory, so a wrong critical on a pull request costs a wrong
  comment and blocks nothing. Reviews on real pull requests are what produce the count,
  and one review had been made when this was decided. The entry of 2026-12-03 on when
  the check becomes required stands.
- Rejected or not built: waiting until reviews of new changes show at most 1 wrong
  critical in 10 before building the wrapper, as `docs/SPEC.md` said until now.

### 2026-12-04: the `ai-code-review` repo is made public

- Why: a project's workflow must call the reusable workflow in this repo and install the
  tool from it, and the project's own GitHub token cannot read another private repo.
- Rejected or not built: a token in each project that can read this repo.

### 2026-12-04: pull requests from forks are not reviewed

- Why: the tool is for the owner's own repos, and a review of a fork's pull request
  would spend the model keys on a stranger's change.
- Rejected or not built: reviewing them.

### 2026-12-04: this repo ships the one image file for test runs on GitHub

- Why: the projects that use the tool were started from one template, so one image
  suits them.
- Rejected or not built: letting a project bring its own image file from the start.

### 2026-12-04: on GitHub, a finding on a line outside the diff goes in the review's body

- Why: GitHub refuses a comment on a line the diff does not show. The body takes one
  call that is known to work, and each entry links to its line.
- Rejected or not built: a comment on the file. Two of the four draft designs chose it,
  and both marked the API's behavior as unverified.

### 2026-12-04: only pull requests into the default branch are reviewed

- Why: the owner's pull requests target `main`, and it avoids the question of which
  copy of the workflow GitHub runs for another target branch.
- Rejected or not built: reviewing a pull request stacked on another branch.

### 2026-12-04: a pull request open longer than 90 days starts again as a first round

- Why: the findings file is kept as an artifact, and GitHub deletes artifacts after 90
  days. Such a pull request is unusual in the owner's repos.
- Rejected or not built: a longer-lived store for the findings file.

### 2026-12-04: test containers on GitHub hold no system packages and no services

- Why: it is the smaller build. Some projects may have tests that need Redis or
  Postgres; such a test fails on the base and on the head alike, so it cannot confirm a
  critical.
- Rejected or not built: service containers, and a project's own image.

### 2026-12-04: the design of the GitHub wrapper, merged from a first design and four draft designs

- Why: the owner approved the design in `docs/work/github-wrapper.md`. Its choices: the
  check is a commit status set by an API call, because a job inside a called workflow
  shows under a longer name and a manual start attaches its jobs to the default branch;
  dependencies are installed for the base and for the head; the core gets one option,
  `--test-launcher`, and knows nothing about containers; a project calls the workflow
  at `@main`, so a release needs no change in each project.
- Rejected or not built: the gate job's own result as the check; a check run; one image
  with the head's dependencies; a cache of installed dependencies; an option in the
  core that names an image; a version tag in each project; a GitHub App that owns the
  check; keys held in a GitHub environment.

### 2026-12-04: test runs on GitHub use public images, and this repo ships no image file

- Why: dependencies are installed into a folder and mounted into the test containers,
  so public images with `uv` and with Node, pinned by digest, do the job. This replaces
  the entry of 2026-12-04 that this repo ships the one image file.
- Rejected or not built: an image file in this repo, built and cached per project.

### 2026-12-04: the test launcher is named by an environment variable, not an option on `run`

- Why: the variable `AI_CODE_REVIEW_TEST_LAUNCHER` is read in the one place that starts
  a test run. This replaces the `--test-launcher` option named in the entry of
  2026-12-04 on the design of the GitHub wrapper.
- Rejected or not built: an option on `run`, which would have to be passed through
  every step between the command line and the test run.

### 2026-12-04: a test run that cannot be made at all stops the review in every place

- Why: the first review of the test launcher found that a broken launcher, such as
  Docker failing on GitHub, let a review complete and pass with no test run, and
  reopened a settled critical when its rerun could not start. Now a reviewer's run, the
  verifier's reproduction and the rerun of an earlier critical all stop the review as
  not completed.
- Rejected or not built: telling the reviewer the run was refused and going on. The
  cost accepted: on a person's machine a missing tool such as `uv` now stops the review.


### 2026-12-04: the coverage setting for `github_wrapper/` is kept, with its critical open

- Why: adding `--cov=github_wrapper` to the pytest settings makes coverage count the new
  package. The weakened-check rule flags any change to those settings, so the gate says
  FAIL on that change. The owner merges with that one critical open, because the change
  makes the check stricter.
- Rejected or not built: undoing the line to get a PASS, which would leave the new
  package's coverage unmeasured.

### 2026-12-04: the wrapper has no command that reads the pull request event

- Why: the workflow reads the base, the head, draft and fork from the event itself.
  The command that posts the review checks through GitHub's API that an override's
  commit is the pull request's head.
- Rejected or not built: a third command that prints those values for the workflow.

### 2026-12-04: the command that posts the review also decides pass or fail

- Why: `ai-code-review gate` reads the settings from a checkout, and the gate job has
  none. `ai-code-review-post-review` reads the settings file at the base commit
  through GitHub's API and calls the same `decide_gate`. This replaces the separate
  `ai-code-review gate` step in the entry of 2026-12-04 on the design of the wrapper.
- Rejected or not built: a checkout of the project's default branch in the gate job.

### 2026-12-04: the docs name no other repo, and the tool is for any repo

- Why: `ai-code-review` can be pointed at any repo. The spec said it was for repos
  started from one template, and the decisions and work files named two of the owner's
  other repos. Those names are taken out of the current files.
- Rejected or not built: rewriting the git history, where the names remain. Both repos
  are public.

### 2026-12-04: the secret scan also flags a path inside a person's home folder

- Why: such a path names a person and their machine, and the look through the history
  before the repo is made public was done by hand. The rule is in `.gitleaks.toml`, so
  the commit hook and CI run it with no new tool. It covers macOS, Linux and Windows.
- Rejected or not built: a rule for email addresses, which are common in a repo for
  ordinary reasons. It belongs with a wider check for personal data, to be designed
  separately. A list of private names is also not built.

### 2026-12-04: a manual start does not skip a draft or a pull request from a fork

- Why: only a person with write access to the repo can start the workflow by hand, and
  they give the pull request's number and its head commit, so they have chosen that
  pull request.
- Rejected or not built: the skips that apply to a pull request event, applied to a
  manual start too.

### 2026-12-04: a changed check setting is reported as a suggestion and does not fail the gate

- Why: the comparison sees only that a lint, coverage or test setting changed, and
  cannot tell a looser check from a stricter one. Every recorded case weakened nothing:
  the `--cov=github_wrapper` line in this repo, which was merged with the gate at
  FAIL, and settings for a pytest plugin in another project. A default that most
  projects would have to turn off is the wrong default. This replaces the part of "a finding
  fails the check only with a reproduction the core ran, or a weakened check" that
  counted a changed setting as a weakened check, and the entry "the coverage setting
  for `github_wrapper/` is kept, with its critical open" no longer describes what a
  review does. An added skip and a deleted test still fail the gate.
- Rejected or not built: a person accepting one named weakened-check finding through
  the manual start, which needs a new input and a stored acceptance; flagging only a
  changed or removed key, because an added key can loosen a check and a changed one
  can tighten it; a setting that makes a changed setting block again, until a project
  asks for one.

### 2026-12-04: the rule for deleted tests stays as it is

- Why: it has blocked one change that weakened nothing, the deletion of a placeholder
  test in the change that added a project's first real tests. That comes up at most
  once in a repo. Removing a test reduces what is checked unless something replaces
  it, so the rule keeps failing the gate.
- Rejected or not built: counting removed and added tests across the whole change, so
  that a deleted test file passes when the change adds as many tests elsewhere. Today
  replacing tests inside one file passes and the same replacement across two files
  does not. Also not built: advice to edit a test's file instead of deleting it,
  which would only be a way around the rule.

### 2026-12-04: changing a pull request's base to the default branch starts no review

- Why: a pull request opened against another branch is skipped, and GitHub reports a
  later change of its base with the `edited` event, which also fires on every edit of
  the title or the description. Each new run of the workflow cancels a review of the
  same pull request that is still running, so such an edit would cancel a paid
  review. This is read from the workflow file and has not been tried. The next commit
  starts a review, and so does closing and reopening the pull request.
- Rejected or not built: adding `edited` to the events of the thin workflow, with a
  condition that lets only a change of the base through.

### 2026-12-04: a deleted test is reported as a suggestion and does not fail the gate

- Why: the rule blocked a second project on a deleted test file, after the placeholder
  test of the first, and the owner expects it to keep doing so. The count sees that
  tests went and cannot tell a test that was replaced from one that was dropped. This
  replaces "the rule for deleted tests stays as it is" of the same day. Of the checks
  made without a model, only an added skip still fails the gate.
- Rejected or not built: counting removed and added tests across the whole change;
  removing the report as well, which would leave a deleted test unmentioned, since
  the reviewers are told to leave deleted tests to the program.

### 2026-12-04: a stopped review returns no findings, and each reviewer's answer is saved to disk

- Why: the owner asked that a review stopped after some reviewers have answered does
  not lose what they found. `run` writes each reviewer's answer, as returned, to a
  folder beside the findings file when the answer arrives. A person can read it after
  any stop, a killed run included. Nothing reads the files back, so the findings
  file, the gate and the next review are unchanged.
- Rejected or not built: reporting the kept findings of a stopped review as
  suggestions with a note. It saves no money unless the next review reuses the
  answers, it reports findings nobody checked, and it changes three modules of the
  core. Also not built: reusing a stopped review's answers in the next review of the
  same commit, saving the verifier's answers, and uploading the folder on GitHub.

### 2026-12-04: no `ai-code-review stats` command

- Why: the owner does not think it is needed. The numbers it would report depend on a
  person's judgment of each critical as right or wrong, which nothing records, and
  one person can count them from the posted reviews.
- Rejected or not built: a command that reports the count of pull requests, the count
  of checked criticals and the share of wrong ones, with a way to record a person's
  verdict on each critical.

### 2026-12-04: no lookup for a claim that a package version or a URL does not exist

- Why: no review has dropped such a claim that turned out to be true. The owner wants
  the lookup added only once that happens. A dropped claim can be read in the
  reviewer's saved answer.
- Rejected or not built: a lookup by the core that asks the package index or requests
  the URL, and keeps the finding when the claim is confirmed.

### 2026-12-04: the default spending cap for one review is $2.50

- Why: the owner asked for it. The $2 of 2026-12-03 was an estimate made before any
  review was measured, and one review of a pull request has since stopped at that cap.
  The cap for one pull request stays $10.
- Rejected or not built: leaving the default at $2 and setting $2.50 in each project's
  settings file.

### 2026-12-05: after a server error on the post of the review, look for the review

- Why: on a pull request of another project, GitHub answered the post with a 502 and had
  kept the review. The gate job failed although the review and the status were both on
  the pull request. A server error does not say whether the call was carried out, so
  the command looks before it fails or posts again.
- Rejected or not built: posting again without looking, which can leave two copies of
  the review. More than one further post. Trying the other calls to GitHub again,
  because none of them has failed in this way. A wait before looking, which would cover
  a review GitHub keeps after its error answer.

### 2026-12-05: a reviewer whose answer is not the JSON object asked for is not asked again

- Why: it has happened once, on a pull request of another project, where
  `google/gemini-4-carbon` returned an answer the core could not read. The saved answer
  was not looked at, so the cause is not known, and the right fix depends on it.
- Rejected or not built: asking the reviewer again from the start, which pays for that
  reviewer twice against the cap. One more turn in the same conversation that asks for
  only the JSON object. A parser that accepts text around the object.

### 2026-12-05: a reviewer whose answer cannot be read is asked once more, and its answers are uploaded

- Why: the failure has happened three times, on pull requests of other projects, each
  time with a different reviewer model, and each stopped a paid review with no
  findings. No answer could be read afterwards, because GitHub kept only the findings
  file. The answers folder is now a second artifact, so the next failure can be read.
  The stop reason OpenRouter gives is checked first, so an answer cut off at the output
  limit is reported as such and is not asked for again. Any other answer with a problem
  is sent back once, in the same conversation, with the problem named. This replaces
  the entry of 2026-12-05, "a reviewer whose answer is not the JSON object asked for
  is not asked again", and "uploading the folder on GitHub" as not built in the entry
  of 2026-12-04 on saved answers.
- Rejected or not built: asking the reviewer again from the start, which pays for all
  of its turns twice. A second ask after a stop at the output limit. A parser that
  accepts text around the object, until a saved answer shows that as the cause. The
  same second ask for the verifier, whose unreadable answer already ends as a
  suggestion and does not stop the review.

### 2026-12-07: a run on a person's machine reads the settings file on disk

- Why: a reviewer change during a build needed a commit pushed to the project's main
  branch and a rebase before the next round. The rule that settings come from the base
  commit was set for reviews on GitHub, where a pull request must not change its own
  review. The GitHub workflow checks the project out at its default branch, so reading
  the file in the checkout still gives that branch's settings there. `--settings`
  names another file. This replaces "settings are read from the base branch" as the
  third fixed rule in the entry of 2026-12-03.
- Rejected or not built: an option to leave one reviewer out of one round; reading the
  settings from the base commit by default with the file on disk only on request.

### 2026-12-08: the default reviewers are four, with `openai/gpt-6.2-sol-pro` in place of `openai/gpt-6.2-sol`

- Why: the user's choice. `qwen/qwen4-max` is added as the fourth, beside
  `google/gemini-4-carbon` and `moonshotai/kimi-k3.1-pro`. This replaces the list of
  reviewers in the entry of 2026-12-03 on the three default models; the verifier is
  unchanged.
- Rejected or not built: keeping `openai/gpt-6.2-sol` as the default.

### 2026-12-08: the default spending cap for one review is $6

- Why: the user's choice, made with the change to four reviewers and the pro model,
  which cost more for a round. This replaces the entry of 2026-12-04 that set $2.50.
  The cap for one pull request across its rounds stays at $10.
- Rejected or not built: leaving the default at $2.50 and raising it in each project's
  settings file.

### 2026-12-09: a pull request with the label `review-locally` is not reviewed on GitHub

- Why: a build can start a pull request's reviews on GitHub and move them to the person's
  machine after a round with criticals. Without a way to skip, each later push would pay
  for a second review. The condition is in the reusable workflow, so it reaches every
  project at once.
- Rejected or not built: the condition in the thin workflow, which each project would have
  to copy again. Stopping a review that is running when the label is put on.

### 2026-12-09: the default spending cap for one pull request is $20

- Why: the user's choice. With four reviewers a round costs more, and $10 can stop a pull
  request after a few rounds. This replaces the $10 in the entry of 2026-12-03 on the
  spending caps. The cap for one review stays at $6.
- Rejected or not built: raising it in each project's settings file.

### 2026-12-13: the core keeps a copy of every review in a folder the person names

- Why: the owner wants each reviewer model's results for every review of every project,
  also for a review run by hand, and the next round overwrites the findings file. The
  core runs in every review, so it keeps the copy. The folder is named by
  `AI_CODE_REVIEW_RECORDS_DIR`, because the owner wants the place to be the person's
  choice. `run` stops before any model is called when git would track the folder,
  because the owner does not want these records in any repo's history.
- Rejected or not built: a rule that asks each session to save the findings file after
  a review, which holds only while every session follows it. Naming the folder in
  `.ai-code-review.toml`, which is committed and would put one machine's path in the
  project. A default folder when the variable is not set.

### 2026-12-13: `ai-code-review stats` counts each model's results from the recorded reviews

- Why: the owner wants, for each project, the criticals each model raised and how many
  were confirmed, and its suggestions and how many were taken, for each review. The
  entry of 2026-12-04, "no `ai-code-review stats` command", was about a command that
  needed a person's verdict on each critical. This one counts what the core recorded
  and what `ai-code-review taken` was told, so that entry's reason does not apply, and
  this entry replaces it. The table states counts and gives no verdict on a model.
- Rejected or not built: working out from the next commit's diff which suggestions
  were taken, which cannot tell a taken suggestion from a line changed for another
  reason. A verdict on each critical as right or wrong.

### 2026-12-13: a project's review document does not mention the records

- Why: the owner's choice. The records are one person's own bookkeeping, and a project
  made from a template keeps none, so `taken` would fail there. The person who keeps
  records tells their own sessions to pass `--pull-request` and to run `taken`.
- Rejected or not built: a line for `taken` and `--pull-request` in each project's
  `docs/agents/REVIEW.md`, which was the third step of this work's plan.

### 2026-12-13: a finding records which reviewers called it critical

- Why: `stats` counts the criticals each model raised. The findings file kept one
  kind for a finding several models raised, and marked a critical that ended as a
  suggestion only by a note in its text. Reading that note failed three times in
  review, each time on another shape of text, and it could not tell which of several
  models made the claim. The list is recorded when the candidates are folded, so the
  count needs no text.
- Rejected or not built: further fixes to the reading of the note, which stays only
  for findings written before this. A new format number, since an older file still
  reads.

### 2026-12-16: `google/gemini-4-hydrogen` replaces `google/gemini-4-carbon` among the default reviewers

- Why: the user's choice. Carbon was the slowest of the four and cost the most in each
  round. This replaces carbon in the list of the entry of 2026-12-08 on the four default
  reviewers; the other three and the verifier are unchanged.
- Rejected or not built: leaving carbon as the default and naming the reviewers in each
  project's settings file, since a project with no settings file would still get it.
