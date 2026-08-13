"""Failure contract for the owner-only release preflight."""

import os
import subprocess
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class TestReleasePreflight(unittest.TestCase):
    def test_failed_suite_names_recovery_without_leaking_raw_shell_error(self):
        env = os.environ.copy()
        env["PREFLIGHT_TEST_RUNNER"] = "/missing/preflight-test-runner"

        result = subprocess.run(
            ["sh", "scripts/publish.sh"],
            cwd=ROOT,
            env=env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )

        self.assertEqual(result.returncode, 1)
        self.assertIn("offline test suite did not pass", result.stderr)
        self.assertIn("Next:", result.stderr)
        self.assertIn("run sh /missing/preflight-test-runner directly", result.stderr)
        self.assertNotIn("not found", result.stderr)


if __name__ == "__main__":
    unittest.main()
