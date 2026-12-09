import argparse
import sys
from collections.abc import Sequence
from unicodedata import category
from uuid import UUID

from task import Task
from task_manager import TaskManager


def escape_terminal_controls(text: str) -> str:
    """Render control characters and line separators as visible escapes."""
    return "".join(
        repr(char)[1:-1] if category(char) in {"Cc", "Zl", "Zp"} else char
        for char in text
    )


class TerminalArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        super().error(escape_terminal_controls(message))


def build_parser() -> argparse.ArgumentParser:
    parser = TerminalArgumentParser(
        description="Manage tasks for the current process.",
        epilog="Tasks are stored in memory and are lost when the process exits.",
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
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as error:
        return error.code

    if args.command == "help":
        parser.print_help()
        return 0

    if manager is None:
        manager = TaskManager()

    if args.command == "list":
        tasks = manager.list_tasks()
        if not tasks:
            print("No tasks found.")
        for task in tasks:
            print(format_task(task))
        return 0

    if args.command == "add":
        try:
            task = manager.add_task(args.title)
        except ValueError as error:
            print(f"Error: {error}", file=sys.stderr)
            return 2
        print(f"Added: {format_task(task)}")
        return 0

    try:
        if args.command == "complete":
            task = manager.complete_task(args.task_id)
            print(f"Completed: {format_task(task)}")
        else:
            task = manager.delete_task(args.task_id)
            print(f"Deleted: {format_task(task)}")
    except KeyError:
        print(f"Error: task {args.task_id} was not found.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
