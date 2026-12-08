#!/usr/bin/env python3
"""Print the resolved session-results directory, creating it if missing.

Thin CLI wrapper around fluent_paths.ensure_results_dir() so shell callers can do:

    FLUENT_RESULTS="$(python3 .../.claude/hooks/ensure_results_dir.py)"
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fluent_paths import ensure_results_dir  # noqa: E402


if __name__ == "__main__":
    print(ensure_results_dir())
