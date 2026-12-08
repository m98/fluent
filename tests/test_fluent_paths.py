#!/usr/bin/env python3
"""Tests for the results-directory resolver in .claude/hooks/fluent_paths.py."""
import importlib.util
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HOOKS = Path(__file__).resolve().parent.parent / ".claude" / "hooks"


def load_paths():
    spec = importlib.util.spec_from_file_location("fluent_paths", HOOKS / "fluent_paths.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class ResultsDirTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="fluent-paths-")).resolve()
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, ignore_errors=True))

    def _env(self, **extra):
        env = {k: v for k, v in os.environ.items()
               if k not in ("FLUENT_DATA_DIR", "FLUENT_RESULTS_DIR", "CLAUDE_PROJECT_DIR")}
        env.update(extra)
        return mock.patch.dict(os.environ, env, clear=True)

    def test_env_override_wins(self):
        with self._env(FLUENT_RESULTS_DIR=str(self.tmp / "r"), FLUENT_DATA_DIR=str(self.tmp / "d")):
            self.assertEqual(load_paths().results_dir(), self.tmp / "r")

    def test_defaults_next_to_data_dir(self):
        with self._env(FLUENT_DATA_DIR=str(self.tmp / "learners" / "dutch" / "data")):
            self.assertEqual(load_paths().results_dir(),
                             self.tmp / "learners" / "dutch" / "results")

    def test_plugin_fallback_nests_under_data_dir(self):
        with self._env(HOME=str(self.tmp), USERPROFILE=str(self.tmp)):
            paths = load_paths()
            self.assertEqual(paths.data_dir(), self.tmp / ".claude" / "fluent-data")
            self.assertEqual(paths.results_dir(),
                             self.tmp / ".claude" / "fluent-data" / "results")

    def test_ensure_creates_directory(self):
        with self._env(FLUENT_RESULTS_DIR=str(self.tmp / "made" / "r")):
            d = load_paths().ensure_results_dir()
            self.assertTrue(d.is_dir())


if __name__ == "__main__":
    unittest.main()
