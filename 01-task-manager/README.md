# Task Manager

## Project Overview

Task Manager is a command-line application for keeping a local task list. Run
one command at a time to add, view, complete, or delete tasks. A UTF-8 JSON file
keeps the list between runs.

## Features

- Assign each task a UUID and keep its title and completion status across runs.
- List pending and completed tasks in insertion order.
- Use the default data file or choose a separate file with `--data-file`.
- Validate stored data, replace files atomically where supported, and coordinate
  access by cooperating processes through an operating-system lock.
- Display Unicode titles, including Arabic, and escape characters that cannot
  be displayed safely in the output stream.

## Requirements

- The declared minimum is **Python 3.11**. Local verification and the GitHub
  Actions matrix use **Python 3.13**. Python 3.11 and 3.12 are outside the
  current test matrix.
- The application and tests use the Python standard library. No packages need
  to be installed with `pip`.
- Use a writable local directory for the data file and its companion files.
  The directory must already exist.

## Installation

Clone the repository if you do not already have a checkout.

```sh
git clone https://github.com/AHMEDABDULLAH407/AI-Engineering-Journey.git
cd AI-Engineering-Journey
```

From a checkout of the branch, tag, or commit that contains this project, enter
its directory. Run the examples in this README from there.

```sh
cd 01-task-manager
python --version
```

## Quick Start

```sh
python main.py help
python main.py list
```

The first command shows the available commands. The second reads the default
task list and shows `No tasks found.` if it is empty.

## CLI Commands

```text
python main.py [--data-file PATH] COMMAND [ARGUMENT]
```

| Command | Behavior |
| --- | --- |
| `add "TITLE"` | Create a pending task and print its UUID, title, and status. Quote titles containing spaces. |
| `list` | Print each task’s UUID, title, and status in insertion order. |
| `complete TASK_UUID` | Mark the task complete. Completing it again preserves the completed state. |
| `delete TASK_UUID` | Remove the task identified by the UUID. |
| `help` or `--help` | Show general usage. Use `COMMAND --help` for command-specific usage. |

Put `--data-file PATH` before the command. Use the UUID shown by `add` or
`list` when running `complete` or `delete`.

## Usage Examples

Start with an unused filename, such as `demo-tasks.json`, to keep this example
separate from your usual task list.

```sh
python main.py --data-file demo-tasks.json add "Prepare the release"
python main.py --data-file demo-tasks.json list
```

Copy the UUID shown in the output. Replace the example UUID below with the one
your command printed.

```sh
python main.py --data-file demo-tasks.json complete 4c15478c-4431-445c-a379-e68e32125a39
python main.py --data-file demo-tasks.json list
python main.py --data-file demo-tasks.json delete 4c15478c-4431-445c-a379-e68e32125a39
python main.py --data-file demo-tasks.json list
```

The first listing shows the task as `Pending`, the second as `Completed`,
and the final listing reports `No tasks found.` if this was the only task.

## Project Structure

| Path | Responsibility |
| --- | --- |
| `main.py` | Parse CLI arguments, coordinate storage access, and report results and errors. |
| `task.py` | Define a task’s UUID, title, completion state, and restoration from saved data. |
| `task_manager.py` | Manage the in-memory collection and implement task operations. |
| `storage.py` | Resolve the data path, validate and serialize JSON, lock storage, and replace files. |
| `tests/test_task.py` | Verify the task model and its invariants. |
| `tests/test_task_manager.py` | Verify the collection and business operations. |
| `tests/test_storage.py` | Verify persistence, data validation, locking, and save failures. |
| `tests/test_main.py` | Verify the CLI, process exit codes, Unicode output, and behavior across processes. |
| `.gitignore` | Ignore default storage artifacts and local Python environment and cache files. |

The repository-level `.github/workflows/task-manager-ci.yml` defines the CI
job for this project.

## Software Architecture

`Task` holds domain state and normalizes titles. `TaskManager` indexes tasks
by UUID and applies business operations in memory. `JsonTaskStorage` converts
between tasks and the JSON schema and owns file access. The CLI coordinates
those components for each invocation and translates the outcome into output
and an exit code.

## JSON Storage

The default data file is `tasks.json` next to the application, regardless of
the working directory. Relative paths passed to `--data-file` are resolved
from the current working directory. A missing file starts with an empty
collection. The version 1 schema stores each task’s `id`, `title`, and boolean
`completed` flag.

The application validates the entire collection before reading it into the
manager or writing it to disk. It rejects malformed JSON, unsupported schema
versions, duplicate fields or UUIDs, and invalid task values. A failed read
leaves the existing data file in place.

For a save, the application writes and syncs a temporary file in the same
directory, then replaces the data file. Filesystems that support atomic
replacement expose either the previous complete file or the new complete
file. If the save fails, the application attempts to remove the temporary file
and reports a cleanup failure alongside the original save error when needed.

## Concurrency and File Locking

The application locks a stable companion file such as `tasks.json.lock`.
It uses `msvcrt.locking` on Windows and `fcntl.flock` on Ubuntu. A command
acquires the lock before reading and holds it through any in-memory
modification, save, and preparation of its result. It releases the lock
before writing any results or errors to standard output or standard error.
The result reflects the command’s own snapshot, even if another process
changes the file before the result reaches the terminal.

If another process holds the lock, the command reports that the file is busy.
The OS releases the lock when the handle closes. The companion file remains
in place. Keep it in place while the application may be using it.

## Security Features

- The CLI validates UUID arguments and rejects titles that are empty after
  trimming surrounding whitespace. Storage also validates titles and UUIDs.
- Terminal controls, line separators, bidirectional controls, and characters
  unsupported by the output encoding are rendered as visible escapes. Display
  formatting preserves the stored title.
- Data paths cannot use names ending in `.lock` or names of the form
  `.<data-name>.<token>.tmp`. The application checks both the supplied name and
  the resolved name, using case-insensitive checks on Windows. Windows data
  filenames with a colon or a trailing dot or space are rejected as well.
- Git ignore rules cover the default data file and companion files. Custom
  data files, locks, and temporary files may need their own ignore rules.

## Exit Codes

| Code | Meaning |
| --- | --- |
| `0` | The command succeeded and its output was written and flushed. |
| `1` | An operation or storage failure, or an output failure without a saved change. Examples include a missing task, invalid stored data, or a busy lock. |
| `2` | Invalid command usage, such as a malformed UUID or a blank title. |
| `3` | The change was saved, but its result could not be written or flushed. The CLI reports this on standard error when available. Check the saved state before repeating the command. |

## Running Tests

From `01-task-manager`, run the same command that CI uses.

```sh
python -B -m unittest discover -s tests -v
```

Storage and CLI tests use temporary directories, in-memory streams, or an
in-memory task manager to isolate tests from the default data file.

## Continuous Integration

The `Task Manager CI` workflow runs the test suite with Python 3.13 on
`windows-latest` and `ubuntu-latest`. It runs on pushes and pull requests
that change this project or its workflow file. It also supports manual
dispatch once the workflow is available on the default branch.

Open the [Task Manager CI workflow](https://github.com/AHMEDABDULLAH407/AI-Engineering-Journey/actions/workflows/task-manager-ci.yml),
select a run, and expand `Run unit tests` under each platform’s job to see
the results. The [run for commit `c90e01e`](https://github.com/AHMEDABDULLAH407/AI-Engineering-Journey/actions/runs/48281844314)
shows both platform jobs.

## Known Limitations

- The lock coordinates cooperating processes on a local filesystem that use
  the same resolved data path. External edits, hard-link aliases, and network
  filesystem locking are outside this guarantee.
- On Windows, another open handle to the data file can prevent replacement.
  Concurrent path resolution can also trigger a transient replacement error.
  The application reports the failure and leaves the existing data in place.
  Commands perform no automatic retries.
- The application does not sync the directory after replacement. The latest
  update may be lost after sudden power failure. Abrupt process termination
  may also leave a temporary file behind.
- JSON storage reads the full collection into memory and rewrites it on each
  successful save. Task data is plain text, so use local file permissions to
  control access.

## Future Improvements

- Add CI coverage for Python 3.11 and 3.12.
- Evaluate directory syncing on supported filesystems to improve durability
  after a power failure.
- Explore a machine-readable output format for scripts that consume task data.
