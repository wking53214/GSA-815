"""The service runs on the ledger's restricted login alone.

A real Postgres. Each test gets a database of its own, set up by the kernel's
bootstrap command exactly as a deployment does it, and starts the harness in a
production profile with nothing but the runtime login.
"""
import json
import os
import secrets
import subprocess
import sys
from pathlib import Path

import psycopg2
import pytest

from api_server_resilient import _require_ledger_login
from production_harness import IcebergProductionHarness

ROOT = Path(__file__).resolve().parent.parent
BOOTSTRAP = ROOT / "vendor/sentinel_os/sentinel_os/scripts/bootstrap_ledger.py"
OWNER = dict(host="localhost", port=5432, user="iceberg", password="iceberg")
GOVERNED = {"sid": "RT1", "status": "completed", "from": "+15551234561", "duration": 320, "start_time": 0}


@pytest.fixture
def database(monkeypatch, tmp_path):
    """An empty database, and an environment that holds no owner login."""
    name = f"runtime_only_{secrets.token_hex(4)}"
    conn = psycopg2.connect(dbname="iceberg", **OWNER)
    conn.autocommit = True
    conn.cursor().execute(f"CREATE DATABASE {name}")
    for var in ("POSTGRES_USER", "POSTGRES_PASSWORD", "PGPASSWORD"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("FORTRESS_ENV", "production")
    monkeypatch.setenv("ICEBERG_LEDGER_ANCHOR_PATH", str(tmp_path / "ledger.anchor"))
    yield name
    conn.cursor().execute(f"DROP DATABASE {name} WITH (FORCE)")
    conn.close()


def _bootstrap(name):
    env = {k: v for k, v in os.environ.items() if not k.startswith("ICEBERG_LEDGER_ATTESTATION")}
    env.update(POSTGRES_USER=OWNER["user"], POSTGRES_PASSWORD=OWNER["password"], POSTGRES_DB=name)
    done = subprocess.run([sys.executable, str(BOOTSTRAP)], env=env, capture_output=True, text=True, timeout=60)
    return done.returncode, json.loads(done.stdout)


def _harness(name, **extra):
    return IcebergProductionHarness({"postgres_host": "localhost", "postgres_db": name, **extra})


def test_the_service_runs_records_and_verifies_on_the_runtime_login_alone(database):
    assert _bootstrap(database)[0] == 0
    h = _harness(database)
    try:
        result = h.process_call(dict(GOVERNED))
        assert result["governance_required"] is True and result.get("ledger_write_failed") is not True
        assert h.verify_ledger()["ok"] is True
    finally:
        h.shutdown()


def test_a_database_nobody_set_up_is_refused_with_the_command_to_run(database):
    with pytest.raises(RuntimeError, match="bootstrap_ledger.py"):
        _harness(database)


def test_the_owner_login_is_refused_in_production(database, monkeypatch):
    assert _bootstrap(database)[0] == 0
    with pytest.raises(RuntimeError, match="does not accept the database owner login"):
        _harness(database, postgres_user=OWNER["user"], postgres_password=OWNER["password"])
    monkeypatch.setenv("POSTGRES_PASSWORD", OWNER["password"])  # held, though nothing uses it
    with pytest.raises(RuntimeError, match="POSTGRES_PASSWORD is set"):
        _harness(database)


def test_a_second_bootstrap_changes_nothing_and_the_ledger_still_opens(database):
    assert _bootstrap(database)[0] == 0
    h = _harness(database)
    h.process_call(dict(GOVERNED))
    h.shutdown()
    code, record = _bootstrap(database)
    assert (code, record["added"], record["removed"]) == (0, [], [])
    h = _harness(database)
    assert h.ledger.sid_exists("RT1") and h.verify_ledger()["ok"] is True
    h.shutdown()


@pytest.mark.parametrize("attack", [
    "UPDATE ledger_entries SET node = node",
    "DELETE FROM ledger_entries",
    "TRUNCATE ledger_entries",
    "ALTER TABLE ledger_entries DISABLE TRIGGER ALL",
    "ALTER ROLE ledger_reader SUPERUSER",
    "SET ROLE iceberg",
])
def test_what_the_service_holds_cannot_rewrite_the_ledger(database, attack):
    assert _bootstrap(database)[0] == 0
    conn = psycopg2.connect(host="localhost", port=5432, dbname=database,
                            user=os.environ["ICEBERG_LEDGER_RUNTIME_USER"],
                            password=os.environ["ICEBERG_LEDGER_RUNTIME_PASSWORD"])
    try:
        with pytest.raises(psycopg2.Error) as refused:
            conn.cursor().execute(attack)
        assert refused.value.pgcode == "42501", "refused for want of the right, not for a typo"
    finally:
        conn.close()


@pytest.mark.parametrize("missing", ["ICEBERG_LEDGER_RUNTIME_USER", "ICEBERG_LEDGER_RUNTIME_PASSWORD"])
def test_the_server_does_not_start_without_the_runtime_login(monkeypatch, missing):
    monkeypatch.setenv("POSTGRES_PASSWORD", "the owner's, which must not stand in for it")
    monkeypatch.delenv(missing, raising=False)
    with pytest.raises(RuntimeError, match=f"{missing} is not set"):
        _require_ledger_login()
