"""The interlock wrapper's stamp can be checked, and keyed it cannot be forged (history sweep DR-G6-017)."""
import asyncio
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from cassettes.GSA_Universal_Interlock_Wrapper_v1 import (  # noqa: E402
    ContextEnvelope, GsaUniversalAdapter, compute_state_signature, verify_interlock)


class _Echo:
    async def process_payload(self, envelope):
        return envelope


def _stamp(chain_key=None, upstream="RECEIVER_RECORD"):
    from types import MappingProxyType
    env = ContextEnvelope(payload_data={"x": 1},
                          header_mapping=MappingProxyType({"gsa_interlock_hash": upstream}))
    return asyncio.run(GsaUniversalAdapter(_Echo(), chain_key=chain_key).execute_interlock(env))


def test_a_receiver_verifies_an_unkeyed_stamp_against_its_own_record():
    out = _stamp()
    assert verify_interlock("RECEIVER_RECORD", out)
    assert not verify_interlock("SOME_OTHER_RECORD", out)


def test_a_keyed_stamp_verifies_only_with_the_key():
    key = os.urandom(32)
    out = _stamp(chain_key=key)
    assert verify_interlock("RECEIVER_RECORD", out, key=key)
    assert not verify_interlock("RECEIVER_RECORD", out, key=os.urandom(32))
    assert not verify_interlock("RECEIVER_RECORD", out)


def test_a_stamp_forged_without_the_key_does_not_verify():
    key = os.urandom(32)
    out = _stamp(chain_key=key)
    from types import MappingProxyType
    forged = dict(out.header_mapping)
    forged["gsa_interlock_hash"] = compute_state_signature("RECEIVER_RECORD", forged["gsa_loop_iteration"], out)
    out.header_mapping = MappingProxyType(forged)
    assert not verify_interlock("RECEIVER_RECORD", out, key=key)


def test_an_empty_key_is_refused():
    with pytest.raises(ValueError):
        GsaUniversalAdapter(_Echo(), chain_key=b"")


def test_the_key_comes_from_gsa_chain_key_on_both_sides(monkeypatch):
    monkeypatch.delenv("FORTRESS_ENV", raising=False)
    monkeypatch.setenv("GSA_CHAIN_KEY", "env-test-key")
    out = _stamp()
    assert verify_interlock("RECEIVER_RECORD", out)
    assert verify_interlock("RECEIVER_RECORD", out, key=b"env-test-key")
    assert not verify_interlock("RECEIVER_RECORD", out, key=b"other-key")


def test_production_refuses_to_stamp_or_verify_unkeyed(monkeypatch):
    monkeypatch.setenv("FORTRESS_ENV", "production")
    monkeypatch.delenv("GSA_CHAIN_KEY", raising=False)
    with pytest.raises(RuntimeError, match="GSA_CHAIN_KEY"):
        GsaUniversalAdapter(_Echo())
    with pytest.raises(RuntimeError, match="GSA_CHAIN_KEY"):
        verify_interlock("RECEIVER_RECORD", _stamp(chain_key=b"k"))


def test_production_accepts_a_provisioned_key(monkeypatch):
    monkeypatch.setenv("FORTRESS_ENV", "production")
    monkeypatch.setenv("GSA_CHAIN_KEY", "env-test-key")
    assert verify_interlock("RECEIVER_RECORD", _stamp())


def test_outside_production_an_unset_key_stays_unkeyed(monkeypatch):
    monkeypatch.delenv("FORTRESS_ENV", raising=False)
    monkeypatch.delenv("GSA_CHAIN_KEY", raising=False)
    assert GsaUniversalAdapter(_Echo())._chain_key is None
