import errno
import json
import os
import sys
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import BinaryIO
from uuid import UUID

from task import Task

if os.name == "nt":
    import msvcrt
else:
    import fcntl


DEFAULT_DATA_PATH = Path(__file__).resolve().with_name("tasks.json")
SCHEMA_VERSION = 1
LOCK_SUFFIX = ".lock"
TEMP_SUFFIX = ".tmp"


class StorageError(Exception):
    """A task file could not be accessed, validated, or saved."""


class JsonTaskStorage:
    """Store a task collection as UTF-8 JSON."""

    def __init__(self, path: Path = DEFAULT_DATA_PATH) -> None:
        self._validate_data_name(path)
        try:
            resolved = path.resolve()
        except (OSError, RuntimeError, ValueError) as error:
            raise StorageError(f"Cannot resolve data path {path}: {error}") from error
        self._validate_data_name(resolved)
        if not resolved.name:
            raise StorageError(f"Data path must name a file: {path}.")
        self.path = resolved
        self.lock_path = resolved.with_name(f"{resolved.name}{LOCK_SUFFIX}")

    @staticmethod
    def _validate_data_name(path: Path) -> None:
        name = path.name
        if os.name == "nt":
            name = os.path.normcase(name).rstrip(" .")
        if name.endswith(LOCK_SUFFIX) or (
            name.startswith(".") and name.endswith(TEMP_SUFFIX) and name.count(".") >= 3
        ):
            raise StorageError(f"Data path uses a reserved storage filename: {path}.")
        if os.name == "nt" and (
            path.name.endswith((" ", ".")) or ":" in path.name
        ):
            raise StorageError(f"Invalid Windows data filename: {path}.")

    @contextmanager
    def locked(self) -> Iterator[None]:
        """Hold the OS lock across a command's load and save."""
        try:
            lock_file = self.lock_path.open("a+b")
        except OSError as error:
            raise StorageError(f"Cannot open lock {self.lock_path}: {error}") from error

        with lock_file:
            try:
                self._acquire_lock(lock_file)
            except OSError as error:
                if error.errno in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                    raise StorageError(f"Data file is busy: {self.path}. Try again.") from error
                raise StorageError(f"Cannot lock {self.lock_path}: {error}") from error
            yield

    @staticmethod
    def _acquire_lock(lock_file: BinaryIO) -> None:
        if os.name == "nt":
            lock_file.seek(0)
            msvcrt.locking(lock_file.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)

    def load(self) -> tuple[Task, ...]:
        """Read and validate the entire document before returning any tasks."""
        try:
            with self.path.open(encoding="utf-8") as data_file:
                document = json.load(data_file, object_pairs_hook=self._unique_object)
        except FileNotFoundError:
            return ()
        except OSError as error:
            raise StorageError(f"Cannot read {self.path}: {error}") from error
        except (ValueError, RecursionError) as error:
            raise StorageError(f"Invalid JSON in {self.path}: {error}") from error

        try:
            return self._deserialize(document)
        except (TypeError, ValueError) as error:
            raise StorageError(f"Invalid task data in {self.path}: {error}") from error

    @staticmethod
    def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
        result: dict[str, object] = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"Duplicate JSON field: {key!r}.")
            result[key] = value
        return result

    @staticmethod
    def _deserialize(document: object) -> tuple[Task, ...]:
        if not isinstance(document, dict) or document.keys() != {"version", "tasks"}:
            raise ValueError("Expected a JSON object with version and tasks.")
        version = document.get("version")
        if type(version) is not int:
            raise ValueError("Version must be an integer.")
        if version != SCHEMA_VERSION:
            raise ValueError(f"Unsupported version: {version}.")
        records = document.get("tasks")
        if not isinstance(records, list):
            raise ValueError("Tasks must be a list.")

        tasks: dict[UUID, Task] = {}
        for index, record in enumerate(records, start=1):
            if not isinstance(record, dict) or record.keys() != {"id", "title", "completed"}:
                raise ValueError(f"Task {index} must contain id, title, and completed.")
            try:
                if not isinstance(record["id"], str):
                    raise TypeError("Task ID must be a string.")
                task = Task.restore(
                    task_id=UUID(record["id"]),
                    title=record["title"],
                    completed=record["completed"],
                )
                str.encode(record["title"], "utf-8")
                if task.title != record["title"]:
                    raise ValueError("Task title must be normalized.")
            except (TypeError, ValueError) as error:
                raise ValueError(f"Task {index}: {error}") from error
            if task.id in tasks:
                raise ValueError(f"Duplicate task ID: {task.id}.")
            tasks[task.id] = task
        return tuple(tasks.values())

    def save(self, tasks: Iterable[Task]) -> None:
        """Atomically replace the file after a successful load and update under the lock."""
        try:
            records = []
            for task in tasks:
                if not isinstance(task, Task):
                    raise TypeError("Each item must be a Task instance.")
                task_id = task.id
                if not isinstance(task_id, UUID):
                    raise TypeError("Task ID must be a UUID.")
                title = task.title
                if not isinstance(title, str):
                    raise TypeError("Task title must be a string.")
                records.append({
                    "id": UUID.__str__(task_id),
                    "title": str.__str__(title),
                    "completed": task.completed,
                })
            document = {"version": SCHEMA_VERSION, "tasks": records}
            self._deserialize(document)
        except (TypeError, ValueError) as error:
            raise StorageError(f"Cannot save {self.path}: {error}") from error

        temp_path = None
        try:
            with NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self.path.parent,
                prefix=f".{self.path.name}.",
                suffix=TEMP_SUFFIX,
                delete=False,
            ) as temp_file:
                temp_path = Path(temp_file.name)
                json.dump(document, temp_file, ensure_ascii=False, indent=2)
                temp_file.write("\n")
                temp_file.flush()
                os.fsync(temp_file.fileno())
            os.replace(temp_path, self.path)
            temp_path = None
        except (OSError, UnicodeError) as error:
            raise StorageError(f"Cannot save {self.path}: {error}") from error
        finally:
            if temp_path is not None:
                save_error = sys.exception()
                try:
                    temp_path.unlink(missing_ok=True)
                except OSError as error:
                    message = f"Cannot remove temporary file {temp_path}: {error}"
                    if save_error is None:
                        raise StorageError(message) from error
                    save_error.add_note(message)
