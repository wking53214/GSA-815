"""Proves the skip guard in conftest.py fails a run that skips a test. Each case is a separate pytest process with the real
conftest.py loaded as a plugin; the clean case shows the failure is the skip and nothing else."""

import os
import pathlib
import subprocess
import sys

_TESTS = pathlib.Path(__file__).parent


def _run(tmp_path, body):
    probe = tmp_path / "test_probe.py"
    probe.write_text(body)
    env = {**os.environ, "PYTHONPATH": str(_TESTS)}
    env.pop("PYTEST_ADDOPTS", None)
    return subprocess.run(
        [sys.executable, "-m", "pytest", str(probe), "-p", "conftest", "-p", "no:cacheprovider",
         "--rootdir", str(tmp_path), "-q"],
        cwd=tmp_path, env=env, capture_output=True, text=True, timeout=300)


def test_a_clean_run_passes(tmp_path):
    result = _run(tmp_path, "def test_ok():\n    assert True\n")
    assert result.returncode == 0, result.stdout + result.stderr


def test_a_skip_fails_the_run(tmp_path):
    result = _run(tmp_path, "import pytest\n\ndef test_ok():\n    assert True\n\ndef test_no():\n    pytest.skip('probe')\n")
    assert result.returncode == 1, result.stdout + result.stderr
    assert "tests that declined to run" in result.stdout and "test_no" in result.stdout
