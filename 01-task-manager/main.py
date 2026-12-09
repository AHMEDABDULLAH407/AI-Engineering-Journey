import argparse
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO
from unicodedata import category
from uuid import UUID

from storage import DEFAULT_DATA_PATH, JsonTaskStorage, StorageError
from task import Task
from task_manager import TaskManager


SAVED_OUTPUT_ERROR = 3
BIDI_CONTROLS = frozenset(
    "\u061c\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069"
)


class OutputError(Exception):
    def __init__(self, error: Exception, *, saved: bool) -> None:
        super().__init__(str(error))
        self.saved = saved


@dataclass(frozen=True)
class CommandResult:
    lines: tuple[str, ...]
    exit_code: int = 0
    saved: bool = False


def escape_terminal_controls(text: str) -> str:
    """Render terminal controls, line separators, and bidi controls visibly."""
    return "".join(
        repr(char)[1:-1]
        if char in BIDI_CONTROLS or category(char) in {"Cc", "Zl", "Zp"}
        else char
        for char in text
    )


def write_output(text: str, stream: TextIO | None, *, saved: bool = False) -> None:
    try:
        if stream is None:
            raise OSError("Output stream is unavailable.")
        encoding = stream.encoding
        if encoding:
            text = text.encode(encoding, "backslashreplace").decode(encoding)
        stream.write(text)
        stream.flush()
    except (OSError, ValueError) as error:
        raise OutputError(error, saved=saved) from error


def write_error(message: str) -> None:
    write_output(f"Error: {escape_terminal_controls(message)}\n", sys.stderr)


class TerminalArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        super().error(escape_terminal_controls(message))

    def _print_message(self, message: str | None, file: TextIO | None = None) -> None:
        if message:
            write_output(message, sys.stderr if file is None else file)


def build_parser() -> argparse.ArgumentParser:
    parser = TerminalArgumentParser(
        description="Manage tasks in a local JSON file.",
    )
    parser.add_argument(
        "--data-file", type=Path, help="Use a different data file (default: tasks.json)."
    )
    commands = parser.add_subparsers(dest="command", required=True)

    add = commands.add_parser("add", help="Add a task.")
    add.add_argument("title", help="Task title. Quote titles containing spaces.")
    commands.add_parser("list", help="List all tasks.")
    complete = commands.add_parser("complete", help="Complete a task.")
    complete.add_argument("task_id", type=UUID, help="UUID of the task to complete.")
    delete = commands.add_parser("delete", help="Delete a task.")
    delete.add_argument("task_id", type=UUID, help="UUID of the task to delete.")
    commands.add_parser("help", help="Show usage instructions.")
    return parser


def format_task(task: Task) -> str:
    status = "Completed" if task.completed else "Pending"
    title = escape_terminal_controls(task.title)
    return f"{task.id} | {title} | {status}"


def main(
    argv: Sequence[str] | None = None,
    manager: TaskManager | None = None,
) -> int:
    """Run one command and return its exit code."""
    try:
        return _run_cli(argv, manager)
    except OutputError as error:
        message = f"Cannot write command output: {error}"
        if error.saved:
            message = f"Changes were saved. {message}"
        try:
            write_error(message)
        except OutputError:
            # No diagnostic can be delivered if stderr is unavailable.
            pass
        return SAVED_OUTPUT_ERROR if error.saved else 1


def _run_cli(argv: Sequence[str] | None, manager: TaskManager | None) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as error:
        return error.code

    if args.command == "help":
        parser.print_help()
        return 0

    if manager is not None:
        if args.data_file is not None:
            write_error("--data-file cannot be used with an injected manager.")
            return 2
        result = run_command(args, manager)
    else:
        try:
            storage = JsonTaskStorage(args.data_file or DEFAULT_DATA_PATH)
            with storage.locked():
                result = run_command(args, TaskManager(storage.load()), storage)
        except StorageError as error:
            result = CommandResult((str(error), *getattr(error, "__notes__", ())), exit_code=1)

    for line in result.lines:
        if result.exit_code:
            write_error(line)
        else:
            write_output(line + "\n", sys.stdout, saved=result.saved)
    return result.exit_code


def run_command(
    args: argparse.Namespace,
    manager: TaskManager,
    storage: JsonTaskStorage | None = None,
) -> CommandResult:
    """Prepare the command's output without writing to a stream."""
    if args.command == "list":
        lines = tuple(format_task(task) for task in manager.list_tasks())
        return CommandResult(lines or ("No tasks found.",))

    if args.command == "add":
        try:
            task = manager.add_task(args.title)
        except ValueError as error:
            return CommandResult((str(error),), exit_code=2)
        action = "Added"
    else:
        try:
            if args.command == "complete":
                task = manager.complete_task(args.task_id)
                action = "Completed"
            else:
                task = manager.delete_task(args.task_id)
                action = "Deleted"
        except KeyError:
            return CommandResult((f"task {args.task_id} was not found.",), exit_code=1)

    line = f"{action}: {format_task(task)}"
    if storage is not None:
        storage.save(manager.list_tasks())
    return CommandResult((line,), saved=storage is not None)


if __name__ == "__main__":
    exit_code = main()
    # Each write was flushed explicitly. Avoid retrying a failed flush at shutdown.
    sys.stdout = None
    sys.stderr = None
    raise SystemExit(exit_code)
