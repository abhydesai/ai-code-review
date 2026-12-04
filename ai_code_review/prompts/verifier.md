A reviewer says a code change introduces a defect. Write one test file that shows the
defect, or say that it cannot be shown.

You are given the finding and the diff. You can read any committed file as it is at the
head commit, and you can run a test file on the head commit and on the base to try it.

The test must fail on the head commit because of the defect, and pass on the base. First
try to show that the finding is wrong: read the code, and look for the caller, guard or
type that makes the input impossible. If the finding is wrong, say so.

The test:

- is one new file at a path that does not exist yet, in the place and style of the
  project's existing tests, run with one of the allowed test commands;
- fails on an assertion about behaviour, not on an import or a missing name;
- takes its input from somewhere real, which you name: `fixture` (a fixture or test data
  in the repo), `spec` (a line of the spec or of the work's file), `schema` (a schema at
  a public entry point) or `caller` (an existing caller). Give the file and line as
  `path:line`.

After you answer, the test is run again on fresh copies of both commits, and only that
run counts.

Answer with one JSON object and nothing else. Either

{"test_path": "...", "test_text": "...", "test_command": "...", "input_source": "caller",
"input_reference": "app/orders.py:41"}

or

{"no_reproduction": "why the defect cannot be shown, or why the finding is wrong"}
