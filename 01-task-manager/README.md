# Task Manager

Use Python 3.11 or later. Run these commands from the project directory:

```text
python main.py help
python main.py add "Learn Python"
python main.py list
python main.py complete TASK_UUID
python main.py delete TASK_UUID
```

Use the UUID printed by `add` or `list`. Tasks are stored in UTF-8 JSON in
`tasks.json` next to the application, regardless of the working directory.
Pass `--data-file PATH` before the command to use another file. Its parent
directory must already exist. Names ending in `.lock` and names matching the
temporary file form `.<data-name>.<token>.tmp` are reserved. The application
checks both the supplied name and the resolved name before opening storage,
with case-insensitive checks on Windows. Windows data filenames with a colon
or a trailing dot or space are also rejected. Git ignore rules cover the
default data file and its companion files. Custom data files, locks, and
temporary files may need their own ignore rules.

## Storage behavior

A missing file starts with an empty collection. An invalid file or unsupported
schema version stops the command and leaves the file in place. Storage validates
the entire collection before writing, including UUID uniqueness, title validity,
and boolean completion status. A mutating command writes and syncs a temporary
file in the same directory, then replaces the data file before reporting success.
This prevents readers from seeing a partially written file on a filesystem that
supports atomic replacement. If a save fails and the temporary file cannot be
removed, the application reports both errors. Abrupt termination may also leave
a temporary file behind. The application does not sync the directory after
replacement, so the latest update is not guaranteed to survive sudden power loss.

Commands use an OS lock on the stable companion file `tasks.json.lock` (or the
equivalent name for a custom path). They lock before loading and hold the lock
through any save. If another process holds the lock, the command reports that
the file is busy and can be retried. The OS releases the lock with the open
handle, and the companion file remains in place. Do not remove it while the
application may be using it. This protection assumes cooperating processes on a
local filesystem using the same resolved data path. External edits, hard-link
aliases, and network filesystem locking are outside that guarantee. On Windows,
an open handle to the data file can prevent replacement. Even a concurrent
path resolution can briefly trigger this failure. The application reports the
storage error, leaves the existing data in place, and performs no automatic
retry.

## Output and exit codes

The CLI shows Unicode normally when the output stream supports it. Terminal
control characters, line separators, bidirectional controls, and characters
the stream cannot encode are shown as visible escapes. Stored task titles are
unchanged by this display formatting.

| Code | Meaning |
| --- | --- |
| `0` | The command completed and its output was delivered to the stream. |
| `1` | An operation or storage failure, or an output failure without a saved change. |
| `2` | Invalid command usage. |
| `3` | The change was saved, but the result could not be written or flushed. The application reports this on standard error when available. Check the saved state before repeating the command. |
