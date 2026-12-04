# Changelog

What changed in each version that a user of `ai-code-review` would notice. The newest
version is first.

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
