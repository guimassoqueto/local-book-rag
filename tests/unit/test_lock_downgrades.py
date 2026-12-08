"""devtools/lock_downgrades.py: the packages an upgrade of uv.lock lowered (iss-wf8)."""

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parents[2]
SCRIPT = PROJECT / "devtools" / "lock_downgrades.py"
_spec = importlib.util.spec_from_file_location("lock_downgrades", SCRIPT)
lock_downgrades = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lock_downgrades)

# `uv lock --upgrade --dry-run` on the lock and pyproject.toml #27 started from (79ae086), with
# --exclude-newer at #27's commit: ragas went down, listed like the upgrades around it.
BEFORE_27 = """\
Resolved 245 packages in 363ms
Update jiter v0.14.0 -> v0.19.0
Remove instructor v1.17.0
Update openai v3.3.0 -> v3.57.0
Update ragas v0.4.4 -> v0.3.1
"""


def test_27s_downgrade_is_named():
    assert lock_downgrades.downgrades(BEFORE_27.splitlines()) == [("ragas", "0.4.4", "0.3.1")]


def test_a_written_lock_says_updated():
    assert lock_downgrades.downgrades(["Updated ragas v0.4.4 -> v0.3.1"]) == [("ragas", "0.4.4", "0.3.1")]


@pytest.mark.parametrize(
    ("line", "down"),
    [
        ("Update gradio v6.9.0 -> v6.10.0", False),  # as text, 6.10.0 sorts before 6.9.0
        ("Update gradio v6.10.0 -> v6.9.0", True),
        ("Update torch v2.11.0rc1 -> v2.11.0", False),  # a release follows its candidate
        ("Update torch v2.11.0 -> v2.11.0rc1", True),
        ("Update torch v2.11.0 -> v2.11.0+cu134", False),  # a local build of the same release
        ("Update idna v3.20 -> v3.20", False),
    ],
)
def test_versions_are_ordered_as_pep_440_orders_them(line, down):
    assert bool(lock_downgrades.downgrades([line])) is down


def test_lines_that_add_remove_or_resolve_are_left_alone():
    lines = ["Resolved 252 packages in 316ms", "Add kernels v0.19.1", "Remove instructor v1.17.0"]

    assert lock_downgrades.downgrades(lines) == []


def test_nothing_is_said_when_nothing_went_down():
    assert lock_downgrades.report([]) == ""


def test_the_script_names_the_downgrade_after_uvs_lines_as_make_runs_it():
    run = subprocess.run(
        [sys.executable, str(SCRIPT)], input=BEFORE_27, capture_output=True, text=True, check=False, cwd=PROJECT
    )

    assert run.returncode == 0
    assert "  ragas 0.4.4 -> 0.3.1" in run.stdout.splitlines()
    assert "jiter" not in run.stdout and "openai" not in run.stdout
