import subprocess
import sys
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest import TestCase
from uuid import UUID

from main import main
from task_manager import TaskManager


PROJECT_DIR = Path(__file__).resolve().parents[1]


class MainTests(TestCase):
    def test_import_main_is_silent(self) -> None:
        result = subprocess.run(
            [sys.executable, "-B", "-c", "import main"],
            cwd=PROJECT_DIR,
            capture_output=True,
            text=True,
            check=True,
        )

        self.assertEqual(result.stdout, "")
        self.assertEqual(result.stderr, "")

    def test_process_propagates_exit_codes_and_does_not_persist_tasks(self) -> None:
        added = self.run_process("add", "Learn Python")
        self.assertEqual(added.returncode, 0)
        self.assertIn("Learn Python | Pending", added.stdout)
        self.assertEqual(self.run_process("list").stdout, "No tasks found.\n")

        missing = self.run_process("delete", str(UUID(int=0)))
        self.assertEqual(missing.returncode, 1)
        self.assertIn("was not found", missing.stderr)

        invalid = self.run_process("complete", "bad-id")
        self.assertEqual(invalid.returncode, 2)
        self.assertIn("UUID", invalid.stderr)

    def run_process(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-B", "main.py", *args],
            cwd=PROJECT_DIR,
            capture_output=True,
            text=True,
        )


class CommandTests(TestCase):
    def setUp(self) -> None:
        self.manager = TaskManager()

    def invoke(self, *args: str) -> tuple[int, str, str]:
        stdout = StringIO()
        stderr = StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = main(args, manager=self.manager)
        return code, stdout.getvalue(), stderr.getvalue()

    def test_help_command_and_flag_describe_commands_and_memory_limit(self) -> None:
        for argument in ("help", "--help"):
            with self.subTest(argument=argument):
                code, stdout, stderr = self.invoke(argument)
                self.assertEqual((code, stderr), (0, ""))
                self.assertIn("{add,list,complete,delete,help}", stdout)
                self.assertIn("lost when the process exits", stdout)

    def test_empty_list(self) -> None:
        self.assertEqual(self.invoke("list"), (0, "No tasks found.\n", ""))

    def test_lifecycle_with_shared_manager(self) -> None:
        code, stdout, stderr = self.invoke("add", "  Learn Python  ")
        task, = self.manager.list_tasks()
        pending = f"{task.id} | Learn Python | Pending\n"
        completed = f"{task.id} | Learn Python | Completed\n"
        self.assertEqual((code, stdout, stderr), (0, "Added: " + pending, ""))
        self.assertEqual(self.invoke("list"), (0, pending, ""))

        self.assertEqual(
            self.invoke("complete", str(task.id)), (0, "Completed: " + completed, "")
        )
        self.assertTrue(task.completed)
        self.assertEqual(self.invoke("list"), (0, completed, ""))

        self.assertEqual(
            self.invoke("delete", str(task.id)), (0, "Deleted: " + completed, "")
        )
        self.assertEqual(self.invoke("list"), (0, "No tasks found.\n", ""))

    def test_list_displays_all_tasks_in_order(self) -> None:
        first = self.manager.add_task("Learn Python")
        second = self.manager.add_task("Learn Python")
        second.complete()
        self.assertEqual(
            self.invoke("list"),
            (0, f"{first.id} | Learn Python | Pending\n"
                f"{second.id} | Learn Python | Completed\n", ""),
        )

    def test_blank_title_is_a_usage_error(self) -> None:
        code, stdout, stderr = self.invoke("add", " \t")
        self.assertEqual((code, stdout), (2, ""))
        self.assertIn("Task title cannot be empty", stderr)
        self.assertEqual(self.manager.list_tasks(), ())

    def test_missing_task_is_an_operation_error(self) -> None:
        task_id = str(UUID(int=0))
        for command in ("complete", "delete"):
            with self.subTest(command=command):
                code, stdout, stderr = self.invoke(command, task_id)
                self.assertEqual((code, stdout), (1, ""))
                self.assertIn(f"task {task_id} was not found", stderr)

    def test_invalid_uuid_is_a_usage_error(self) -> None:
        for command in ("complete", "delete"):
            with self.subTest(command=command):
                code, stdout, stderr = self.invoke(command, "bad-id")
                self.assertEqual((code, stdout), (2, ""))
                self.assertIn("UUID", stderr)
                self.assertIn("bad-id", stderr)

    def test_invalid_command_syntax_is_a_usage_error(self) -> None:
        for args in ((), ("unknown",), ("add",), ("complete",), ("delete",)):
            with self.subTest(args=args):
                code, stdout, stderr = self.invoke(*args)
                self.assertEqual((code, stdout), (2, ""))
                self.assertIn("usage:", stderr)

    def test_every_task_display_escapes_controls_without_changing_the_title(self) -> None:
        controls = "".join(chr(code) for code in (*range(32), *range(127, 160)))
        title = f"مهمة {controls}\u2028\u2029 Python café"
        visible_title = (
            "مهمة "
            + "".join(
                {9: r"\t", 10: r"\n", 13: r"\r"}.get(ord(char), f"\\x{ord(char):02x}")
                for char in controls
            )
            + r"\u2028\u2029 Python café"
        )

        added = self.invoke("add", title)
        (task,) = self.manager.list_tasks()
        task_id = task.id
        pending = f"{task_id} | {visible_title} | Pending"
        completed = f"{task_id} | {visible_title} | Completed"
        cases = (
            (added, f"Added: {pending}"),
            (self.invoke("list"), pending),
            (self.invoke("complete", str(task_id)), f"Completed: {completed}"),
            (self.invoke("list"), completed),
            (self.invoke("delete", str(task_id)), f"Deleted: {completed}"),
        )
        for (code, stdout, stderr), expected in cases:
            with self.subTest(expected=expected):
                self.assertEqual((code, stderr), (0, ""))
                self.assertNotIn("\x1b", stdout)
                self.assertEqual(stdout.splitlines(), [expected])
                self.assertEqual(stdout, expected + "\n")

        self.assertEqual(task.title, title)
        self.assertEqual(task.id, task_id)
        self.assertTrue(task.completed)

    def test_argparse_escapes_controls_in_unrecognized_arguments(self) -> None:
        code, stdout, stderr = self.invoke("list", "extra\x1b\n\r\t\b\x7f\x9b")

        self.assertEqual((code, stdout), (2, ""))
        self.assertNotIn("\x1b", stderr)
        usage, error = stderr.splitlines()
        self.assertTrue(usage.startswith("usage:"))
        self.assertIn(r"unrecognized arguments: extra\x1b\n\r\t\x08\x7f\x9b", error)
