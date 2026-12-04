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
  reports, so a user needs to know which version ran. A date matches
  `agent-repo-template`. `ai-code-review --version` prints it and each findings file
  records it.
- Rejected or not built: a new version for a change to the documents alone.

### 2026-12-04: a reviewer reports a defect that was there before the change, as a suggestion

- Why: the person would want to know of it, and a suggestion never fails the check. Four
  models read the earlier prompt two ways on this, so the prompt now says it.
- Rejected or not built: telling reviewers to leave such a defect out.

### 2026-12-04: `CHANGELOG.md` lists what changed in each version

- Why: `agent-repo-template` gives a changelog to a project that is released to others
  in versions, and this one is a command-line tool that others run.
- Rejected or not built: notes on GitHub releases in place of the file.

### 2026-12-04: settings added where the base had none are not a weakened check

- Why: the first review of `llm-gateway-template` ended with three criticals for the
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
