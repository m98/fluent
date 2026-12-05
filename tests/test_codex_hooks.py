import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(os.name == "posix", "project commands require a POSIX shell")
class CodexHooks(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "Fluent clone"
        shutil.copytree(ROOT / ".codex", self.root / ".codex", ignore=shutil.ignore_patterns("state"))
        shutil.copytree(ROOT / ".claude/hooks", self.root / ".claude/hooks")
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        self.cwd = self.root / "lesson"
        self.cwd.mkdir()
        self.data = self.root / "data"
        self.data.mkdir()
        self.config = json.loads((self.root / ".codex/hooks.json").read_text())["hooks"]

    def fire(self, kind, expected=0, **fields):
        payload = dict(cwd=str(self.cwd), session_id="lesson", hook_event_name=kind)
        command = self.config[kind][0]["hooks"][0]["command"]
        proc = subprocess.run(command, cwd=self.cwd, shell=True, text=True, capture_output=True,
                              input=json.dumps(dict(payload, **fields)),
                              env=dict(os.environ, FLUENT_DATA_DIR=str(self.cwd / "wrong")))
        self.assertEqual(proc.returncode, expected, proc.stderr)
        return proc.stdout

    def test_setup_questions_and_snapshots(self):
        payload = json.loads(self.fire("SessionStart"))["hookSpecificOutput"]
        self.assertEqual(payload["hookEventName"], "SessionStart")
        greeting = payload["additionalContext"]
        self.assertIn("request_user_input", greeting)
        self.assertIn("ask in chat and wait", greeting)
        self.assertIn("Never call AskUserQuestion", greeting)
        profile = self.data / "learner-profile.json"
        profile.write_text('{"learner":{"name":"Sam"}}')
        self.assertIn("Welcome back, Sam", self.fire("SessionStart"))
        self.fire("PreCompact")
        self.fire("SessionEnd")
        snapshots = list((self.data / ".backups").glob("*/learner-profile.json"))
        self.assertEqual(len(snapshots), 2)
        self.assertTrue(all(f.read_bytes() == profile.read_bytes() for f in snapshots))

    def test_patch_from_subdirectory(self):
        for name in ("one", "two"):
            (self.data / (name + ".json")).write_text("{}")
        (self.cwd / "outside.json").write_text("{}")
        patch = ("*** Begin Patch\n*** Add File: ../data/one.json\n+{}\n"
                 "*** Update File: ../data/old.json\n*** Move to: ../data/two.json\n"
                 "*** Add File: outside.json\n+{}\n*** End Patch")
        self.fire("PostToolUse", tool_input={"command": patch})
        self.assertEqual(len(list(self.data.glob("*.json.backup-*"))), 2)
        self.assertFalse(list(self.cwd.glob("*.backup-*")))
        (self.data / "one.json").write_text("{")
        self.fire("PostToolUse", expected=2, tool_input={"command": patch})

    def test_guard_lifetime_and_isolation(self):
        leak = {"last_assistant_message": "**Type your answer:**\n\nsecret"}
        self.assertEqual(self.fire("UserPromptSubmit", prompt="fix fluent-review"), "")
        self.assertEqual(self.fire("Stop", **leak), "")
        reminder = json.loads(self.fire("UserPromptSubmit", prompt="$fluent:fluent-review"))
        self.assertEqual(reminder["hookSpecificOutput"]["hookEventName"], "UserPromptSubmit")
        self.assertIn("END", reminder["hookSpecificOutput"]["additionalContext"])
        self.assertEqual(self.fire("Stop", session_id="other", **leak), "")
        self.assertEqual(self.fire("Stop", stop_hook_active=True, **leak), "")
        self.assertEqual(json.loads(self.fire("Stop", **leak))["decision"], "block")
        self.fire("SessionEnd")
        self.assertEqual(self.fire("Stop", **leak), "")
