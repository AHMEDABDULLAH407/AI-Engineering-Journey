import json
import os
import subprocess
import sys
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from unittest import TestCase
from unittest.mock import patch
from uuid import UUID

from main import main
from task_manager import TaskManager


PROJECT_DIR = Path(__file__).resolve().parents[1]


class MainTests(TestCase):
    def setUp(self) -> None:
        self.data_path = Path(self.enterContext(TemporaryDirectory())) / "tasks.json"

    def test_ascii_subprocess_escapes_titles_and_errors_without_changing_data(self) -> None:
        title = "مهمة عربية"
        env = dict(os.environ, PYTHONIOENCODING="ascii")
        added = self.run_process("add", title, env=env)
        self.assertEqual((added.returncode, added.stderr), (0, ""))
        escaped = title.encode("ascii", "backslashreplace").decode("ascii")
        self.assertIn(escaped, added.stdout)
        self.assertIn(escaped, self.run_process("list", env=env).stdout)
        records = json.loads(self.data_path.read_bytes())["tasks"]
        self.assertEqual([task["title"] for task in records], [title])
        invalid = self.run_process("list", title, env=env)
        self.assertEqual(invalid.returncode, 2)
        self.assertIn(escaped, invalid.stderr)

    def test_closed_stdout_pipe_keeps_committed_exit_code_at_process_shutdown(self) -> None:
        script = (
            "import runpy, sys; sys.stdin.read(); sys.argv.pop(0); "
            "runpy.run_path(sys.argv[0], run_name='__main__')"
        )
        with subprocess.Popen(
            [
                sys.executable, "-B", "-c", script, "main.py",
                "--data-file", str(self.data_path), "add", "Persist once",
            ],
            cwd=PROJECT_DIR,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        ) as process:
            process.stdout.close()
            process.stdout = None
            try:
                _, stderr = process.communicate(input=b"", timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.communicate()
                raise
        self.assertEqual(process.returncode, 3, stderr)
        self.assertIn(b"Changes were saved", stderr)
        self.assertNotIn(b"Traceback", stderr)
        self.assertEqual(len(json.loads(self.data_path.read_bytes())["tasks"]), 1)

    def test_paused_list_output_does_not_block_another_process_from_adding(self) -> None:
        added = self.run_process("add", "Original task")
        self.assertEqual(added.returncode, 0, added.stderr)
        ready = self.data_path.parent / "list-writing"
        script = """
import sys
from pathlib import Path
from unittest.mock import patch
from main import main

write = sys.stdout.write

def paused_write(text):
    Path(sys.argv[1]).touch()
    if sys.stdin.read(1) != "x":
        raise RuntimeError("Output was not released by the test.")
    return write(text)

with patch.object(sys.stdout, "write", side_effect=paused_write):
    raise SystemExit(main(["--data-file", sys.argv[2], "list"]))
"""
        with subprocess.Popen(
            [sys.executable, "-B", "-c", script, str(ready), str(self.data_path)],
            cwd=PROJECT_DIR,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        ) as listing:
            try:
                deadline = monotonic() + 10
                while not ready.exists() and listing.poll() is None and monotonic() < deadline:
                    sleep(0.01)
                self.assertTrue(ready.exists(), "list did not reach the paused output")
                concurrent = self.run_process("add", "Concurrent task")
                self.assertEqual(concurrent.returncode, 0, concurrent.stderr)
                stdout, stderr = listing.communicate(input="x", timeout=10)
                self.assertEqual((listing.returncode, stderr), (0, ""))
                self.assertEqual(stdout, added.stdout.removeprefix("Added: "))
                self.assertIn("Concurrent task | Pending", self.run_process("list").stdout)
            finally:
                if listing.poll() is None:
                    listing.kill()
                    listing.communicate(timeout=10)

    def test_mutation_outputs_after_releasing_lock_and_committing_change(self) -> None:
        task_id = ""
        for command in ("add", "complete", "delete"):
            with redirect_stdout(StringIO()) as stdout:
                write = stdout.write

                def verify_commit(text: str) -> int:
                    observed = self.run_process("list")
                    self.assertEqual(observed.returncode, 0, observed.stderr)
                    expected = (
                        "No tasks found.\n"
                        if command == "delete"
                        else text.split(": ", maxsplit=1)[1]
                    )
                    self.assertEqual(observed.stdout, expected)
                    return write(text)

                argument = "Original task" if command == "add" else task_id
                with patch.object(stdout, "write", side_effect=verify_commit):
                    code = main(["--data-file", str(self.data_path), command, argument])
                self.assertEqual(code, 0, command)
                if command == "add":
                    task_id = stdout.getvalue().removeprefix("Added: ").split(" | ")[0]

    def test_command_errors_are_written_after_releasing_lock(self) -> None:
        for args, expected in (
            (("add", " "), 2),
            (("complete", str(UUID(int=0))), 1),
            (("delete", str(UUID(int=0))), 1),
        ):
            with self.subTest(args=args), redirect_stderr(StringIO()) as stderr:
                write = stderr.write

                def verify_unlocked(text: str) -> int:
                    observed = self.run_process("list")
                    self.assertEqual(
                        (observed.returncode, observed.stdout),
                        (0, "No tasks found.\n"),
                        observed.stderr,
                    )
                    return write(text)

                with patch.object(stderr, "write", side_effect=verify_unlocked):
                    code = main(["--data-file", str(self.data_path), *args])
                self.assertEqual(code, expected)
                self.assertIn("Error:", stderr.getvalue())

    def test_broken_output_after_save_reports_committed_change(self) -> None:
        stderr = StringIO()
        with (
            redirect_stdout(StringIO()) as stdout,
            redirect_stderr(stderr),
            patch.object(stdout, "flush", side_effect=BrokenPipeError("pipe closed")),
        ):
            code = main(["--data-file", str(self.data_path), "add", "Persist once"])
        self.assertEqual(code, 3)
        self.assertIn("Changes were saved", stderr.getvalue())
        records = json.loads(self.data_path.read_bytes())["tasks"]
        self.assertEqual([task["title"] for task in records], ["Persist once"])

    def test_broken_read_only_output_is_an_operation_failure(self) -> None:
        stderr = StringIO()
        with (
            redirect_stdout(StringIO()) as stdout,
            redirect_stderr(stderr),
            patch.object(stdout, "write", side_effect=BrokenPipeError("pipe closed")),
        ):
            code = main(["--data-file", str(self.data_path), "list"])
        self.assertEqual(code, 1)
        self.assertIn("Cannot write", stderr.getvalue())
        self.assertFalse(self.data_path.exists())

    def test_cleanup_failure_reports_both_errors_and_preserves_data(self) -> None:
        self.assertEqual(self.run_process("add", "Original").returncode, 0)
        original = self.data_path.read_bytes()
        with (
            redirect_stdout(StringIO()) as stdout,
            redirect_stderr(StringIO()) as stderr,
            patch("storage.os.replace", side_effect=PermissionError("replace denied")),
            patch("storage.Path.unlink", side_effect=PermissionError("unlink denied")),
        ):
            code = main(["--data-file", str(self.data_path), "add", "New"])
        self.assertEqual((code, stdout.getvalue()), (1, ""))
        self.assertIn("Cannot save", stderr.getvalue())
        self.assertIn("replace denied", stderr.getvalue())
        self.assertIn("Cannot remove temporary file", stderr.getvalue())
        self.assertIn("unlink denied", stderr.getvalue())
        self.assertEqual(self.data_path.read_bytes(), original)
        self.assertEqual(len(list(self.data_path.parent.glob(".tasks.json.*.tmp"))), 1)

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

    def test_process_propagates_exit_codes_and_persists_tasks(self) -> None:
        added = self.run_process("add", "Learn Python")
        self.assertEqual(added.returncode, 0)
        task_id = str(UUID(added.stdout.removeprefix("Added: ").split(" | ")[0]))
        pending = f"{task_id} | Learn Python | Pending\n"
        completed = f"{task_id} | Learn Python | Completed\n"
        self.assertEqual(added.stdout, "Added: " + pending)
        self.assertEqual(self.run_process("list").stdout, pending)
        self.assertEqual(self.run_process("complete", task_id).stdout, "Completed: " + completed)
        self.assertEqual(self.run_process("list").stdout, completed)
        self.assertEqual(self.run_process("delete", task_id).stdout, "Deleted: " + completed)
        self.assertEqual(self.run_process("list").stdout, "No tasks found.\n")

        missing = self.run_process("delete", str(UUID(int=0)))
        self.assertEqual(missing.returncode, 1)
        self.assertIn("was not found", missing.stderr)

        invalid = self.run_process("complete", "bad-id")
        self.assertEqual(invalid.returncode, 2)
        self.assertIn("UUID", invalid.stderr)

    def test_help_does_not_create_data_or_lock_files(self) -> None:
        for command in ("help", "--help"):
            with self.subTest(command=command):
                self.assertEqual(self.run_process(command).returncode, 0)
                self.assertEqual(list(self.data_path.parent.iterdir()), [])

    def test_corrupt_file_is_not_replaced(self) -> None:
        original = b'{"version": 1, "tasks":'
        self.data_path.write_bytes(original)
        result = self.run_process("add", "New task")
        self.assertEqual((result.returncode, result.stdout), (1, ""))
        self.assertIn("Invalid JSON", result.stderr)
        self.assertEqual(self.data_path.read_bytes(), original)

    def test_failed_save_is_reported_without_success_for_all_mutations(self) -> None:
        added = self.run_process("add", "Original task")
        self.assertEqual(added.returncode, 0)
        task_id = added.stdout.removeprefix("Added: ").split(" | ")[0]
        original = self.data_path.read_bytes()
        expected = added.stdout.removeprefix("Added: ")

        for args in (("add", "Another task"), ("complete", task_id), ("delete", task_id)):
            with self.subTest(args=args):
                stdout, stderr = StringIO(), StringIO()
                write = stderr.write

                def verify_unlocked(text: str) -> int:
                    observed = self.run_process("list")
                    self.assertEqual((observed.returncode, observed.stdout), (0, expected), observed.stderr)
                    return write(text)

                with (
                    patch("storage.os.replace", side_effect=PermissionError("denied\x1b\n")),
                    patch.object(stderr, "write", side_effect=verify_unlocked),
                    redirect_stdout(stdout),
                    redirect_stderr(stderr),
                ):
                    code = main(["--data-file", str(self.data_path), *args])
                self.assertEqual((code, stdout.getvalue()), (1, ""))
                self.assertIn(r"denied\x1b\n", stderr.getvalue())
                self.assertNotIn("\x1b", stderr.getvalue())
                self.assertEqual(len(stderr.getvalue().splitlines()), 1)
                self.assertEqual(self.data_path.read_bytes(), original)

    def test_storage_error_escapes_control_characters_in_paths(self) -> None:
        stdout, stderr = StringIO(), StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = main(["--data-file", str(self.data_path / "bad\x1b\n.json"), "list"])
        self.assertEqual((code, stdout.getvalue()), (1, ""))
        self.assertIn(r"bad\x1b\n.json", stderr.getvalue())
        self.assertNotIn("\x1b", stderr.getvalue())
        self.assertEqual(len(stderr.getvalue().splitlines()), 1)

    def run_process(
        self, *args: str, env: dict[str, str] | None = None
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-B", "main.py", "--data-file", str(self.data_path), *args],
            cwd=PROJECT_DIR,
            capture_output=True,
            text=True,
            env=env,
            timeout=10,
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

    def test_help_command_and_flag_describe_commands_and_storage(self) -> None:
        for argument in ("help", "--help"):
            with self.subTest(argument=argument):
                code, stdout, stderr = self.invoke(argument)
                self.assertEqual((code, stderr), (0, ""))
                self.assertIn("{add,list,complete,delete,help}", stdout)
                self.assertIn("--data-file", stdout)
                self.assertIn("tasks.json", stdout)

    def test_injected_manager_does_not_access_storage(self) -> None:
        with patch("main.JsonTaskStorage") as storage:
            self.assertEqual(self.invoke("list"), (0, "No tasks found.\n", ""))
            code, stdout, stderr = self.invoke("--data-file", "unused.json", "list")
        storage.assert_not_called()
        self.assertEqual((code, stdout), (2, ""))
        self.assertIn("injected manager", stderr)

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
        *usage, error = stderr.splitlines()
        self.assertTrue(usage[0].startswith("usage:"))
        self.assertIn(r"unrecognized arguments: extra\x1b\n\r\t\x08\x7f\x9b", error)

    def test_bidirectional_controls_are_escaped_in_output_and_errors(self) -> None:
        title = "مهمة \u061c\u200e\u200f\u202e\u2067\u2069 Python"
        escaped = r"مهمة \u061c\u200e\u200f\u202e\u2067\u2069 Python"
        code, stdout, stderr = self.invoke("add", title)
        self.assertEqual((code, stderr), (0, ""))
        self.assertIn(escaped, stdout)
        self.assertEqual(self.manager.list_tasks()[0].title, title)
        code, stdout, stderr = self.invoke("list", title)
        self.assertEqual((code, stdout), (2, ""))
        self.assertIn(escaped, stderr)
