from unittest import TestCase
from uuid import UUID

from task import Task


class TaskTests(TestCase):
    def test_restore_preserves_saved_identity_and_completion(self) -> None:
        original = Task("Learn Python")
        restored = Task.restore(task_id=original.id, title=original.title, completed=True)

        self.assertEqual(restored.id, original.id)
        self.assertEqual(restored.title, original.title)
        self.assertTrue(restored.completed)

    def test_new_task_is_pending(self) -> None:
        task = Task("Learn Python")

        self.assertEqual(task.title, "Learn Python")
        self.assertFalse(task.completed)

    def test_title_trims_surrounding_whitespace(self) -> None:
        task = Task(" \tLearn  Python\n")

        self.assertEqual(task.title, "Learn  Python")

    def test_blank_title_is_rejected(self) -> None:
        for title in ("", " \t\n"):
            with self.subTest(title=title):
                with self.assertRaises(ValueError):
                    Task(title)

    def test_non_string_title_is_rejected(self) -> None:
        for title in (None, b"Learn Python", 42):
            with self.subTest(title=title):
                with self.assertRaises(TypeError):
                    Task(title)

    def test_title_is_read_only(self) -> None:
        task = Task("Learn Python")

        with self.assertRaises(AttributeError):
            setattr(task, "title", " ")

        self.assertEqual(task.title, "Learn Python")

    def test_completed_is_read_only(self) -> None:
        task = Task("Learn Python")

        with self.assertRaises(AttributeError):
            setattr(task, "completed", True)

        self.assertFalse(task.completed)
        task.complete()
        self.assertTrue(task.completed)

    def test_tasks_with_the_same_title_have_distinct_uuids(self) -> None:
        first = Task("Learn Python")
        second = Task("Learn Python")

        self.assertIsInstance(first.id, UUID)
        self.assertEqual(first.id.version, 4)
        self.assertNotEqual(first.id, second.id)

    def test_id_is_read_only(self) -> None:
        task = Task("Learn Python")
        original_id = task.id

        with self.assertRaises(AttributeError):
            setattr(task, "id", Task("Another task").id)

        self.assertEqual(task.id, original_id)

    def test_complete_preserves_id_and_can_be_called_twice(self) -> None:
        task = Task("Learn Python")
        original_id = task.id

        task.complete()
        self.assertTrue(task.completed)

        task.complete()
        self.assertTrue(task.completed)
        self.assertEqual(task.id, original_id)
