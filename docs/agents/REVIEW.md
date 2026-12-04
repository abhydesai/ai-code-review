# Review

Run this when a change is complete and `npm run check` passes, before the merge. Run it in
a fresh context or a subagent if your agent supports it, so the review reads the change
without the author's reasoning.

## What to check

- The change does what was asked, and nothing that was not asked.
- The logic is correct, including the edge and error cases.
- The code follows `docs/agents/STANDARDS.md`.
- The tests cover what is likely to break in this change.
- No check was weakened or skipped to make the change pass.
- Code that reads file names from git's output asks for them separated by NUL (`-z`),
  because git puts an unusual file name in quotes otherwise.

Leave out what the checks already catch, such as formatting and lint.

## What to report

List each finding with its file and line, what is wrong, and whether it must be fixed or
is a suggestion.

## After the review

Fix every finding that must be fixed, then run `npm run check` again. Then follow
`docs/agents/IMPROVE.md`.
