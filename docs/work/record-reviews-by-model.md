# Record each review's results by model

Status: in progress

## What and why

The owner wants to see, for each project, what each reviewer model did in each review:
the criticals it raised and how many the core confirmed, and the suggestions it raised
and how many were taken into the code. Reviews started by an automated build are already
counted by that build's own tracker. A review a person or a session runs by hand is
counted nowhere, and the next round overwrites its findings file.

The core runs in every review, so the core keeps the record. The record must not enter
any project's git history.

## Spec

### Where the records go

- The folder is named by the environment variable `AI_CODE_REVIEW_RECORDS_DIR`, read
  from the environment or from `.env` at this repo's root, as the model keys are.
- Without the variable, nothing is recorded and a review behaves as it does today. A
  review on GitHub sets no variable and records nothing.
- When the variable is set, `run` checks the folder before it calls any model. If the
  folder is inside a git work tree and git does not ignore it there, `run` stops with
  an error that names the folder, and no model is paid. This holds for any repo: the
  project under review, this repo or another one. A folder that does not exist yet is
  checked by its nearest existing parent, then created.

### What `run` records

- At the end of every review, completed or not, `run` copies the findings file and the
  reviewers' answers folder into the records folder, under the project and the change:
  `<records>/<project>/<change>/<time>-<head commit>.json`, with the answers folder
  beside it.
- The project is the name of the checkout's folder. The change is a branch that points
  at the head commit, or the commit when no branch does. `run --pull-request <number>`
  is optional and puts `-pr<number>` in the copy's name.
- A record that cannot be written is reported on standard error and does not change the
  review's exit code or its findings file.
- Nothing in a review reads the records. The findings file at `--out` stays the input
  of the next round.

### `ai-code-review taken`

`ai-code-review taken --checkout <folder> <finding id>...` records that the findings
with those ids were taken into the code. It looks the ids up in the project's records
and refuses an id it does not find. The session that applies a suggestion runs it; the
core cannot tell this for itself.

### `ai-code-review stats`

`ai-code-review stats [--project <name>]` prints one row for each project, change,
round and model:

| Column | Meaning |
|---|---|
| Criticals raised | Findings the model raised that were raised as critical |
| Criticals confirmed | Of those, the ones the core confirmed |
| Suggestions | Suggestions the model raised |
| Suggestions taken | Of those, the ones recorded with `taken` |
| Cost and time | As the findings file records them for the model |

- A round is a completed review of a new head commit of the change, numbered in order.
- A finding carried over from an earlier round counts once, in the round that first
  reported it.
- A finding several models raised counts for each of them, and the table marks it as
  shared.
- The table states counts. It gives no verdict on a model.

## Plan

Each step is one pull request.

- [x] 1. The records folder: the variable, the git check before any model call, the
      copy at the end of `run`, `--pull-request`. Spec, changelog, version.
- [ ] 2. `taken` and `stats`. Spec, changelog, version, and the decisions entry that
      replaces "no `ai-code-review stats` command" of 2026-12-04.
- [ ] 3. In each project that reviews with this tool, `docs/agents/REVIEW.md` gains the
      `taken` command. Documents only, one pull request for each project.

## Open questions

- Whether the build tracker reads these records in place of its own copies. That is a
  change in the tracker's repo, after this work.
- Whether the rounds the tracker saved before this work are copied into the records.

## Notes for the next session

Step 1 is built. The owner approved the plan on 2026-12-13 and agreed that `stats`
replaces the entry of 2026-12-04 against a `stats` command; step 2 writes the new
entry. Step 2 is next.
