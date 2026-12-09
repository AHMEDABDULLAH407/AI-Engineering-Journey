import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from storage import JsonTaskStorage, StorageError
from task import Task


PROJECT_DIR = Path(__file__).resolve().parents[1]


class JsonTaskStorageTests(TestCase):
    def setUp(self) -> None:
        self.directory = Path(self.enterContext(TemporaryDirectory()))
        self.storage = JsonTaskStorage(self.directory / "tasks.json")

    def test_reserved_data_names_are_rejected_before_creating_files(self) -> None:
        names = ["tasks.json.lock", ".tasks.json.token.tmp"]
        if os.name == "nt":
            names += ["TASKS.JSON.LOCK", ".TASKS.JSON.TOKEN.TMP", "tasks.json.lock."]
        for name in names:
            with self.subTest(name=name):
                with self.assertRaisesRegex(StorageError, "reserved"):
                    JsonTaskStorage(self.directory / name)
                self.assertEqual(list(self.directory.iterdir()), [])

    def test_resolved_data_name_cannot_be_a_lock_name(self) -> None:
        with patch.object(Path, "resolve", return_value=self.storage.lock_path):
            with self.assertRaisesRegex(StorageError, "reserved"):
                JsonTaskStorage(self.directory / "alias.json")
        self.assertEqual(list(self.directory.iterdir()), [])

    def test_invalid_tasks_are_rejected_before_opening_a_temporary_file(self) -> None:
        task = Task("Original")
        with self.storage.locked():
            self.storage.save((task,))
            original = self.storage.path.read_bytes()
            for tasks, message in (
                ((task, task), "Duplicate task ID"),
                ((object(),), "Task instance"),
                ((Task("invalid\ud800"),), "surrogates"),
            ):
                with self.subTest(message=message):
                    with patch("storage.NamedTemporaryFile") as temporary:
                        with self.assertRaisesRegex(StorageError, message):
                            self.storage.save(iter(tasks))
                    temporary.assert_not_called()
                    self.assertEqual(self.storage.path.read_bytes(), original)
            self.assertEqual(self.storage.load()[0].id, task.id)

    def test_round_trip_preserves_identity_title_state_and_order(self) -> None:
        first = Task("مهمة عربية")
        second = Task("Learn Python")
        second.complete()
        with self.storage.locked():
            self.assertEqual(self.storage.load(), ())
            self.storage.save((first, second))
            loaded = self.storage.load()
        self.assertEqual(
            [(task.id, task.title, task.completed) for task in loaded],
            [(first.id, first.title, False), (second.id, second.title, True)],
        )
        self.assertIn(first.title, self.storage.path.read_text(encoding="utf-8"))

    def test_missing_file_returns_empty_and_does_not_create_data(self) -> None:
        with self.storage.locked():
            self.assertEqual(self.storage.load(), ())
            self.assertFalse(self.storage.path.exists())
        self.assertTrue(self.storage.lock_path.is_file())

    def test_invalid_documents_are_rejected_and_preserved(self) -> None:
        task = {"id": str(Task("Example").id), "title": "Example", "completed": False}
        documents = (
            ([], "Expected a JSON object"),
            ({"version": True, "tasks": []}, "integer"),
            ({"version": 1.0, "tasks": []}, "integer"),
            ({"version": "1", "tasks": []}, "integer"),
            ({"version": 2, "tasks": []}, "Unsupported version"),
            ({"version": 1, "tasks": {}}, "must be a list"),
            ({"version": 1, "tasks": [{}]}, "must contain"),
            ({"version": 1, "tasks": [dict(task, id=123)]}, "must be a string"),
            ({"version": 1, "tasks": [dict(task, id="invalid")]}, "Task 1"),
            ({"version": 1, "tasks": [dict(task, title=" \t")]}, "cannot be empty"),
            ({"version": 1, "tasks": [dict(task, title=42)]}, "must be a string"),
            ({"version": 1, "tasks": [dict(task, title=" padded ")]}, "normalized"),
            ({"version": 1, "tasks": [dict(task, completed=1)]}, "must be a boolean"),
            ({"version": 1, "tasks": [dict(task, completed="false")]}, "must be a boolean"),
            (
                {"version": 1, "tasks": [task, dict(task, id=task["id"].upper())]},
                "Duplicate task ID",
            ),
        )
        for document, message in documents:
            with self.subTest(document=document):
                original = json.dumps(document).encode("utf-8")
                self.storage.path.write_bytes(original)
                with self.storage.locked(), self.assertRaisesRegex(StorageError, message):
                    self.storage.load()
                self.assertEqual(self.storage.path.read_bytes(), original)

    def test_rejects_broken_json_invalid_utf8_and_duplicate_fields(self) -> None:
        for original in (b"", b"{", b"\xff", b'{"version":1,"version":1,"tasks":[]}'):
            with self.subTest(original=original):
                self.storage.path.write_bytes(original)
                with self.assertRaisesRegex(StorageError, "Invalid JSON"):
                    self.storage.load()
                self.assertEqual(self.storage.path.read_bytes(), original)

    def test_read_error_is_reported_and_releases_lock(self) -> None:
        with self.assertRaisesRegex(StorageError, "Cannot read"), self.storage.locked():
            with patch("storage.json.load", side_effect=PermissionError("denied")):
                self.storage.path.write_text("{}", encoding="utf-8")
                self.storage.load()
        with self.storage.locked():
            self.assertTrue(self.storage.lock_path.exists())

    def test_failed_write_or_replace_preserves_file_and_cleans_temp_file(self) -> None:
        with self.storage.locked():
            self.storage.save((Task("Original task"),))
        original = self.storage.path.read_bytes()
        for operation in ("storage.json.dump", "storage.os.fsync", "storage.os.replace"):
            with self.subTest(operation=operation):
                with self.assertRaisesRegex(StorageError, "Cannot save"), self.storage.locked():
                    self.storage.load()
                    with patch(operation, side_effect=PermissionError("denied")):
                        self.storage.save((Task("Updated task"),))
                self.assertEqual(self.storage.path.read_bytes(), original)
                self.assertEqual(list(self.directory.glob(".tasks.json.*.tmp")), [])

    def test_independent_process_cannot_write_with_lock_held_then_can_retry(self) -> None:
        alias_dir = self.directory / "alias"
        alias_dir.mkdir()
        alias = alias_dir / ".." / self.storage.path.name
        self.assertEqual(JsonTaskStorage(alias).lock_path, self.storage.lock_path)
        args = [
            sys.executable, "-B", "main.py", "--data-file", str(alias), "add", "Retry task"
        ]
        with self.assertRaisesRegex(RuntimeError, "abort"), self.storage.locked():
            blocked = subprocess.run(
                args, cwd=PROJECT_DIR, capture_output=True, text=True, timeout=10
            )
            self.assertEqual((blocked.returncode, blocked.stdout), (1, ""))
            self.assertIn("Data file is busy", blocked.stderr)
            self.assertFalse(self.storage.path.exists())
            raise RuntimeError("abort")
        retried = subprocess.run(
            args, cwd=PROJECT_DIR, capture_output=True, text=True, timeout=10
        )
        self.assertEqual((retried.returncode, retried.stderr), (0, ""))
        self.assertIn("Retry task | Pending", retried.stdout)
        self.assertTrue(self.storage.lock_path.is_file())
