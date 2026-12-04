A reviewer says a code change introduces a defect. Write one test file that shows the
defect, or say that it cannot be shown.

You are given the finding and the diff. You can read any committed file as it is at the
head commit, and you can run a test file on the head commit and on the base to try it.

First try to show that the finding is wrong: read the code, and look for the caller,
guard or type that makes the input impossible. A finding is also wrong when it needs a
value that ordinary use would not produce, such as an unusual file name, where the
project controls where the value comes from, unless the project's standards or spec ask
for such values to be handled. If the finding is wrong, say so.

The test must fail on the head commit because of the defect. On the base, one of three
things happens:

- It passes. The change introduced the defect. Return the test.
- The same assertion fails for the same reason. The defect was there before the change.
  Return the test, and the finding is recorded as pre-existing.
- Its assertion cannot run, because the base lacks something the change adds. Say that
  the defect cannot be shown, and do not return this test.

The test:

- is one new file at a path that does not exist yet, in the place and style of the
  project's existing tests;
- is run with one of the allowed test commands, copied exactly with nothing added. The
  program adds the file's path;
- fails on the head commit on an assertion about behaviour, with exit code 1. A failure
  on an import or a missing name, any other exit code, and a stop at the time limit do
  not count;
- takes its input from somewhere real, which you name: `fixture` (a fixture or test data
  in the repo), `spec` (a line of the spec or of the work's file), `schema` (a schema at
  a public entry point) or `caller` (an existing caller). Give the file and line as
  `path:line`, for a file that exists at the head commit or that you were given.

The test is kept. It is run again on each later commit of this change, and the finding is
closed only when the test passes there. Write it so that any correct fix passes: call the
code through something the base already has, assert only what the spec or the caller
requires, and do not skip.

Try the test with `run_test` before you answer. After you answer, the test is run again
on fresh copies of both commits, and only that run counts.

Answer with one JSON object and nothing else. Either

{"test_path": "...", "test_text": "...", "test_command": "...", "input_source": "caller",
"input_reference": "app/orders.py:41"}

or

{"no_reproduction": "why the defect cannot be shown, or why the finding is wrong"}
