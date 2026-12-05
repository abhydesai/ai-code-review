# Keep the findings of a review that stops

Status: planned

## What and why

A review that stops before it completes returns no findings, although the reviewers
that had already answered were paid for. The owner asked on 2026-12-04 that a review
stopped after, say, two reviewers are done does not lose their findings.

It was seen in `llm-gateway-template`: a review of pull request 3 reached the spending
cap, cost $2.01 and returned nothing. It was seen again in this repo on 2026-12-04:
OpenRouter refused one reviewer's call because the key had run out of credit, after the
two other reviewers had answered with 8 findings between them. The review cost $0.91
and returned nothing.

Work on this starts after the GitHub wrapper's posting code is merged.

## Spec

Not written yet. How the code behaves today:

- `review_change` in `ai_code_review/review.py` returns a reason and no candidates when
  a reviewer did not answer. A reviewer stopped by the spending cap is one such case.
- `_review` in `ai_code_review/run_review.py` returns no new findings whenever there is
  a reason, also when the verifier is the step that stopped.
- The findings file of a stopped review therefore holds only the criticals carried
  from the last review.

## Plan

- [ ] Write the spec with the owner, from the open questions below.
- [ ] Build it, with a new version, since it changes how a review behaves.

## Open questions

- What the kept findings count as. A critical needs evidence the core confirmed, and a
  review that stopped before the verifier has confirmed none.
- Whether this covers a review stopped by the spending cap only, or also a reviewer
  that failed and a run killed from outside.
- Whether the next review of the same commit uses the kept answers, so that the
  reviewers that answered are not paid again.

## Notes for the next session

Nothing is built.
