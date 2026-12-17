"""Tests for direct execution of the ingestion CLI."""

import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "scripts" / "epidemic_radar_ingest.py"


class TestIngestionCLI(unittest.TestCase):
    def test_help_runs_from_repository_root(self):
        result = subprocess.run(
            [sys.executable, str(CLI), "--help"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--source-id", result.stdout)
        self.assertIn("--write", result.stdout)
        self.assertIn("--allow-partial", result.stdout)


if __name__ == "__main__":
    unittest.main()
