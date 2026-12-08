import subprocess
import sys
from pathlib import Path
from unittest import TestCase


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

    def test_running_main_prints_example(self) -> None:
        result = subprocess.run(
            [sys.executable, "-B", "main.py"],
            cwd=PROJECT_DIR,
            capture_output=True,
            text=True,
            check=True,
        )

        self.assertEqual(
            result.stdout.splitlines(),
            ["Learn Python - Completed", "Build AI Project - Pending"],
        )
