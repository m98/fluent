"""Tests for .claude/hooks/run-python.sh, the launcher every hook goes through.

Each test builds a PATH holding only fake interpreters, so the launcher's
choice is fully controlled: e.g. a broken ``python3`` like the Windows Store
stub next to a working ``python``.
"""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _helpers import LAUNCHER, REPO_ROOT, find_bash, make_fake, real_python_shim  # noqa: E402

BASH = find_bash()
NOT_FOUND = (
    "[Fluent] Python 3.8+ not found. Install it from "
    "https://www.python.org/downloads/ (tried: python3, python, py -3)."
)


@unittest.skipUnless(BASH, "bash (Git Bash on Windows) not available")
class RunPythonTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.bin = self.tmp / "bin"
        self.bin.mkdir()

    def tearDown(self):
        self._tmp.cleanup()

    def script(self, code):
        """Write ``code`` to a file and return its path as launcher input.

        Python code is never passed with ``-c`` here: on Windows the argv that
        subprocess hands to bash.exe is re-parsed by the Cygwin runtime, which
        strips quotes inside it. A forward-slash file path survives as is.
        """
        path = self.tmp / ("s%d.py" % len(list(self.tmp.glob("s*.py"))))
        path.write_text(code + "\n", encoding="utf-8")
        return path.as_posix()

    def run_launcher(self, args, stdin=None):
        env = dict(os.environ, PATH=str(self.bin))
        env.pop("PYTHONUTF8", None)
        return subprocess.run(
            [BASH, str(LAUNCHER), *args],
            input=stdin if stdin is not None else "",
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=env,
            timeout=60,
        )

    def test_uses_python3_when_it_works(self):
        real_python_shim(self.bin, "python3")
        make_fake(self.bin, "python", "exit 42")
        p = self.run_launcher([self.script("print('ok')")])
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stdout.strip(), "ok")

    def test_skips_broken_python3(self):
        make_fake(self.bin, "python3", "echo 'Python was not found'; exit 9009")
        real_python_shim(self.bin, "python")
        p = self.run_launcher([self.script("print('ok')")])
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stdout.strip(), "ok")

    def test_falls_back_to_py_launcher(self):
        real_python_shim(self.bin, "py", drop_first="-3")
        p = self.run_launcher([self.script("print('ok')")])
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stdout.strip(), "ok")

    def test_no_python_exits_127_with_message(self):
        p = self.run_launcher([self.script("pass")])
        self.assertEqual(p.returncode, 127)
        self.assertEqual(p.stderr.strip(), NOT_FOUND)

    def test_passes_stdin_args_and_exit_code(self):
        real_python_shim(self.bin, "python")
        code = (
            "import sys; print(sys.argv[1]); "
            "sys.exit(3 if sys.stdin.read() == 'héllo' else 0)"
        )
        p = self.run_launcher([self.script(code), "a b"], stdin="héllo")
        self.assertEqual(p.returncode, 3, p.stderr)
        self.assertEqual(p.stdout.strip(), "a b")

    def test_utf8_mode_enabled(self):
        real_python_shim(self.bin, "python")
        p = self.run_launcher([self.script("import sys; print(sys.flags.utf8_mode)")])
        self.assertEqual(p.stdout.strip(), "1", p.stderr)

    def test_script_path_with_spaces(self):
        real_python_shim(self.bin, "python")
        script_dir = self.tmp / "dir with spaces"
        script_dir.mkdir()
        script = script_dir / "s.py"
        script.write_text("import sys; print(sys.argv[1:])\n", encoding="utf-8")
        p = self.run_launcher([script.as_posix(), "x y"])
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stdout.strip(), "['x y']")


class ShellScriptLineEndingTests(unittest.TestCase):
    def test_shell_scripts_are_lf(self):
        scripts = [p for p in REPO_ROOT.rglob("*.sh") if ".git" not in p.parts]
        self.assertTrue(scripts)
        for sh in scripts:
            self.assertNotIn(b"\r\n", sh.read_bytes(), str(sh))


if __name__ == "__main__":
    unittest.main()
