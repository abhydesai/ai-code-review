# The GitHub wrapper in detail

What `docs/SPEC.md` leaves out about the wrapper: what starts a review, the two jobs, the
containers for test runs, where each finding is posted, the commands, and the limits as
built. The code is in `github_wrapper/` and `.github/workflows/`.

## What starts a review

- Each project holds a thin workflow, `.github/workflows/review-pull-requests.yaml`,
  copied from this repo as it is. It calls the reusable workflow
  `abhydesai/ai-code-review/.github/workflows/ai-code-review.yaml@main` and passes it
  the two model keys from the project's Actions secrets. This repo holds the same thin
  workflow for its own pull requests.
- The event is `pull_request_target`, for a pull request that is opened, reopened, given
  a new commit or marked ready for review. With this event GitHub runs the default
  branch's copy of the workflow and hands it the secrets. A workflow change must
  therefore be on the default branch before it has any effect, and the pull request
  that adds the thin workflow is not reviewed.
- Skipped, with nothing posted: a draft, a pull request from a fork, and a pull request
  into a branch other than the default one. Changing a pull request's base to the
  default branch starts no review; its next commit does, and so does closing and
  reopening it.
- Also skipped: a pull request with the label `review-locally`, for one whose reviews run
  on a person's machine. The condition is in the reusable workflow, so it holds in every
  project without a new copy of the thin one. GitHub puts the labels in the event, so
  the label counts from the next event on: it is put on before a push, and it does not
  stop a review that has started. No status is set on a skipped commit.
- A new commit cancels a review of the same pull request that is still running.
- The base and head commits come from the event, never from `github.sha`.
- The override is a manual start (`workflow_dispatch`) with the pull request's number
  and its head commit in full. It lifts the round cap for that commit only. A commit
  that is not the pull request's head stops the review job, and nothing is posted. A
  manual start does not skip a draft, a pull request from a fork or one with the label.
- GitHub blocks `pull_request_target` in public repos by default, and the run then
  fails when it starts, with no job run. A public repo needs an Actions policy that
  allows the events `pull_request_target` and `workflow_dispatch` for the thin
  workflow's file. It is set under Settings, Actions, Policies, or with
  `POST /repos/<owner>/<repo>/actions/policies`. A run that failed at the start cannot
  be rerun; closing and reopening the pull request starts a new one.

## The review job

Holds the model keys and read access only: `contents: read`, `actions: read` for the
artifacts, and `pull-requests: read`.

1. Reads the request. On a pull request event the number, the base and the head come
   from the event. On a manual start they are read from GitHub's API.
2. Checks out this repo at `main` into `tool/`, installs it with
   `uv sync --locked --no-dev` and puts its commands on the path.
3. Checks out the project at its default branch with its full history, so that the
   merge base can be found, and fetches the pull request's commits from
   `refs/pull/<number>/head` as git data. No file from the pull request is run on the
   runner outside a container.
4. Downloads the findings file of the last review of this pull request, if there is
   one.
5. If that file is a completed review of the same head commit, skips to the upload. A
   manual start on a reviewed commit therefore calls no model.
6. Installs the test dependencies, as described below.
7. Runs `ai-code-review run` with the base, the head and the last findings file, and
   with the test launcher named in its environment. Only this step has the model keys
   in its environment.
8. Uploads the findings file as the artifact `ai-code-review-findings-pr-<number>`,
   whether or not the review completed. The reviewers' answers that `run` saves beside
   it are uploaded as a second artifact, `ai-code-review-answers-pr-<number>`.

## The containers for test runs

- The core reads the environment variable `AI_CODE_REVIEW_TEST_LAUNCHER`, which names
  an executable. With it, the core starts each test run by calling the executable, in
  the folder of the copy it made, with the side (`base` or `head`) and the test
  command. The core knows nothing about containers. `docs/spec/core.md` has the detail.
- `ai-code-review-test-launcher` is the launcher. It runs the test command with
  `docker run`, with no network and no environment from the job, and returns the
  command's exit code. It reads the folder of installed dependencies from
  `AI_CODE_REVIEW_TEST_DEPENDENCIES`, which must be a full path.
- `ai-code-review-install-test-dependencies --base <commit> --head <commit> --out
  <folder>` installs the dependencies once for the base and once for the head, each in
  a container that has the network and no keys: `uv sync --frozen`, and
  `npm ci --ignore-scripts` where there is a `package-lock.json`. It writes
  `<folder>/head` and `<folder>/base`, each with its side's code and what was installed
  beside it. When the lock files of both sides are the same, one install serves both.
- Each test container gets its side's installed dependencies mounted read-only.
- The base side is the commit where the pull request left the default branch, because
  that is where the core runs base-side tests. It is not the default branch's tip.
- The images are public ones, named in `docs/TECH_STACK.md` and pinned by digest in
  `github_wrapper/test_containers.py`. This repo ships no image file, and nothing is
  built or cached, so every review pays for one install. A project that needs another
  Python gets it from `uv` during the install.
- Containers run as the runner's user, so that the core can delete the copy afterwards.
- At the time limit the core kills the launcher, and a killed `docker run` leaves its
  container running. The launcher therefore stops its container a few seconds before
  the limit it is given. With a launcher, a test that runs out of time is reported
  with exit code 124 and not as timed out.
- A test run that cannot be started stops the review as not completed.

## The gate job

Holds write access to pull requests and to commit statuses, `contents: read` for the
project's settings file, and no model keys. It never checks out the pull request's
code. It runs when the review job failed too, so that the commit still gets a status.
It does not run when the review job could not read the request, because it then has no
commit to set a status on.

1. Downloads the findings file the review job uploaded.
2. Runs `ai-code-review-post-review --pr <number> --head <commit> --findings <file>`,
   with `--override` on a manual start.

The command decides pass or fail itself, with the core's `decide_gate`, and reads
`.ai-code-review.toml` at the base commit through GitHub's API. The review job reads
the file in its checkout of the default branch, so the two read different commits when
the default branch moved in between; both are the default branch's, not the change's.
Then it:

- sets the commit status `AI code review` on the head commit: success only when the
  gate passed, failure in every other case. The status links to the workflow run. It
  shows on the pull request as a check, and a later run's status replaces it.
- posts one review on the pull request, of the kind that only comments. It never
  approves and never asks for changes.

GitHub can answer the post of the review with a server error after it has kept the
review. So after a server error or no answer, the command lists the pull request's
reviews and counts the review as posted when one is there that was not there before the
post, on the head commit, with the body it sent. When none is there it posts once more,
and looks again in the same way if that post also gets a server error or no answer.

It leaves with 0 when both were done, whatever the decision, and with 1 when GitHub
could not be reached or refused. Without a findings file that is a review of `--head`,
or with a settings file it cannot use, it sets the status to failure and posts no
review. With `--override` it first checks that `--head` is the pull request's head, and
posts nothing when it is not.

## Where each finding is posted

- A finding on a line the diff shows is a comment on that line. The lines the diff
  shows are read from the patches of the pull request's files.
- Every other finding is listed in the body of the review with its file's path, and a
  link to the line when it has one. That covers a finding without a line, a finding on
  a line outside the diff, such as most pre-existing defects, and a finding in a file
  GitHub gives no patch for, such as a very large one.
- GitHub refuses a review that holds a comment on a line outside the diff, and does not
  say which comment it refused. Every line comment of that review then moves to the
  body and the review is posted again. No finding is dropped.
- Each posted finding carries a hidden marker,
  `<!-- ai-code-review finding <id>:<kind> -->`. A later round, or a rerun, posts only
  findings with no marker on the pull request yet. Markers are looked for in the pull
  request's reviews and line comments. The kind is in the marker so that a suggestion a
  later round confirms as a critical is posted again.
- The body of the review also says PASS or FAIL with the gate's reasons, the round,
  each earlier critical as open or settled, how many findings were left out by the
  limits, and what the review cost.

## The findings file between rounds

`ai-code-review-fetch-last-findings --pr <number> --out <file>` downloads the newest
artifact named `ai-code-review-findings-pr-<number>` that a run of this workflow wrote.
The artifact holds one file. The command writes nothing when there is no such artifact.

Both commands that talk to GitHub read `GITHUB_REPOSITORY`, `GITHUB_TOKEN` and
`GITHUB_RUN_ID` from the environment. The workflow must pass the token, which a step
does not get by itself.

One concurrency group covers a pull request's runs and its manual starts, so that two
gate jobs do not post the same finding.

## The posting code

`github_wrapper/` is a package of its own in this repo, standard library only. The core
imports nothing from it. The GitHub API sits behind one interface, `GitHub` in
`github_api.py`, which the tests replace with a made-up one. The test that needs Docker
itself is in `tests_with_docker/` and runs as a CI step of its own.

## Limits

- A pull request can add a workflow of its own that sets a status named
  `AI code review` or reads the repo's secrets. The tool is built for good-faith use.
- GitHub deletes an artifact after 90 days. A pull request open longer loses its
  findings file, and its next review starts as a first round.
- The test containers hold Python, `uv`, Node and the project's packages. A test that
  needs a system package or a running service, such as Postgres or Redis, fails in
  them on the base and on the head alike, so it cannot confirm a critical.
- Dependencies are installed with the network and without keys, so an install script
  of a Python package could reach the network.
- Only lock files at the repo's root are installed. A project whose `uv.lock` or
  `package-lock.json` sits in a subfolder gets no packages.
- Packages that npm puts in a workspace's own `node_modules` folder are not mounted,
  only the root's.
- Only a test command that starts with `uv` or `npx` runs on GitHub. A project that
  sets another test command gets reviews that stop as not completed.
- One install serves both sides when their lock files are the same. That is wrong when
  the head changes which dependency groups are installed, or moves the package to
  another folder, and leaves the lock file as it was.
- An id names a line of a file. A second, different suggestion on a line that already
  has a posted suggestion is not posted.
- A review on a person's machine uploads no findings file. When the label
  `review-locally` is taken off, the next review on GitHub continues from the last one
  that ran there.
- Where the check is required, a pull request with the label `review-locally` cannot be
  merged without a manual start, because its new commits get no status.
- The check can be made required in the branch rules only on a public repo or with
  GitHub Pro.
- A pytest project whose tests import a module from the repo's root needs `pythonpath`
  set or the project installed. This is the project's own setup, and it is the same on
  a person's machine.
