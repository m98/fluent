"""Every hook and documented script call must go through run-python.sh.

Calling ``python3`` (or a ``.py`` file through its shebang) fails on Windows,
where Python is usually installed as ``python`` / ``py`` only.
"""

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _helpers import REPO_ROOT, find_bash, make_fake, real_python_shim  # noqa: E402

SETTINGS = REPO_ROOT / ".claude" / "settings.json"
PLUGIN_HOOKS = REPO_ROOT / ".claude" / "hooks" / "hooks.json"
BARE_PYTHON3 = re.compile(r"(^|[\s(\"])python3 ")


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def iter_commands():
    for path in (SETTINGS, PLUGIN_HOOKS):
        for groups in load(path)["hooks"].values():
            for group in groups:
                for hook in group["hooks"]:
                    yield path.name, hook["command"]


class HookConfigTests(unittest.TestCase):
    def test_every_hook_command_uses_launcher(self):
        commands = list(iter_commands())
        self.assertTrue(commands)
        for name, cmd in commands:
            self.assertTrue(cmd.startswith("bash "), (name, cmd))
            self.assertNotIn("python3 ", cmd, (name, cmd))
            if ".py" in cmd:
                self.assertIn('/.claude/hooks/run-python.sh" ', cmd, (name, cmd))

    def test_configs_define_same_events(self):
        self.assertEqual(set(load(SETTINGS)["hooks"]), set(load(PLUGIN_HOOKS)["hooks"]))

    def test_no_bare_python3_in_skills_or_docs(self):
        files = sorted((REPO_ROOT / ".claude" / "skills").glob("*/SKILL.md")) + [
            REPO_ROOT / "AGENTS.md",
            REPO_ROOT / "docs" / "DB_SCRIPTS.md",
            REPO_ROOT / ".claude" / "hooks" / "precompact-backup.sh",
        ]
        for f in files:
            for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
                if "run-python.sh" in line:
                    continue
                self.assertIsNone(BARE_PYTHON3.search(line), "%s:%d: %s" % (f, n, line))


class ShellFacingPathTests(unittest.TestCase):
    """Paths printed for bash must use forward slashes: Git Bash cannot glob
    C:\\... paths, so a backup like cp "$DATA_DIR"/*.json copies nothing."""

    def test_snippets_print_posix_data_dir(self):
        files = sorted((REPO_ROOT / ".claude" / "skills").glob("*/SKILL.md")) + [
            REPO_ROOT / ".claude" / "hooks" / "precompact-backup.sh",
        ]
        for f in files:
            self.assertNotIn("print(data_dir())", f.read_text(encoding="utf-8"), str(f))

    def test_ensure_data_dir_prints_forward_slashes(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, FLUENT_DATA_DIR=str(Path(tmp) / "data"))
            p = subprocess.run(
                [sys.executable, str(REPO_ROOT / ".claude" / "hooks" / "ensure_data_dir.py")],
                capture_output=True,
                text=True,
                env=env,
                timeout=60,
            )
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertNotIn("\\", p.stdout.strip())


@unittest.skipUnless(find_bash(), "bash (Git Bash on Windows) not available")
class SessionStartWithoutPython3Tests(unittest.TestCase):
    def test_session_start_hook_runs_without_python3(self):
        cmd = load(SETTINGS)["hooks"]["SessionStart"][0]["hooks"][0]["command"]
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            bin_dir = tmp / "bin"
            bin_dir.mkdir()
            data = tmp / "data"
            data.mkdir()
            real_python_shim(bin_dir, "python")
            if os.name != "nt":
                # The hook command starts with `bash`. Expose only bash, not its
                # directory, which would bring the real python3 back. (Git Bash
                # on Windows adds its own /usr/bin to PATH.)
                make_fake(bin_dir, "bash", 'exec "%s" "$@"' % find_bash())
            # Run the command from a file, the way bash would run it for Claude
            # Code: passing it with -c from Windows loses its quotes (Cygwin
            # re-parses the argv that subprocess builds for bash.exe).
            hook_script = tmp / "hook.sh"
            hook_script.write_bytes((cmd + "\n").encode("utf-8"))
            env = dict(
                os.environ,
                PATH=str(bin_dir),
                CLAUDE_PROJECT_DIR=REPO_ROOT.as_posix(),
                FLUENT_DATA_DIR=data.as_posix(),
            )
            p = subprocess.run(
                [find_bash(), hook_script.as_posix()],
                input="{}",
                capture_output=True,
                text=True,
                encoding="utf-8",
                env=env,
                timeout=60,
            )
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("Welcome to Fluent", p.stdout)

    def test_precompact_backup_copies_data_files(self):
        # On Windows the data dir comes back from Python as C:\...; bash must
        # still glob it, or the backup silently copies nothing.
        script = REPO_ROOT / ".claude" / "hooks" / "precompact-backup.sh"
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp) / "data"
            data.mkdir()
            (data / "learner-profile.json").write_text("{}", encoding="utf-8")
            env = dict(os.environ, FLUENT_DATA_DIR=str(data))
            p = subprocess.run(
                [find_bash(), script.as_posix()],
                capture_output=True,
                text=True,
                encoding="utf-8",
                env=env,
                timeout=60,
            )
            self.assertEqual(p.returncode, 0, p.stderr)
            backup = data / ".backups" / "precompact" / "learner-profile.json"
            self.assertTrue(backup.exists(), p.stdout + p.stderr)


if __name__ == "__main__":
    unittest.main()
