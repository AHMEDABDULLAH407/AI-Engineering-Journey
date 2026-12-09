from unittest import TestCase
from uuid import uuid4

from task_manager import TaskManager


class TaskManagerTests(TestCase):
    def setUp(self) -> None:
        self.manager = TaskManager()

    def test_new_manager_is_empty(self) -> None:
        self.assertEqual(self.manager.list_tasks(), ())

    def test_initial_tasks_keep_order_and_duplicate_ids_are_rejected(self) -> None:
        first = self.manager.add_task("Learn Python")
        second = self.manager.add_task("Build AI Project")

        self.assertEqual(TaskManager((second, first)).list_tasks(), (second, first))
        with self.assertRaisesRegex(ValueError, "Duplicate task ID"):
            TaskManager((first, second, first))

    def test_add_task_returns_pending_task_available_by_id(self) -> None:
        task = self.manager.add_task("  Learn Python  ")

        self.assertEqual(task.title, "Learn Python")
        self.assertFalse(task.completed)
        self.assertIs(self.manager.get_task(task.id), task)

    def test_invalid_title_leaves_existing_tasks_unchanged(self) -> None:
        existing = self.manager.add_task("Learn Python")
        for title, error in (("", ValueError), (" \t", ValueError), (None, TypeError)):
            with self.subTest(title=title):
                with self.assertRaises(error):
                    self.manager.add_task(title)
                self.assertEqual(self.manager.list_tasks(), (existing,))

    def test_duplicate_titles_are_listed_in_insertion_order(self) -> None:
        first = self.manager.add_task("Learn Python")
        second = self.manager.add_task("Learn Python")

        self.assertNotEqual(first.id, second.id)
        self.assertEqual(self.manager.list_tasks(), (first, second))

    def test_list_tasks_returns_read_only_membership_snapshot(self) -> None:
        first = self.manager.add_task("Learn Python")
        snapshot = self.manager.list_tasks()
        second = self.manager.add_task("Build AI Project")

        self.assertIsInstance(snapshot, tuple)
        self.assertEqual(snapshot, (first,))
        self.assertEqual(self.manager.list_tasks(), (first, second))

    def test_complete_task_targets_only_the_matching_id_and_can_repeat(self) -> None:
        first = self.manager.add_task("Learn Python")
        second = self.manager.add_task("Learn Python")
        task_id = first.id

        self.assertIs(self.manager.complete_task(task_id), first)
        self.assertIs(self.manager.complete_task(task_id), first)
        self.assertTrue(first.completed)
        self.assertEqual(first.id, task_id)
        self.assertFalse(second.completed)

    def test_delete_task_removes_only_the_matching_id(self) -> None:
        first = self.manager.add_task("Learn Python")
        second = self.manager.add_task("Learn Python")

        self.assertIs(self.manager.delete_task(first.id), first)
        self.assertEqual(self.manager.list_tasks(), (second,))
        with self.assertRaises(KeyError):
            self.manager.get_task(first.id)
        with self.assertRaises(KeyError):
            self.manager.delete_task(first.id)

    def test_missing_id_raises_consistent_key_error(self) -> None:
        existing = self.manager.add_task("Learn Python")
        missing_id = uuid4()

        for operation in (
            self.manager.get_task,
            self.manager.complete_task,
            self.manager.delete_task,
        ):
            with self.subTest(operation=operation.__name__):
                with self.assertRaises(KeyError) as error:
                    operation(missing_id)
                self.assertEqual(error.exception.args, (missing_id,))

        self.assertEqual(self.manager.list_tasks(), (existing,))
        self.assertFalse(existing.completed)

    def test_non_uuid_id_raises_consistent_type_error(self) -> None:
        task = self.manager.add_task("Learn Python")

        for operation in (
            self.manager.get_task,
            self.manager.complete_task,
            self.manager.delete_task,
        ):
            with self.subTest(operation=operation.__name__):
                with self.assertRaisesRegex(TypeError, "Task ID must be a UUID"):
                    operation(str(task.id))

        self.assertEqual(self.manager.list_tasks(), (task,))
        self.assertFalse(task.completed)
