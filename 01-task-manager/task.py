from uuid import UUID, uuid4


class Task:
    def __init__(self, title: str) -> None:
        if not isinstance(title, str):
            raise TypeError("Task title must be a string.")

        normalized_title = title.strip()
        if not normalized_title:
            raise ValueError("Task title cannot be empty.")

        self._id = uuid4()
        self._title = normalized_title
        self._completed = False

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
