"""rl_capability: GSA-815 owns the rl contract and registers it with the
kernel's validator, so GSA-815 no longer needs the kernel to declare rl
(ledger DR-G4-020)."""
import importlib
import importlib.util
import inspect
import os
import subprocess
import sys

import pytest

import cassette_capabilities as kernel_caps
from cassette_schema import validate_cassette
from cassettes.ivr_cassette import IvrCassette
import rl_capability

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_KERNEL_ROOT = os.path.join(_REPO_ROOT, "vendor", "sentinel_os", "sentinel_os")

# Run in a fresh interpreter: strip rl from the kernel the way the
# companion sentinel_os change does (no CAPABILITY_RL, no
# ReinforcementLearning, no "rl" registry entry) before any GSA-815
# module is imported, then run the given snippet. pop() rather than del,
# so this still runs once the pinned kernel has no rl of its own.
_WITHOUT_KERNEL_RL = """
import sys
sys.path.insert(0, {repo!r})
sys.path.append({kernel!r})
import cassette_capabilities as k
vars(k).pop("CAPABILITY_RL", None)
vars(k).pop("ReinforcementLearning", None)
k.CAPABILITIES.pop("rl", None)
assert not hasattr(k, "CAPABILITY_RL") and "rl" not in k.CAPABILITIES
"""


def _run_against_a_kernel_without_rl(snippet):
    code = _WITHOUT_KERNEL_RL.format(repo=_REPO_ROOT, kernel=_KERNEL_ROOT) + snippet
    result = subprocess.run(
        [sys.executable, "-c", code], cwd=_REPO_ROOT,
        capture_output=True, text=True, timeout=120,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout


def test_the_capability_is_registered_with_the_kernel_validator():
    assert rl_capability.CAPABILITY_RL == "rl"
    assert rl_capability.CAPABILITY_RL in kernel_caps.CAPABILITIES
    cap = kernel_caps.CAPABILITIES[rl_capability.CAPABILITY_RL]
    assert tuple(cap.REQUIRED_METHODS) == rl_capability.ReinforcementLearning.REQUIRED_METHODS
    assert dict(cap.REQUIRED_PARAMETERS) == rl_capability.ReinforcementLearning.REQUIRED_PARAMETERS


def test_registering_twice_changes_nothing():
    before = dict(kernel_caps.CAPABILITIES), dict(kernel_caps.PARAMETER_OWNERS)
    rl_capability.register()
    assert (dict(kernel_caps.CAPABILITIES), dict(kernel_caps.PARAMETER_OWNERS)) == before


def test_against_a_kernel_without_rl_registration_supplies_the_contract(monkeypatch):
    monkeypatch.delitem(kernel_caps.CAPABILITIES, rl_capability.CAPABILITY_RL)
    rl_capability.register()
    assert kernel_caps.CAPABILITIES[rl_capability.CAPABILITY_RL] is rl_capability.ReinforcementLearning


def test_the_module_imports_against_a_kernel_without_rl():
    out = _run_against_a_kernel_without_rl(
        "import rl_capability\n"
        "assert k.CAPABILITIES['rl'] is rl_capability.ReinforcementLearning\n"
        "print('ok')\n"
    )
    assert out.strip() == "ok"


def test_the_ivr_cassette_enables_rl_and_still_validates():
    cassette = IvrCassette()
    assert rl_capability.CAPABILITY_RL in cassette.CAPABILITIES
    assert callable(cassette.compute_reward)
    validate_cassette(cassette)


def test_the_ivr_cassette_takes_the_rl_contract_from_gsa815():
    assert isinstance(IvrCassette(), rl_capability.ReinforcementLearning)


def test_the_ivr_cassette_loads_and_validates_against_a_kernel_without_rl():
    out = _run_against_a_kernel_without_rl(
        "from cassette_schema import validate_cassette\n"
        "from cassettes.ivr_cassette import IvrCassette\n"
        "cassette = IvrCassette()\n"
        "validate_cassette(cassette)\n"
        "assert 'rl' in cassette.CAPABILITIES\n"
        "print(cassette.get_config().version)\n"
    )
    assert out.strip() == "2.0.11"


@pytest.mark.parametrize("module_name", ["rl_capability", "telephony_capability"])
def test_editing_a_contract_module_moves_the_ivr_code_hash(module_name, monkeypatch, tmp_path):
    """The IVR cassette's contract comes from rl_capability.py and
    telephony_capability.py, so an edit to either must move the cassette
    code hash that the pipeline binds and records."""
    from governed_pipeline import _safe_code_hash

    cassette = IvrCassette()
    before = _safe_code_hash(cassette)
    assert before == _safe_code_hash(cassette)

    original = importlib.import_module(module_name)
    edited = tmp_path / f"{module_name}.py"
    edited.write_text(inspect.getsource(original) + "\n# an edit\n")
    spec = importlib.util.spec_from_file_location(module_name, edited)
    monkeypatch.setitem(sys.modules, module_name, importlib.util.module_from_spec(spec))

    assert _safe_code_hash(cassette) != before
