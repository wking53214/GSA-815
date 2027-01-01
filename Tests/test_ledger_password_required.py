"""A configured ledger host without any password is refused, and the owner's
is not needed.

governed_pipeline.py used to fall back to the password "iceberg" when the
config named a postgres_host but no postgres_password. A well-known default
lets a misconfigured deployment connect with a guessable credential, so the
pipeline refuses at construction, before any connection is attempted, whether
or not cassette binding is required. Since 2027-01-01 the restricted runtime
login is enough, and the owner's login is passed on only when a config names it.

NO DATABASE, NO NETWORK. The ledger class is replaced with a stand-in that
records whether it was ever constructed.
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import governed_pipeline  # noqa: E402
from production_harness import IcebergProductionHarness  # noqa: E402


class _NeverConnect:
    constructed = []

    def __init__(self, **kwargs):
        _NeverConnect.constructed.append(kwargs)


@pytest.fixture
def no_ledger(monkeypatch):
    _NeverConnect.constructed = []
    monkeypatch.setattr(governed_pipeline, "PostgreSQLLedger", _NeverConnect)
    return _NeverConnect


@pytest.mark.parametrize("require_binding", [True, False])
@pytest.mark.parametrize("password", [None, ""])
def test_ledger_host_without_password_is_refused(no_ledger, monkeypatch, require_binding, password):
    monkeypatch.delenv("ICEBERG_LEDGER_RUNTIME_PASSWORD", raising=False)
    config = {"postgres_host": "localhost", "claude_api_key": None,
              "twilio_account_sid": None}
    if password is not None:
        config["postgres_password"] = password
    with pytest.raises(RuntimeError, match="ICEBERG_LEDGER_RUNTIME_PASSWORD is not set"):
        IcebergProductionHarness(config, require_cassette_binding=require_binding)
    assert no_ledger.constructed == []


@pytest.mark.parametrize("password", [None, ""])
def test_the_runtime_login_is_enough_and_no_owner_password_is_made_up(no_ledger, monkeypatch, password):
    monkeypatch.setenv("ICEBERG_LEDGER_RUNTIME_PASSWORD", "restricted")
    with pytest.raises(AttributeError):  # the stand-in ledger cannot bind a cassette
        IcebergProductionHarness(
            {"postgres_host": "localhost", "postgres_password": password,
             "claude_api_key": None, "twilio_account_sid": None})
    assert [kwargs["password"] for kwargs in no_ledger.constructed] == [None]


def test_no_ledger_host_needs_no_password(no_ledger):
    harness = IcebergProductionHarness(
        {"postgres_host": None, "claude_api_key": None, "twilio_account_sid": None},
        require_cassette_binding=False,
    )
    assert harness.ledger is None
    assert no_ledger.constructed == []
