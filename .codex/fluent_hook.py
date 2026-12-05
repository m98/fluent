"""Translate Codex lifecycle events for the shared Fluent helpers."""
import hashlib
import json
import os
import re
import runpy
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOOKS = ROOT / ".claude" / "hooks"
PRACTICE = re.compile(r"^\s*[$/](?:[\w-]+:)?fluent-(?:learn|review|vocab|writing|reading|speaking)\b")


def helper(script, payload):
    return subprocess.run(
        [sys.executable, str(HOOKS / script)], cwd=ROOT,
        input=json.dumps(payload).encode("utf-8"), stdout=subprocess.PIPE,
    )


def context(event, message):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": message}}))


def practice_marker(event):
    key = hashlib.sha256(event["session_id"].encode()).hexdigest()
    return ROOT / ".codex" / "state" / key


def main(event):
    kind = event["hook_event_name"]
    os.environ["FLUENT_DATA_DIR"] = str(ROOT / "data")
    if kind == "SessionStart":
        welcome = helper("session-start.py", event)
        context(kind, "For Fluent in Codex, run shared .claude/hooks helpers from the Git root "
              'with FLUENT_DATA_DIR="$PWD/data" on each invocation, including during setup. '
              "Use request_user_input when available. Otherwise ask in chat and wait "
              "for the learner's reply. Never call AskUserQuestion.\n" + welcome.stdout.decode("utf-8").strip())
        return welcome.returncode
    if kind == "SessionEnd":
        practice_marker(event).unlink(missing_ok=True)
        return helper("session-end.py", event).returncode
    if kind == "PreCompact":
        return subprocess.run(["bash", str(HOOKS / "precompact-backup.sh")], cwd=ROOT, stdout=subprocess.DEVNULL).returncode
    if kind == "PostToolUse":
        patch = event["tool_input"]["command"]
        paths = re.findall(r"^\*\*\* (?:Add File|Update File|Move to): (.+)$", patch, re.M)
        status = 0
        for path in dict.fromkeys(paths):
            file = Path(event["cwd"]) / path
            if file.suffix == ".json" and file.is_file():
                status = max(status, helper("validate-data.py", {"tool_input": {"file_path": str(file)}}).returncode)
        return status
    if kind in ("UserPromptSubmit", "Stop") and not event.get("stop_hook_active"):
        marker = practice_marker(event)
        if kind == "UserPromptSubmit" and PRACTICE.match(event["prompt"]):
            marker.parent.mkdir(exist_ok=True)
            marker.touch()
        if not marker.exists():
            return 0
        guard = runpy.run_path(str(HOOKS / "answer-leak-guard.py"))
        if kind == "UserPromptSubmit":
            context(kind, guard["REMINDER"])
        else:
            leak = guard["find_leak"](event.get("last_assistant_message") or "")
            if leak:
                print(json.dumps({"decision": "block", "reason": guard["BLOCK_REASON"] % leak}))
    return 0


if __name__ == "__main__":
    sys.exit(main(json.load(sys.stdin)))
