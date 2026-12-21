import sys
import os
import importlib.util
import importlib.machinery

import pytest

# Normalize working directory to sentinel_os/ for all tests.
# Tests that reference relative paths (e.g., 'api_server_resilient.py',
# './certs/cert.pem') expect to run from the code root. pytest runs
# from the repo root (one level up), so tests would fail without this.
@pytest.fixture(autouse=True)
def ensure_test_cwd():
    """Ensure tests run from the sentinel_os/ directory."""
    code_root = os.path.dirname(os.path.dirname(__file__))
    old_cwd = os.getcwd()
    os.chdir(code_root)
    yield
    os.chdir(old_cwd)


# Add parent directory to path so tests can import modules
parent = os.path.dirname(os.path.dirname(__file__))
sys.path.insert(0, parent)


def pytest_pyfunc_call(pyfuncitem):
    """Make a returned False binding instead of silently ignored.

    Several suites in this repo signal failure by returning False (a
    habit from their __main__ runners). Bare pytest ignores return
    values, so a test could print a failure banner and return False
    while pytest counted it as PASSED -- test_ledger_recovery did
    exactly that at baseline. This hook runs the test itself and fails
    it when it returns False.
    """
    testfunction = pyfuncitem.obj
    funcargs = {
        arg: pyfuncitem.funcargs[arg]
        for arg in pyfuncitem._fixtureinfo.argnames
    }
    result = testfunction(**funcargs)
    if result is False:
        pytest.fail(
            f"{pyfuncitem.name} returned False "
            f"(test signaled failure via its return value)"
        )
    return True


# Map old 'Domain' imports to actual locations
class DomainFinder:
    def find_spec(self, fullname, path, target=None):
        if fullname.startswith('Domain.'):
            module_name = fullname.split('.')[-1]
            
            # Map module names to actual locations
            mapping = {
                'build_graph': 'Model/Build_Graph.py',
                'LatentPayload': 'Latent/LatentPayload.py',
                'CallerState': 'Domain/CallerState.py',
                'QueueState': 'Domain/QueueState.py',
                'simulator': 'Sim/Simulator.py',
                'replay': 'SDK/Replay.py',
                'telemetry': 'Telemetry/Telemetry.py',
                'rl_ppo': 'Engines/rl_ppo.py',
                'rl_marl': 'Engines/rl_marl.py',
                'staffing_rl': 'Engines/staffing_rl.py',
                'cluster_runner': 'SDK/cluster_runner.py',
            }
            
            if module_name in mapping:
                filepath = os.path.join(parent, mapping[module_name])
                if os.path.exists(filepath):
                    spec = importlib.util.spec_from_file_location(module_name, filepath)
                    return spec
        return None


sys.meta_path.insert(0, DomainFinder())


PG_CONFIG = dict(host="localhost", port=5432, dbname="iceberg",
                  user="iceberg", password="iceberg")


def _pg_available() -> bool:
    try:
        import psycopg2
        conn = psycopg2.connect(connect_timeout=2, **PG_CONFIG)
        conn.close()
        return True
    except Exception:
        return False


@pytest.fixture
def test_ledger():
    """Real PostgreSQLLedger against a live database, fresh table per test.

    Skips only if PostgreSQL is genuinely unreachable at
    iceberg/iceberg@localhost:5432 -- this used to skip unconditionally
    regardless of whether a database was available, which meant these
    tests could never actually run even in an environment with Postgres
    configured. Now it probes first, same pattern as the
    requires_pg / _pg_available check in
    test_cassette_governs_every_decision.py.
    """
    if not _pg_available():
        pytest.skip("Ledger tests require PostgreSQL (iceberg/iceberg@localhost:5432)")

    import psycopg2
    from governance.ledger_postgres import PostgreSQLLedger

    conn = psycopg2.connect(connect_timeout=2, **PG_CONFIG)
    conn.autocommit = True
    conn.cursor().execute("DROP TABLE IF EXISTS ledger_entries CASCADE;")
    conn.close()

    ledger = PostgreSQLLedger(**PG_CONFIG)

    # The DROP TABLE above wipes any immutability triggers/grants along with
    # the table (they're attached to the table, not the schema). Reapply
    # them so the fixture doesn't silently leave H-A's protections undone
    # for whatever uses this database next.
    immutability_sql_path = os.path.join(parent, "ledger_immutability.sql")
    if os.path.exists(immutability_sql_path):
        conn = psycopg2.connect(connect_timeout=2, **PG_CONFIG)
        conn.autocommit = True
        with open(immutability_sql_path) as f:
            conn.cursor().execute(f.read())
        conn.close()

    yield ledger
    ledger.close()


@pytest.fixture
def test_cassette():
    """Real governing cassette (the default IVR cassette).

    Previously skipped unconditionally with no attempt to construct one;
    the default IvrCassette is what the rest of the codebase treats as
    "a cassette" (see cassette_loader.CassetteLoader / production_harness),
    so it's a faithful stand-in here.
    """
    from cassettes.ivr_cassette import IvrCassette
    return IvrCassette()


# ---------------------------------------------------------------------------
# No skipped tests. Enforced, not asked for. Modelled on CNS's conftest.py.
#
# A skipped test reports success and verifies nothing, and it stops failing
# when the thing it skipped for goes away. This repo already had a gate that
# went quiet that way (the real-connection tests that skipped under CI until
# GSA_REAL_CONNECTION_TESTS reached pytest). So any test that declines to run
# fails the session: pytest.skip(), @pytest.mark.skip, @pytest.mark.skipif,
# pytest.importorskip, and XPASS (a marker that outlived its premise). XFAIL is
# listed but not fatal: it ran, and it failed as declared.
#
# There is no allowlist. If a test cannot run here, assert the absence it is
# waiting on, or give it a capability check that fails loudly. Tests/
# test_skip_guard.py proves this guard turns a skip into a failing run.
# ---------------------------------------------------------------------------

_DECLINED = []
_XFAILED = []


def pytest_runtest_logreport(report):
    """Record anything that declined to run, or that passed while marked to fail."""
    if report.skipped:
        if hasattr(report, "wasxfail"):
            _XFAILED.append((report.nodeid, str(report.wasxfail or "")))
            return
        # report.longrepr is (path, lineno, "Skipped: reason") for a skip.
        if isinstance(report.longrepr, tuple) and len(report.longrepr) == 3:
            reason = str(report.longrepr[2])
        else:
            reason = str(report.longrepr or "")
        _DECLINED.append(("SKIP", report.nodeid, reason))
    elif report.when == "call" and report.passed and hasattr(report, "wasxfail"):
        _DECLINED.append((
            "XPASS", report.nodeid,
            "marked expected-to-fail but passed: the marker outlived its premise",
        ))


def pytest_terminal_summary(terminalreporter, exitstatus, config):
    w = terminalreporter
    if _XFAILED:
        w.section("known failures carried by this suite (not fatal)", sep="-",
                  yellow=True)
        for nodeid, reason in _XFAILED:
            w.line(f"  XFAIL  {nodeid}")
            if reason:
                w.line(f"         {reason.strip()[:200]}")
    if not _DECLINED:
        return
    w.section("tests that declined to run", sep="=", red=True, bold=True)
    for kind, nodeid, reason in _DECLINED:
        w.line(f"  {kind}  {nodeid}")
        if reason:
            w.line(f"        {reason.strip()[:220]}")
    w.line("")
    w.line("A skipped test reports success and verifies nothing, and stops")
    w.line("failing when the thing it skipped for goes away. Assert the gap")
    w.line("instead: an assertion fails the day the gap closes.")


def pytest_sessionfinish(session, exitstatus):
    """Fail the run. Without this the suite reports green and CI believes it."""
    if _DECLINED and exitstatus == 0:
        session.exitstatus = 1
