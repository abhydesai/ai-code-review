# The GitHub wrapper and the container for test runs

Status: in progress

## What and why

`ai-code-review` works on a person's machine and prints its findings. This work makes it
run on GitHub for every pull request into a project's default branch: it posts the
findings as review comments and sets a pass or fail check named `AI code review`. The
container for test runs is part of this work, because on GitHub the code from a pull
request may run only inside it.

`docs/SPEC.md`, under "The GitHub wrapper", holds what was decided earlier: one reusable
workflow run from the default branch's copy, a review job with the model keys and no
write access, a gate job with write access and no keys, nothing posted for a draft, the
findings log kept as an artifact, and an override started by a person.

This design merges a first design with the specs four models wrote from the same
requirements on 2026-12-04. The claims about GitHub marked "to check" have not been
tried; the first build step tries them.

## Spec

### What starts a review

- Each project holds a thin workflow that calls the reusable workflow in this repo at
  `@main` and passes it the two model keys from the project's Actions secrets. This repo
  is public, so no token is needed to call the workflow or to install the tool.
- The event is `pull_request_target`, for a pull request that is opened, reopened, given
  a new commit or marked ready for review. With this event GitHub runs the default
  branch's copy of the workflow and hands it the secrets.
- Skipped, with nothing posted: a draft, a pull request from a fork, and a pull request
  into a branch other than the default one.
- A new commit cancels a review of the same pull request that is still running.
- The base and head commits come from the event, never from `github.sha`.
- The override is a manual start (`workflow_dispatch`) with the pull request's number
  and a commit. The commit must be the pull request's head.

### The review job

Holds the model keys and read access only.

1. Check out this repo for the tool, and fetch the pull request's commits as git data.
   No file from the pull request is run on the runner outside a container.
2. Download the findings file of the last review of this pull request, if there is one.
3. If that file is a completed review of the same head commit, skip to the upload. An
   override of a reviewed commit therefore calls no model.
4. Prepare the dependencies (below).
5. Run `ai-code-review run` with the base, the head and the last findings file, and with
   the test launcher named in its environment. Only this step has the model keys in its
   environment.
6. Upload the findings file as an artifact named after the pull request, whether or not
   the review completed.

### The container for test runs

- The core reads one new environment variable, `AI_CODE_REVIEW_TEST_LAUNCHER`, which
  names an executable. With it, the core starts each test run by calling the
  executable, in the folder of the copy it made, with the side (`base` or `head`) and
  the test command. Without it, test runs are made as they are today. The core knows
  nothing about containers. Built in version 2026.12.4.4; `docs/spec/core.md` has the
  detail. It is a variable and not an option on `run`, because an option would have
  to be passed through every step between the command line and the test run.
- At the time limit the core kills the launcher, and a killed `docker run` leaves its
  container running. The launcher therefore stops its container a few seconds before
  the limit it is given. It then leaves with an exit code other than 0 and 1, because
  the core reads 1 as a failed test.
- The launcher lives in the wrapper. It runs the test command with `docker run`, with
  no network and no environment from the job, and returns the command's exit code. A
  run that cannot be started stops the review as not completed, in the core, from
  version 2026.12.4.4.
- The base side is the commit where the pull request left the default branch, because
  that is where the core runs base-side tests. It is not the default branch's tip.
- Dependencies are installed once for the base and once for the head, each in a
  container that has the network and no keys: `uv sync --frozen`, and
  `npm ci --ignore-scripts` where there is a `package-lock.json`. When the lock files
  of both sides are the same, one set serves both.
- Each test container gets its side's installed dependencies mounted read-only.
- The images are public ones with `uv` and with Node, pinned by digest. This repo
  ships no image file, and nothing is built or cached. Every review pays for one
  install.

As built, in `github_wrapper/`:

- `ai-code-review-install-test-dependencies --base <commit> --head <commit> --out
  <folder>` writes `<folder>/head` and `<folder>/base`, each with its side's code and
  what was installed beside it.
- `ai-code-review-test-launcher` is the launcher. It reads the folder from
  `AI_CODE_REVIEW_TEST_DEPENDENCIES`.
- The images are `ghcr.io/astral-sh/uv:python3.13-bookworm-slim` and
  `node:24-bookworm-slim`. A project that needs another Python gets it from `uv` during
  the install.
- Containers run as the runner's user, so that the core can delete the copy afterwards.
- A test stopped near the time limit leaves with exit code 124.
- Only lock files at the repo's root are installed. A project whose `uv.lock` or
  `package-lock.json` sits in a subfolder gets no packages. To add to the known limits.
- When both sides share one install and the head moves the package to another folder
  without changing `uv.lock`, the base cannot import it. To add to the known limits.
- Only a test command that starts with `uv` or `npx` runs on GitHub. A project that
  sets another test command gets reviews that stop as not completed. To add to the
  known limits.
- Packages that npm puts in a workspace's own `node_modules` folder are not mounted,
  only the root's. To add to the known limits.
- One install serves both sides when their lock files are the same. That is wrong
  when the head changes which dependency groups are installed and leaves the lock
  file as it was. To add to the known limits.
- `AI_CODE_REVIEW_TEST_DEPENDENCIES` must be a full path.
- With a launcher, a test that runs out of time is reported with exit code 124 and
  not as timed out.
- The checkout needs its full history, so that the merge base can be found.

As built, in `.github/workflows/`:

- `review-pull-requests.yaml` is the thin workflow. It calls the reusable one by its
  full name, `abhydesai/ai-code-review/.github/workflows/ai-code-review.yaml@main`, in
  this repo too, so that every project holds the same file.
- `ai-code-review.yaml` is the reusable workflow. Both jobs check out this repo at
  `main` into `tool/`, install it with `uv sync --locked --no-dev` and put its commands
  on the path.
- On a manual start the review job reads the base and the head from GitHub's API and
  stops when the commit given is not the pull request's head.
- The project is checked out at its default branch with its full history, and the
  pull request's commits are fetched from `refs/pull/<number>/head`.
- The findings artifact is `ai-code-review-findings-pr-<number>`, one for each run.
- The gate job does not run when the review job could not read the request, because
  it then has no commit to set a status on.

### The gate job

Holds write access to the pull request and to commit statuses, and no model keys. It
never checks out the pull request's code. It runs when the review job failed too.

1. Download the findings file the review job uploaded.
2. Run `ai-code-review-post-review` on it, with `--override` on a manual start. The
   command decides pass or fail as `ai-code-review gate` does, and then:
3. sets the commit status `AI code review` on the head commit: success only when the
   gate passed, failure in every other case, a missing findings file included. The
   status links to the workflow run.
4. posts one review on the pull request, of the kind that only comments. It never
   approves and never asks for changes.

### Where each finding is posted

- A finding on a line the diff shows is a comment on that line.
- Every other finding is listed in the body of the review with its file's path, and a
  link to the line when it has one. That covers a finding without a line, such as a
  changed settings file, and a finding on a line outside the diff, such as most
  pre-existing defects.
- A comment GitHub refuses is moved to the body. No finding is dropped.
- Each posted finding carries a hidden marker with the finding's `id`. A later round,
  or a rerun, posts only findings with no marker on the pull request yet.
- The body of the review also says PASS or FAIL with the gate's reasons, the round,
  each earlier critical as open or settled, how many findings were left out by the
  limits, and what the review cost.

### The posting code

A package of its own in this repo, `github_wrapper/`, standard library only. The core
imports nothing from it. The GitHub API sits behind one interface, which the tests
replace with a fake.

As built:

- `ai-code-review-post-review --pr <number> --head <commit> --findings <file>
  [--override]` is the gate job's command. It decides pass or fail itself, with the
  core's `decide_gate`, so the job has no separate `ai-code-review gate` step. It sets
  the status first and then posts the review. It leaves with 0 when both were done,
  whatever the decision, and with 1 when GitHub could not be reached or refused.
- It reads `.ai-code-review.toml` at the base commit through GitHub's API, so the
  gate job needs no checkout of the project.
- With `--override` it first checks that `--head` is the pull request's head, and
  posts nothing when it is not.
- Without a findings file that is a review of `--head`, or with a settings file it
  cannot use, it sets the status to failure and posts no review.
- GitHub does not say which comment of a review it refused. When it refuses a review,
  every line comment of that review moves to the body and the review is posted again.
- The lines the diff shows are read from the patches of the pull request's files. A
  file GitHub gives no patch for, such as a very large one, has its findings in the
  body.
- The hidden marker is `<!-- ai-code-review finding <id>:<kind> -->`. Markers are
  looked for in the pull request's reviews and line comments. The kind is in the
  marker so that a suggestion a later round confirms as a critical is posted again.
- An id names a line of a file. A second, different suggestion on a line that already
  has a posted suggestion is not posted. To add to the known limits.
- The gate job's token needs `contents: read` for the settings file, beside write
  access to pull requests and statuses. The review job's token needs `actions: read`
  for the artifacts.
- `ai-code-review-fetch-last-findings --pr <number> --out <file>` is the review job's
  command. The artifact is named `ai-code-review-findings-pr-<number>` and holds one
  file. It writes nothing when there is no such artifact.
- Both commands read `GITHUB_REPOSITORY`, `GITHUB_TOKEN` and `GITHUB_RUN_ID` from the
  environment. The workflow must pass the token, which a step does not get by itself.
- Left to the workflow: reading the base, the head, draft and fork from the event,
  skipping the review when the fetched file is a completed review of the same head,
  and one concurrency group for a pull request's runs and its manual starts, so
  that two gate jobs do not post the same finding.

### The findings file between rounds

The newest artifact for the same pull request that a run of this workflow wrote. The
review job looks it up through GitHub's API by the artifact's name.

### Known limits, to move to `docs/spec/core.md` or the wrapper's spec when built

- A pull request can add a workflow of its own that sets a status named
  `AI code review` or reads the repo's secrets. The tool is built for good-faith use.
- GitHub deletes an artifact after 90 days. A pull request open longer loses its
  findings file, and its next review starts as a first round.
- The test containers hold Python, `uv`, Node and the project's packages. A test that
  needs a system package or a running service, such as Postgres or Redis, fails in
  them on the base and on the head alike, so it cannot confirm a critical. Some
  projects may have such tests.
- Dependencies are installed with the network and without keys, so an install script
  of a Python package could reach the network.

## Plan

- [x] Try GitHub's behavior in a scratch repo with placeholder workflows. Results
      below.
- [x] The core's test launcher variable. Version 2026.12.4.4.
- [x] The launcher and the dependency install, in `github_wrapper/`. The test with
      Docker itself is in `tests_with_docker/` and runs as a CI step of its own,
      because it needs Docker and the network. It covers pytest; Vitest in a container
      is left to the try on a pull request.
- [x] `github_wrapper/`: the last findings file, placing and posting findings, the
      status. Built with tests against a
      made-up GitHub, and tried on the scratch repo's pull request. Reading the
      request is left to the workflow.
- [ ] The reusable workflow and the thin workflow that calls it. Written, as
      `.github/workflows/ai-code-review.yaml` and `review-pull-requests.yaml`, and
      not run yet. They can only be tried from `main`, on a pull request.
- [x] Make this repo public, after a look through its git history. Public since
      2026-12-04.
- [x] Try it on a pull request in this repo, then in another repo. Tried here on
      pull request 5 and in another repo, with the results below.
- [x] A README section, "Run it on every pull request": copy the thin workflow, add the
      two keys as Actions secrets, open a pull request. It says the check can be made
      required only on a public repo or with GitHub Pro.
- [x] A second diagram, an SVG in `docs/images/`, for the path on GitHub: the pull
      request, the review job, the test containers, the findings artifact and the gate
      job. It is `how-a-review-runs-on-github.svg`, shown in the README.
- [ ] Add the thin workflow to the other repos that will use it.
- [ ] Move what lasts into `docs/SPEC.md`, `docs/TECH_STACK.md`, `docs/DECISIONS.md`
      and `CHANGELOG.md`, and delete this file.

## What the scratch repo showed

Tried on 2026-12-04 in the private repo `abhydesai/ai-code-review-scratch`, with
placeholder workflows that call no model, on one pull request with two rounds and one
manual start. The reusable workflow sat in the scratch repo itself, so a call across
repos is still to check once this repo is public.

- `pull_request_target` runs the default branch's copy. The pull request edited both
  workflow files, and both runs used the copies on `main`.
- A job in the called workflow can narrow the permissions the caller grants. The review
  job's attempt to set a status was refused with 403.
- A commit status named `AI code review`, set with the Actions token on the head
  commit, shows on the pull request as a check with its description and its link. A
  second run's status replaces the first.
- The workflow's own jobs show on the pull request as `review / review` and
  `review / gate`, and those of a manual start do not show there at all. The status set
  by a manual start does land on the pull request.
- Making the check required could not be tried. Branch rules on a private repo need
  GitHub Pro; the account has no paid plan. On a public repo they are free.
- A comment-only review from the Actions token is posted, with a comment on a changed
  line and a hidden marker that can be read back.
- A comment on a line outside the diff is refused with 422.
- An artifact carries its run's id, head branch and head commit. The run carries the
  workflow file's path (`.github/workflows/caller.yaml`), its event and its workflow
  id. Those tell a run of this workflow from another.
- `uv sync --frozen` in a container with network, then `uv run pytest` in a container
  with no network, `UV_OFFLINE=1`, `UV_NO_SYNC=1` and the `.venv` mounted read-only at
  the path it was installed at: the test ran and passed.
- `npm ci --ignore-scripts`, then `npx vitest run` with no network and `node_modules`
  mounted read-only: the test ran and passed.
- A connection attempt from a container with no network failed, and the container's
  environment held no token or key.
- A pytest project whose tests import a module from the repo's root needs
  `pythonpath` set or the project installed. The scratch project needed the setting.
  This is the project's own setup, and it is the same on a person's machine.

Tried on 2026-12-04 with the posting code itself, from a person's machine and with a
person's token, on the same pull request:

- A finding on a line of the diff was posted as a comment on that line. One on a line
  outside the diff and one without a line were listed in the body, with their markers.
- A second post of the same findings file posted a review with the decision and no
  finding.
- A review with a comment on a line outside the diff was refused with 422, "Line could
  not be resolved". The posting code then posted the same finding in the body.
- The status `AI code review` was set to success on the head commit.
- A settings file the base commit does not have was read as missing, and the defaults
  were used.
- The three artifacts of the pull request were listed, each with its run's workflow,
  and the newest was downloaded: one file, `findings.json`. The download follows a
  redirect to the artifact store without the token.
- Still to check, in the workflow: the same calls with the Actions token and the
  permissions each job is given, and what GitHub answers when the gate job's token
  may not read the settings file.

Tried on 2026-12-04 with the workflows themselves, on pull request 5 of this repo:

- A first commit that changed one docstring was reviewed in 36 seconds for $0.14.
  The three reviewers answered with no finding, the findings file was kept as an
  artifact, the status was set to success and a review saying PASS was posted by
  `github-actions[bot]`.
- On a pull request event the manual inputs were empty, the fetch of the pull
  request's commits had credentials after two checkouts, and the artifact was passed
  from the review job to the gate job.
- A second commit put an off-by-one into the gate's round cap on purpose. The last
  findings file was fetched with the Actions token. All three reviewers raised the
  defect, the verifier confirmed it with a test run in a container on the head and on
  the base, and the review cost $0.57. The critical was posted as a comment on the
  changed line, the body said FAIL and round 1, and the status was set to failure.
- A third commit took the defect out again. The stored test was run again and passed,
  the body listed the critical as settled, no second comment was posted on its line,
  and the status turned to success. The review cost $0.11, and the three reviews of
  the pull request $0.82 together.
- Vitest in a container was tried later, below.

Tried on 2026-12-04 from another repo, public, with a `uv.lock` at its root and pytest,
after this repo was made public:

- The pull request that added the thin workflow was not reviewed, because the default
  branch had no copy of the workflow yet.
- The next pull request's run failed when it started, with no job run and no cost:
  "GitHub restricts `pull_request_target` on public repositories by default. To allow
  the event trigger, configure an Actions policy." GitHub's docs give 2026-12-02 as
  the day this default began to be enforced. Pull request 5 of this repo ran while the
  repo was private, where the default does not apply.
- An Actions policy in the repo lifted the block. It is limited to
  `.github/workflows/review-pull-requests.yaml`, its enforcement is active, and it
  allows the events `pull_request_target` and `workflow_dispatch`. It was created with
  `POST /repos/<owner>/<repo>/actions/policies`. The same policy was added to this repo.
- A failed start cannot be rerun. Closing and reopening the pull request started a
  new run.
- With the policy, the call across repos worked with no token: both jobs checked the
  tool out of this repo, the dependencies were installed in containers, the review
  completed, the status was set to success and a review saying PASS was posted by
  `github-actions[bot]`. The change was a few lines of one document. Two suggestions
  were posted as comments on its lines and one in the body, and the review cost $0.24.
- No reviewer raised a critical, so no test was run to confirm one. A test run in a
  container from another repo is still to try.

Tried on 2026-12-04, the manual start, on pull request 2 of the private scratch repo,
whose `main` holds the thin workflow and a settings file with `round_cap = 1`. The
three reviews of the pull request cost $0.17 together, and the manual starts nothing.

- A first commit planted a defect. The verifier confirmed it with a test run in a
  container, so a critical from another repo is tried too. The review said FAIL for
  two reasons: the open critical, and one round with a cap of 1.
- A second commit took the defect out, which left no diff against the base. No model
  was called, the critical was settled, and the review said FAIL for the cap alone.
- A manual start with the first commit, which was no longer the head: the review job
  stopped with "is not the head of pull request 2", the gate job was skipped, and
  nothing was posted. The status stayed as it was.
- A manual start with the head: the steps that install the dependencies and review
  the change were skipped, the gate job posted a review saying PASS, and the status
  turned to success.
- A third commit, a docstring: its review said FAIL for the cap again, so the
  override held for one commit only.

Tried on 2026-12-04, Vitest in a container, on pull request 3 of the scratch repo,
with version 2026.12.4.6:

- `main` got a JavaScript function with a Vitest test, and the pull request planted a
  defect in the function. All three reviewers raised it. The verifier wrote a Vitest
  test, the core ran it with `npx vitest run` in a container on the head, where it
  failed, and on the base, where it passed. The critical was posted on the changed
  line and the status was set to failure. The review cost $0.13.
- Every part of the wrapper has now been tried on a pull request.

## Open questions

None. The owner approved this design on 2026-12-04.

## Notes for the next session

Written and approved on 2026-12-04. The first two items of the plan are done, and the
scratch repo is kept for the end-to-end try. The launcher and the dependency install
are built and passed with Docker in CI. The posting code is built and on `main`, and
its real calls worked on the scratch repo's pull request. The two workflow files are
written on the branch `github-wrapper-workflows` and have not run. Next: the two model
keys as Actions secrets in this repo, the workflows on `main`, and a small pull request
to try them. The README section waits until a try has passed.
The panel's four specs and their comparison are in
`panels/2026-12-04-github-wrapper-design/` on the owner's machine.
