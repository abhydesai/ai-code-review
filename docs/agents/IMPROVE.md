# Improve

Run this after the review fixes and before the merge.

1. Look at what went wrong on this change: the review's findings, what the person
   corrected and what the checks caught.
2. Compare each mistake with the log at the end of this file.
   - If it is not in the log, add it as one line.
   - If it is in the log, it has happened twice. Add the correction to `AGENTS.md` or
     `docs/agents/REVIEW.md`, or suggest a change to `docs/agents/STANDARDS.md` for the
     person to make. If a tool can catch it, add it to the checks instead. Then remove its
     line from the log.
3. Remove any instruction that is out of date. Don't remove or weaken a check; ask first,
   as `docs/agents/CHECKS.md` says.
4. Improve this file, so that the next round makes a better change. Keep this as the last
   step.

## Mistakes seen once

Add one line per mistake at the end: the date and what went wrong.

- 2026-12-04: a safety check ran before the step that made it necessary: a test path
  was checked to be inside the copy before the link to `node_modules` was made.
- 2026-12-04: two tests stated an unsafe behaviour as the expected one, a refused
  reproduction ending as a suggestion and a settled critical never being checked again.
- 2026-12-04: the commit that "fixed" a defect in a test was the same as the base, so
  the test ran on an empty diff and passed for the wrong reason.
- 2026-12-04: the two prompts said things the code does not do: the verifier's forbade a
  test that fails on both commits, which the code records as a pre-existing defect.
- 2026-12-04: a finding's id names a line of a file, and the posting code took it as
  naming the finding, so a suggestion later confirmed as a critical was not posted.
- 2026-12-04: one failed call to GitHub, made before the status was set, left the
  commit with no status, where the spec asks for a failure in every other case.
- 2026-12-04: a decision entry stated that a pull request was merged, taken from a
  message and not checked; the pull request was still open.
- 2026-12-04: the write of a file that nothing reads sat inside the `try` that turns an
  error into a stopped review, so a full disk would have stopped a paid review.
- 2026-12-05: a check passed into a call as a function read a reviewer's answer before
  the save that used to come first, so an answer that broke the core was not saved.
- 2026-12-05: the fix for that left two copies of a first answer when no second
  arrived; no test stated what the folder holds in that case.
