from uuid import UUID, uuid4


class Task:
    def __init__(self, title: str) -> None:
        self._title = self._normalize_title(title)
        self._id = uuid4()
        self._completed = False

    @classmethod
    def restore(cls, *, task_id: UUID, title: str, completed: bool) -> "Task":
        """Rebuild a saved task with its original identity and state."""
        if not isinstance(task_id, UUID):
            raise TypeError("Task ID must be a UUID.")
        if type(completed) is not bool:
            raise TypeError("Task completion must be a boolean.")
        task = cls.__new__(cls)
        task._title = cls._normalize_title(title)
        task._id = task_id
        task._completed = completed
        return task

    @staticmethod
    def _normalize_title(title: str) -> str:
        if not isinstance(title, str):
            raise TypeError("Task title must be a string.")

        normalized_title = title.strip()
        if not normalized_title:
            raise ValueError("Task title cannot be empty.")

        return normalized_title

    @property
    def id(self) -> UUID:
        return self._id

    @property
    def title(self) -> str:
        return self._title

    @property
    def completed(self) -> bool:
        return self._completed

    def complete(self) -> None:
        self._completed = True
