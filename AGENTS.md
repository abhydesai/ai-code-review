# Agent instructions

## Canon

Canon: none

The line above says where the company's Canon is: a path or a repo URL, or `none`. The
Canon is the company's record of its rules, decisions, findings and resources, kept
outside this repo. With `none`, skip every step in this file that names the Canon.

Entries in the Canon that apply to this project, by id:

- None yet.

What goes to the Canon is what someone outside the project team would want to know six
months from now: the high-level picture, the conclusions and the major decisions with
lasting impact. The detail of the project stays in this repo.

Read the Canon and never write to it. Draft each entry as a file in `docs/canon/`, in
the shape the Canon gives for that kind of entry. Leave the id blank, and any field you
can't know, such as the position that owns it. The user files the entry, and the draft
is deleted once they say it is filed.

## Before a change

- Read `docs/SPEC.md`, and open only the area files it links to that the change needs.
- Read the Canon entries listed in "Canon", and open others only as the change needs. If
  the change would go against one of them, stop and ask.
- Use the stack in `docs/TECH_STACK.md`. Ask before adding a framework or replacing a
  choice.
- Before proposing a new approach or feature, search `docs/DECISIONS.md` and the Canon's
  decisions for an earlier decision on it.
- If the work needs a spec or will take more than one session, create its file in
  `docs/work/` as described in `docs/work/README.md`.
- If `npm run check`, the hooks or the CI workflow do not exist yet, set them up as
  described in `docs/agents/CHECKS.md`.

## During a change

- Follow the coding standards in `docs/agents/STANDARDS.md`.
- Keep the work's file in `docs/work/` current.
- When the user decides for or against something, add an entry to `docs/DECISIONS.md`.
- Update `docs/SPEC.md` in the same change that alters how the app works, and
  `docs/TECH_STACK.md` in the same change that adds or replaces a choice.

## Before the merge

- Run `npm run check`. Fix what the checks find, without weakening any rule. If a rule
  doesn't suit this project, ask first.
- Review the change as described in `docs/agents/REVIEW.md` and fix the findings.
- Follow `docs/agents/IMPROVE.md`.
- Pick out from the change what passes the rule in "Canon" and draft it for the Canon:
  - a resource entry for what the project built, or a change to that entry when it
    exists and the high-level picture has changed;
  - a finding for a conclusion that holds beyond the project, naming what produced it;
  - a decision for a major choice.

  Most changes pass nothing. Tell the user what was drafted, or that nothing was.
- Close the work's file in `docs/work/`: move what lasts into `docs/SPEC.md` and
  `docs/DECISIONS.md`, then delete it.

## Commits and pushes

- Leave commits and pushes to the user, unless the user explicitly asks for one in a
  specific case.
