# Windows-Ready Python Hooks Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make every Fluent hook and skill command run on native Windows (Claude Code + Git Bash) where only `python` / `py` exist, fixing `SessionStart:startup hook failed — /usr/bin/env: 'python3': No such file or directory`.

**Architecture:** One bash launcher, `.claude/hooks/run-python.sh`, finds a working Python ≥ 3.8 (`python3`, then `python`, then `py -3`), skipping the Windows Store `python3` stub by actually running each candidate. Then it `exec`s it with the caller's arguments unchanged. Every hook command, both config files, the PreCompact script, and every skill and doc snippet call Python through it. `.gitattributes` forces LF on `*.sh` so bash can run the scripts on Windows checkouts that use `core.autocrlf=true`.

**Tech Stack:** POSIX bash (Git Bash on Windows), Python 3.8+ stdlib, `unittest`.

**Spec:** No written spec. Requirement from the user (2026-12-14): "make it ready for windows use — I always get `SessionStart:startup hook failed /usr/bin/env: 'python3': No such file or directory`". Findings that shape the plan:
- On the user's machine, `which python3` finds nothing. `python` (Python 3.14) and `py` are on PATH.
- `.claude/settings.json` runs `session-start.py`, `session-end.py` and `validate-data.py` directly, so their `#!/usr/bin/env python3` shebang is what fails. Its other commands and all of `hooks.json` call `python3` explicitly, which fails the same way.
- `.claude/hooks/precompact-backup.sh` is checked out with CRLF line endings (there is no `.gitattributes`, and `core.autocrlf=true`), so bash cannot run it either.
- `fluent_paths.force_utf8_io()` already handles stdio encoding. `session-start.py` and other scripts still `open()` data files without `encoding=`, so non-ASCII learner data decodes as cp1252 on Windows.

## Global Constraints

- Python floor stays **3.8**. Standard library only, with no pip packages.
- Candidate order is exactly: `python3`, `python`, `py -3`. A candidate counts only if `<cmd> -c 'import sys; sys.exit(sys.version_info < (3, 8))'` exits 0.
- The launcher passes arguments, stdin, stdout, stderr and the exit code through unchanged (`exec`).
- The launcher exports `PYTHONUTF8=1` before `exec`.
- When no candidate works, exit **127** and write exactly this to stderr: `[Fluent] Python 3.8+ not found. Install it from https://www.python.org/downloads/ (tried: python3, python, py -3).`
- Hook paths keep their current roots: `$CLAUDE_PROJECT_DIR` in `.claude/settings.json` and `${CLAUDE_PLUGIN_ROOT}` in `.claude/hooks/hooks.json`. Skill and doc snippets keep `${CLAUDE_PLUGIN_ROOT:-${CLAUDE_PROJECT_DIR:-.}}`.
- Every `*.sh` in the repo has LF line endings in the working tree on every OS.
- Leave the `#!/usr/bin/env python3` shebangs as they are. They still work on macOS and Linux, and nothing in the repo relies on them any more.

## Review Focus

1. **Windows Store `python3` stub present, real Python installed as `python`.** `command -v python3` succeeds but the stub exits non-zero. The launcher must fall through to `python`. Pinned by `test_skips_broken_python3` (Task 1).
2. **CRLF checkout of a `.sh` file.** bash fails with `$'\r': command not found`. Pinned by `test_shell_scripts_are_lf` (Task 1).
3. **Payload on stdin and the exit code** (the `update-db.py <<'EOF'` heredoc, and exit 2 from `validate-data.py`/`answer-leak-guard.py` to block an action). Both must survive the launcher. Pinned by `test_passes_stdin_args_and_exit_code` (Task 1).
4. **A hook command added later that bypasses the launcher.** Pinned by `test_every_hook_command_uses_launcher` and `test_no_bare_python3_in_skills_or_docs` (Task 2).
5. **Paths with spaces** (`C:\Users\First Last\...`, `C:\Program Files\...`). Arguments must stay quoted end to end. Pinned by `test_script_path_with_spaces` (Task 1).

---

### Task 1: Python launcher

**Files:**
- Create: `.claude/hooks/run-python.sh` (git mode 100755)
- Create: `.gitattributes`
- Create: `tests/test_run_python.py`
- Modify: `.claude/hooks/precompact-backup.sh` (renormalized to LF only; content changes in Task 2)

**Interfaces:**
- Produces: `bash <hooks>/run-python.sh ARGS...` behaves like `python ARGS...` using the first working Python ≥ 3.8, with `PYTHONUTF8=1`.

- [ ] **Step 1: Write the failing tests in `tests/test_run_python.py`**

Helpers in the test module:
- `find_bash() -> str | None`. On Windows, use Git's bash, `Path(shutil.which("git")).parents[1] / "bin" / "bash.exe"`. Never use `System32\bash.exe`, because that is WSL. Elsewhere, use `shutil.which("bash")`. Skip the whole class with `unittest.skipUnless` when it returns `None`.
- `make_fake(dir, name, body)` writes an executable `#!/bin/sh` script named `name` (no extension) into `dir`.
- `real_python_shim(dir, name)` makes a fake that runs `exec "<sys.executable with forward slashes>" "$@"`.
- `run(args, path, stdin=None)` runs `[bash, LAUNCHER, *args]` with env `PATH=path` (bash's own dir is not needed: the launcher uses only builtins) and returns the `CompletedProcess` (text, utf-8).

Tests:
```python
def test_uses_python3_when_it_works(self):       # fakes: python3 = shim, python = `exit 42`
    p = run(["-c", "print('ok')"], path=tmp)
    assert p.returncode == 0 and p.stdout.strip() == "ok"

def test_skips_broken_python3(self):             # fakes: python3 = `echo 'Python was not found'; exit 9009`, python = shim
    p = run(["-c", "print('ok')"], path=tmp)
    assert p.returncode == 0 and p.stdout.strip() == "ok"

def test_falls_back_to_py_launcher(self):        # fakes: only py = shim that drops a leading "-3" then execs sys.executable
    p = run(["-c", "print('ok')"], path=tmp)
    assert p.returncode == 0 and p.stdout.strip() == "ok"

def test_no_python_exits_127_with_message(self): # empty tmp dir as PATH
    p = run(["-c", "pass"], path=tmp)
    assert p.returncode == 127
    assert p.stderr.strip() == "[Fluent] Python 3.8+ not found. Install it from https://www.python.org/downloads/ (tried: python3, python, py -3)."

def test_passes_stdin_args_and_exit_code(self):  # python = shim
    p = run(["-c", "import sys; print(sys.argv[1]); sys.exit(3 if sys.stdin.read() == 'héllo' else 0)", "a b"], path=tmp, stdin="héllo")
    assert p.returncode == 3 and p.stdout.strip() == "a b"

def test_utf8_mode_enabled(self):                # python = shim
    p = run(["-c", "import sys; print(sys.flags.utf8_mode)"], path=tmp)
    assert p.stdout.strip() == "1"

def test_script_path_with_spaces(self):          # python = shim; script at tmp/"dir with spaces"/s.py printing sys.argv[1:]
    p = run([str(script), "x y"], path=tmp)
    assert p.returncode == 0 and p.stdout.strip() == "['x y']"

def test_shell_scripts_are_lf(self):             # no bash needed: put it in its own TestCase
    for sh in REPO.rglob("*.sh"):                # skip anything under .git
        assert b"\r\n" not in sh.read_bytes(), sh
```

- [ ] **Step 2: Run the tests and confirm they fail**

Run: `python -m unittest tests.test_run_python -v`
Expected: the launcher tests FAIL because the file is missing. `test_shell_scripts_are_lf` FAILs on `precompact-backup.sh` on this machine.

- [ ] **Step 3: Implement `.claude/hooks/run-python.sh`**

The script starts with `#!/usr/bin/env bash`, followed by a header comment (purpose and candidate order). It loops over the candidates `"python3" "python" "py -3"`. For each one, it word-splits the candidate into a command and an optional flag, checks `command -v`, runs the version probe from Global Constraints with stdin from `/dev/null` and output discarded, and on the first success runs `export PYTHONUTF8=1` and `exec <cmd> [flag] "$@"`. After the loop, it prints the exact Global Constraints message to stderr and runs `exit 127`. Do not use `set -e` here, because a failing probe is expected. Run `git update-index --chmod=+x .claude/hooks/run-python.sh`.

- [ ] **Step 4: Add `.gitattributes` and renormalize**

Contents: `*.sh text eol=lf`. Then run `git add --renormalize .`, `rm .claude/hooks/precompact-backup.sh`, and `git checkout -- .claude/hooks/precompact-backup.sh` to rewrite the working copy with LF.

- [ ] **Step 5: Run the tests and confirm they pass**

Run: `python -m unittest tests.test_run_python -v`
Expected: all tests PASS. Also run the full suite with `python -m unittest discover -s tests -p "test_*.py"`. Expected: OK.

- [ ] **Step 6: Commit**

```bash
git add .gitattributes .claude/hooks/run-python.sh .claude/hooks/precompact-backup.sh tests/test_run_python.py
git commit -m "feat(hooks): add run-python.sh launcher that finds python3/python/py on any OS"
```

---

### Task 2: Route every hook, skill and doc through the launcher

**Files:**
- Modify: `.claude/settings.json`, `.claude/hooks/hooks.json`, `.claude/hooks/precompact-backup.sh`
- Modify: `.claude/skills/{fluent-db-updater,fluent-learn,fluent-progress,fluent-reading,fluent-review,fluent-setup,fluent-sm2-calculator,fluent-speaking,fluent-vocab,fluent-writing}/SKILL.md`
- Modify: `AGENTS.md`, `docs/DB_SCRIPTS.md`, `README.md`, `.claude/hooks/README.md`, `CHANGELOG.md`, and the usage docstrings in `.claude/hooks/{read-db,update-db,ensure_data_dir}.py`
- Create: `tests/test_hook_config.py`

**Interfaces:**
- Consumes: `run-python.sh` from Task 1.

- [ ] **Step 1: Write the failing tests in `tests/test_hook_config.py`**

```python
def iter_commands():  # yields (file, command) for every hooks[*][*].hooks[*].command in .claude/settings.json and .claude/hooks/hooks.json

def test_every_hook_command_uses_launcher(self):
    for f, cmd in iter_commands():
        assert cmd.startswith("bash "), (f, cmd)
        assert not cmd.startswith("python3") and "python3 " not in cmd, (f, cmd)
        if ".py" in cmd:
            assert "/.claude/hooks/run-python.sh\" " in cmd, (f, cmd)

def test_configs_define_same_events(self):
    assert set(settings["hooks"]) == set(hooks_json["hooks"])  # SessionStart, SessionEnd, PostToolUse, Stop, UserPromptSubmit, PreCompact

def test_no_bare_python3_in_skills_or_docs(self):
    # files: .claude/skills/*/SKILL.md, AGENTS.md, docs/DB_SCRIPTS.md, .claude/hooks/precompact-backup.sh
    # regex r"(^|[\s(\"])python3 " must not match any line, except a line that also contains "run-python.sh"

def test_session_start_hook_runs_without_python3(self):
    # Requires find_bash() and real_python_shim(): Task 1 defines them in tests/test_run_python.py; move both to tests/_helpers.py now and import from there in both test files.
    # PATH = tmp dir containing a shim named `python` only (plus the dir of bash on non-Windows if needed for /bin/sh, which is absolute anyway)
    # env CLAUDE_PROJECT_DIR=REPO, FLUENT_DATA_DIR=<empty tmp dir>
    # Run the SessionStart command string from .claude/settings.json via [bash, "-c", cmd] with stdin "{}"
    assert p.returncode == 0 and "Welcome to Fluent" in p.stdout
```

- [ ] **Step 2: Run the tests and confirm they fail**

Run: `python -m unittest tests.test_hook_config -v`
Expected: FAIL. The commands start with `python3` or `"$CLAUDE_PROJECT_DIR"/...py`, and the SKILL.md files contain `python3 `.

- [ ] **Step 3: Rewrite the hook commands**

In both config files, each Python hook becomes `bash "<ROOT>/.claude/hooks/run-python.sh" "<ROOT>/.claude/hooks/<script>.py"`, where `<ROOT>` is `$CLAUDE_PROJECT_DIR` in `settings.json` and `${CLAUDE_PLUGIN_ROOT}` in `hooks.json`. Keep every timeout, matcher and description. Replace the inline `mkdir/cp` PreCompact command in `settings.json` with `bash "$CLAUDE_PROJECT_DIR/.claude/hooks/precompact-backup.sh"`, the same as `hooks.json`, so both modes resolve the data dir through `fluent_paths`. In `precompact-backup.sh`, change `python3 -c` to `bash "$HOOKS_DIR/run-python.sh" -c`. In `settings.json`, update the `hooks_documentation.hooks` block so PreCompact names `.claude/hooks/precompact-backup.sh`.

- [ ] **Step 4: Rewrite the skill and doc snippets**

Replace each `python3 "${CLAUDE_PLUGIN_ROOT:-${CLAUDE_PROJECT_DIR:-.}}/.claude/hooks/X.py"` with `bash "${CLAUDE_PLUGIN_ROOT:-${CLAUDE_PROJECT_DIR:-.}}/.claude/hooks/run-python.sh" "${CLAUDE_PLUGIN_ROOT:-${CLAUDE_PROJECT_DIR:-.}}/.claude/hooks/X.py"`. Keep any trailing `<<'EOF'`. Replace `python3 -c "` (fluent-setup lines 49 and 213) with `bash "${CLAUDE_PLUGIN_ROOT:-${CLAUDE_PROJECT_DIR:-.}}/.claude/hooks/run-python.sh" -c "`. Do the same in `AGENTS.md` lines 115–116, `docs/DB_SCRIPTS.md`, and the three script docstrings.

Prose updates:
- `AGENTS.md` line 89: say that Claude Code hooks and skill snippets find Python automatically through `run-python.sh`. Agents without bash should call `python` or `py` directly.
- `README.md` Troubleshooting: replace the two `python3` entries and "Hooks silently do nothing on Windows" with one Windows entry. It should say that Claude Code runs hooks in Git Bash, Fluent finds `python3`, `python` or `py` itself, and the user can check with `bash .claude/hooks/run-python.sh --version`. Also say that the 127 message means Python is not installed. Change README line 83 to use the launcher.
- `.claude/hooks/README.md`: add `run-python.sh` to the file list.
- `CHANGELOG.md` under `[Unreleased]` → `### Fixed`: "Hooks and skills now run on Windows where only `python`/`py` is installed (no more `/usr/bin/env: 'python3': No such file or directory`); `.sh` files are always checked out with LF."

- [ ] **Step 5: Run the tests and confirm they pass**

Run: `python -m unittest discover -s tests -p "test_*.py" -v` and `python .claude/hooks/answer-leak-guard.py --selftest`
Expected: all OK. Then do a manual end-to-end check on this machine. Start a new `claude` session in the repo. The SessionStart output should show the Fluent welcome or stats, with no "hook failed" line.

- [ ] **Step 6: Commit**

```bash
git add .claude AGENTS.md README.md docs CHANGELOG.md tests/test_hook_config.py
git commit -m "fix(windows): run all hooks and skill scripts through run-python.sh"
```
