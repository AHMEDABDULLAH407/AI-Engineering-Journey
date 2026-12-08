from task import Task


def main() -> None:
    task1 = Task("Learn Python")
    task2 = Task("Build AI Project")

    task1.complete()

    for task in (task1, task2):
        status = "Completed" if task.completed else "Pending"
        print(f"{task.title} - {status}")


if __name__ == "__main__":
    main()
