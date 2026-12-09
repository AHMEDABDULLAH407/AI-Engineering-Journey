from collections.abc import Iterable
from uuid import UUID

from task import Task


class TaskManager:
    """Manage tasks in memory, indexed by their UUIDs.

    Returned tasks are live objects. Calling Task.complete() on a task
    still in the collection updates the state observed by this manager.
    """

    def __init__(self, tasks: Iterable[Task] = ()) -> None:
        """Index initial tasks in order. Raise ValueError for duplicate IDs."""
        self._tasks: dict[UUID, Task] = {}
        for task in tasks:
            if task.id in self._tasks:
                raise ValueError(f"Duplicate task ID: {task.id}.")
            self._tasks[task.id] = task

    def add_task(self, title: str) -> Task:
        """Create and return the live task stored in the collection.

        Raise TypeError for a non-string title or ValueError for a blank title.
        """
        task = Task(title)
        self._tasks[task.id] = task
        return task

    def list_tasks(self) -> tuple[Task, ...]:
        """Return an insertion-ordered snapshot of membership.

        The tuple contains live tasks and reflects later changes to their state.
        """
        return tuple(self._tasks.values())

    def get_task(self, task_id: UUID) -> Task:
        """Return the live task stored for this UUID.

        Raise TypeError for a non-UUID or KeyError if missing.
        """
        if not isinstance(task_id, UUID):
            raise TypeError("Task ID must be a UUID.")
        return self._tasks[task_id]

    def complete_task(self, task_id: UUID) -> Task:
        """Complete and return the same live task stored in the collection.

        Raise TypeError for a non-UUID or KeyError if missing.
        """
        task = self.get_task(task_id)
        task.complete()
        return task

    def delete_task(self, task_id: UUID) -> Task:
        """Return the original task object after removing it from the collection.

        Raise TypeError for a non-UUID or KeyError if missing.
        """
        task = self.get_task(task_id)
        del self._tasks[task_id]
        return task
