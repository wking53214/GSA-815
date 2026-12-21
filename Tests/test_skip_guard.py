"""Proves the skip guard in Tests/conftest.py fails a run that skips a test.

Each case runs a separate pytest process on a throwaway test file in a temp
directory, with Tests/conftest.py loaded as a plugin (`-p conftest`), so the
real guard is what is exercised, not a copy of it. The control case shows a
clean run still exits 0, so the failure is the skip and nothing else.
"""

import os
import subprocess
import sys
import textwrap

_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))


def _run(tmp_path, body):
    test_file = tmp_path / "test_probe.py"
    test_file.write_text(textwrap.dedent(body))
    env = dict(os.environ)
    env["PYTHONPATH"] = _TESTS_DIR
    env.pop("PYTEST_ADDOPTS", None)
    return subprocess.run(
        [sys.executable, "-m", "pytest", str(test_file), "-p", "conftest",
         "-p", "no:cacheprovider", "--rootdir", str(tmp_path), "-q"],
        cwd=str(tmp_path), env=env, capture_output=True, text=True,
        timeout=120,
    )


def test_clean_run_still_passes(tmp_path):
    result = _run(tmp_path, """
        def test_ok():
            assert True
    """)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "tests that declined to run" not in result.stdout


def test_skip_call_fails_the_run(tmp_path):
    result = _run(tmp_path, """
        import pytest

        def test_ok():
            assert True

        def test_declines():
            pytest.skip("probe skip")
    """)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "tests that declined to run" in result.stdout
    assert "SKIP" in result.stdout and "test_declines" in result.stdout
    assert "probe skip" in result.stdout


def test_skipif_marker_fails_the_run(tmp_path):
    result = _run(tmp_path, """
        import pytest

        @pytest.mark.skipif(True, reason="probe skipif")
        def test_declines():
            assert True
    """)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "probe skipif" in result.stdout


def test_xpass_fails_the_run(tmp_path):
    result = _run(tmp_path, """
        import pytest

        @pytest.mark.xfail(reason="probe xfail")
        def test_now_passes():
            assert True
    """)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "XPASS" in result.stdout
