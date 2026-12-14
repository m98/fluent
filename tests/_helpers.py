"""Shared helpers for tests that drive the bash launcher (not a test module)."""

import os
import shutil
import stat
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
HOOKS_DIR = REPO_ROOT / ".claude" / "hooks"
LAUNCHER = HOOKS_DIR / "run-python.sh"


def find_bash():
    """Return a bash that behaves like the one Claude Code runs hooks in.

    On Windows that is Git Bash; System32\\bash.exe is WSL and would not see
    Windows paths, so it is never used.
    """
    if os.name == "nt":
        configured = os.environ.get("CLAUDE_CODE_GIT_BASH_PATH")
        if configured and Path(configured).exists():
            return configured
        git = shutil.which("git")
        if not git:
            return None
        # git.exe lives in Git\cmd, Git\bin, Git\mingw64\bin or Git\ucrt64\bin.
        for parent in Path(git).resolve().parents:
            candidate = parent / "bin" / "bash.exe"
            if candidate.exists():
                return str(candidate)
        return None
    return shutil.which("bash")


def make_fake(directory: Path, name: str, body: str) -> Path:
    """Write an executable /bin/sh script called ``name`` into ``directory``."""
    path = directory / name
    # write_bytes, not write_text(newline=...): that argument needs Python 3.10.
    path.write_bytes(("#!/bin/sh\n" + body + "\n").encode("utf-8"))
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


def real_python_shim(directory: Path, name: str, drop_first: str = "") -> Path:
    """A fake ``name`` that runs the Python running the tests.

    ``drop_first`` removes that leading argument (e.g. ``-3`` for a fake ``py``).
    """
    exe = sys.executable.replace("\\", "/")
    body = ""
    if drop_first:
        body += '[ "$1" = "%s" ] && shift\n' % drop_first
    body += 'exec "%s" "$@"' % exe
    return make_fake(directory, name, body)
