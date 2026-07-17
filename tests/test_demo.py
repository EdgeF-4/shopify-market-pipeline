"""The public demo command succeeds offline and tells the intended story."""
from __future__ import annotations

import os
import subprocess
import unittest

from tests._helpers import REPO_ROOT


class TestDemo(unittest.TestCase):
    def test_demo_script_walks_through_pipeline_and_replay(self):
        result = subprocess.run(
            [os.path.join(REPO_ROOT, "demo.sh")],
            cwd=REPO_ROOT,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=20,
            check=False,
        )

        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("[1/4] Capture raw records", result.stdout)
        self.assertIn("[3/4] Produce dashboard-ready commercial metrics", result.stdout)
        self.assertIn("TOTAL        2      3       116.88         36.20  3.23", result.stdout)
        self.assertIn("row counts unchanged: yes", result.stdout)
        self.assertIn("new translations:     0", result.stdout)
        self.assertIn("No credentials, containers, or network calls", result.stdout)


if __name__ == "__main__":
    unittest.main()
