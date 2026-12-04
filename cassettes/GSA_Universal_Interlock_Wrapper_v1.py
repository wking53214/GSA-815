"""
GSA Universal Cryptographic Interlock Wrapper Engine (v1.0.0)
Consolidated from GATEWAY canonical source + GSA-815 temporal exit gate.

Purpose:
   This module serves as the master control system for secure, verifiable
   data processing pipelines. It combines syntactic validation, metric analysis,
   and cryptographic auditing into one deterministic execution engine.

Architecture:
   - ContextEnvelope: Secure data container with history tracking
   - ComposableLegoModule: Standard interface for processing modules
   - SyntacticValidationLayer: Text governance (pronouns, hedging, paradoxes)
   - PipelineCycleManager: Main operational engine (error tracking, regime detection)
   - GsaUniversalAdapter: Universal wrapper that stamps each step with a chained hash. It does not
     verify the inbound hash; a receiver checks a step with verify_interlock. Unkeyed, the hash is
     SHA-256 anyone can recompute, so it shows ordering, not authorship; pass chain_key to make each
     stamp an HMAC-SHA256 only key holders can produce.
     Without chain_key the key comes from GSA_CHAIN_KEY; FORTRESS_ENV=production refuses to run unkeyed.
   - CryptographicAuditFramework: Tamper-evident logging with HMAC-SHA256
"""

from __future__ import annotations
import os
import json
import time
import hmac
import hashlib
import statistics
import asyncio
import re
from collections import deque
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Dict, Any, List, Tuple, Callable, Protocol, Optional


# ============================================================
# PROTOCOLS & DECORATORS
# ============================================================

def register_as_module(module_identifier: str) -> Callable[[type], type]:
    """Tags classes with a permanent ID so the system knows they are safe."""
    def decorator(cls: type) -> type:
        setattr(cls, "__gsa_authenticated__", True)
        setattr(cls, "__module_id__", module_identifier)
        return cls
    return decorator


class ComposableLegoModule(Protocol):
    """The standard rulebook that all processing modules must follow."""
    async def process_payload(self, context_envelope: ContextEnvelope) -> ContextEnvelope: ...


# ============================================================
# CORE DATA STRUCTURES
# ============================================================

@dataclass(frozen=False)
class ContextEnvelope:
    """The secure folder that carries data and its digital history."""
    payload_data: Any
    header_mapping: MappingProxyType = field(default_factory=lambda: MappingProxyType({}))
    session_state_mapping: Dict[str, Any] = field(default_factory=dict)
    status_string: str = "INITIALIZED"


@dataclass(frozen=True)
class SystemInputStructure:
    """A strict container for incoming text and numbers."""
    text_content_body: str
    numeric_metric_value: float


# ============================================================
# CRYPTOGRAPHIC UTILITIES
# ============================================================

def compute_state_signature(
    upstream_hash: str,
    iteration: int,
    envelope: ContextEnvelope,
    extra_anchors: Optional[List[str]] = None,
    key: Optional[bytes] = None,
) -> str:
    """Creates a unique digital fingerprint based on the data and its history."""
    serialized_payload = json.dumps(envelope.payload_data, sort_keys=True, default=str)
    serialized_session = json.dumps(envelope.session_state_mapping, sort_keys=True, default=str)
    sorted_anchors = "||".join(sorted(extra_anchors)) if extra_anchors else "NONE"

    buffer_source = (
        f"parent:{upstream_hash}||iter:{iteration}||"
        f"graph:[{sorted_anchors}]||payload:{serialized_payload}||"
        f"session:{serialized_session}"
    )
    if key is not None:
        return hmac.new(key, buffer_source.encode("utf-8"), hashlib.sha256).hexdigest()
    return hashlib.sha256(buffer_source.encode("utf-8")).hexdigest()


def resolve_chain_key(key: Optional[bytes] = None) -> Optional[bytes]:
    """The chain key: the one passed, else GSA_CHAIN_KEY. There is no default key. A production
    profile (FORTRESS_ENV=production, the kernel's switch) refuses to run unkeyed, because anyone
    can recompute an unkeyed stamp."""
    if key is not None:
        return key
    env_key = os.getenv("GSA_CHAIN_KEY")
    if env_key:
        return env_key.encode("utf-8")
    if os.getenv("FORTRESS_ENV") == "production":
        raise RuntimeError(
            "Security Exception: a production profile requires a GSA chain key. "
            "Set GSA_CHAIN_KEY or pass chain_key."
        )
    return None


def verify_interlock(upstream_hash: str, envelope: ContextEnvelope, key: Optional[bytes] = None) -> bool:
    """True when the envelope's gsa_interlock_hash is the stamp of this envelope over `upstream_hash`.
    `upstream_hash` must come from the receiver's own record, not from the envelope's headers.
    Without `key`, the key comes from resolve_chain_key, as it does for the adapter."""
    key = resolve_chain_key(key)
    headers = envelope.header_mapping
    provided = headers.get("gsa_interlock_hash")
    expected = compute_state_signature(upstream_hash, headers.get("gsa_loop_iteration", 0), envelope, key=key)
    return isinstance(provided, str) and hmac.compare_digest(provided, expected)


class CryptographicAuditFramework:
    """Keeps a permanent, unchangeable record of everything the system does."""
    def __init__(self) -> None:
        # No fallback key: a public default would let anyone forge valid entries.
        secret = os.getenv("VANGUARD_SECRET_KEY")
        if not secret:
            raise RuntimeError("VANGUARD_SECRET_KEY must be set; there is no default signing key.")
        self.secret = secret.encode()
        # Public identifier for the key: a short hash of it, never the key itself.
        self.key_id = "key-" + hashlib.sha256(b"vanguard-key-id|" + self.secret).hexdigest()[:12]
        self.path = os.getenv("VANGUARD_AUDIT_LOG_PATH", "vanguard_audit.log")

    def write_tamper_evident_entry(self, event_type: str, metrics: Dict[str, Any]) -> None:
        """Writes a locked file entry that proves exactly what happened.

        A failed write raises instead of being dropped, so a missing audit
        record is never silent.
        """
        record = {
            "event": event_type,
            "metrics": metrics,
            "ts": time.time(),
            # Algorithm and key ID are signed along with the event, so they are tamper-evident.
            "signature_algorithm": "hmac-sha256",
            "key_id": self.key_id,
        }
        data_bytes = json.dumps(record, sort_keys=True).encode()
        record["signature"] = hmac.new(self.secret, data_bytes, hashlib.sha256).hexdigest()
        # Created owner-only, and refuses a symlink at the path, so the audit
        # trail cannot be read by other local users or redirected elsewhere.
        flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(self.path, flags, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as log_file:
            log_file.write(json.dumps(record) + "\n")


# ============================================================
# GOVERNANCE & VALIDATION (DIT)
# ============================================================

@register_as_module("GSA_SYNTACTIC_VALIDATOR")
class SyntacticValidationLayer:
    """Checks incoming text for bad words, opinions, or confusing loops."""
    def __init__(self) -> None:
        self.regex_identity = re.compile(r"\b(i|me|my|we|our)\b", re.I)
        self.regex_hedge = re.compile(r"\b(may|might|perhaps|seems)\b", re.I)
        self.forbidden_logic = ["paradox", "recursion"]

    def scrub_and_verify(self, text_body: str) -> Tuple[bool, str]:
        """Removes personal words and fails if it finds dangerous patterns."""
        if any(bad_word in text_body.lower() for bad_word in self.forbidden_logic):
            return False, "PROVENANCE_FAILED"

        scrubbed_text = self.regex_identity.sub("[REDACTED]", text_body)
        if self.regex_hedge.search(scrubbed_text):
            return False, "HEDGING_DETECTED"

        return True, scrubbed_text


# ============================================================
# OPERATIONAL PIPELINE (CYCLE MANAGER)
# ============================================================

@register_as_module("GSA_PIPELINE_CYCLE_MANAGER")
class PipelineCycleManager:
    """The main engine that analyzes numbers and makes safe adjustments."""
    def __init__(self) -> None:
        self.metric_error_history: deque[float] = deque(maxlen=8)
        self.validator = SyntacticValidationLayer()
        self.audit = CryptographicAuditFramework()

    async def process_payload(self, envelope: ContextEnvelope) -> ContextEnvelope:
        """Runs the main calculations and updates the safe boundaries."""
        input_data: SystemInputStructure = envelope.payload_data["input_structure"]
        observed_error: float = envelope.payload_data["observed_error"]

        # 1. Syntactic Check
        is_safe, clean_text = self.validator.scrub_and_verify(input_data.text_content_body)
        if not is_safe:
            envelope.status_string = f"ANATHEMA_STATE: {clean_text}"
            return envelope

        # 2. Metric Analysis
        self.metric_error_history.append(abs(observed_error))
        history_list = list(self.metric_error_history)
        volatility = statistics.stdev(history_list) if len(history_list) > 1 else 0.0

        # 3. Dynamic Bounding & Regime
        regime = "STABLE" if volatility < 10.0 else "UNSTABLE"
        anomaly_score = min(0.98, volatility * 0.05)

        iteration_result = {
            "processed_text": clean_text,
            "regime": regime,
            "anomaly_score": anomaly_score,
            "volatility": volatility
        }

        # 4. Save state and lock
        envelope.session_state_mapping["historical_errors"] = history_list
        envelope.payload_data = iteration_result
        envelope.status_string = "PIPELINE_ITERATION_EXECUTED"

        self.audit.write_tamper_evident_entry("PIPELINE_COMPLETE", iteration_result)
        return envelope


# ============================================================
# UNIVERSAL ADAPTER (THE WRAPPER)
# ============================================================

class GsaUniversalAdapter:
    """The master controller that wraps modules and enforces history tracking."""
    def __init__(self, underlying_module: ComposableLegoModule, chain_key: Optional[bytes] = None) -> None:
        if chain_key is not None and not chain_key:
            raise ValueError("chain_key must be non-empty bytes, or None for an unkeyed chain")
        self._chain_key = resolve_chain_key(chain_key)
        self.module = underlying_module
        self.actor_name = type(underlying_module).__name__

    async def execute_interlock(self, envelope: ContextEnvelope) -> ContextEnvelope:
        """Processes the folder, checks the history, runs the code, and locks it."""
        headers = dict(envelope.header_mapping)
        current_iteration = headers.get("gsa_loop_iteration", 0)
        upstream_hash = headers.get("gsa_interlock_hash", "GENESIS_ANCHOR")

        # Run the enclosed operational payload
        output_envelope = await self.module.process_payload(envelope)

        # Stamp outbound metrics
        next_iteration = current_iteration + 1
        outbound_hash = compute_state_signature(upstream_hash, next_iteration, output_envelope, key=self._chain_key)

        headers["gsa_interlock_hash"] = outbound_hash
        headers["gsa_loop_iteration"] = next_iteration
        headers["gsa_last_actor"] = self.actor_name

        output_envelope.header_mapping = MappingProxyType(headers)
        return output_envelope


# ============================================================
# EXECUTION ENTRY POINT
# ============================================================

async def main() -> None:
    # Set deterministic seed
    os.environ["VANGUARD_RUN_IDENTIFIER"] = "genesis-run-101"

    # Initialize components
    core_pipeline = PipelineCycleManager()
    wrapper_engine = GsaUniversalAdapter(core_pipeline)

    # Construct inbound transaction
    raw_input = SystemInputStructure(
        text_content_body="I check the system parameters for paradox logic.",
        numeric_metric_value=120.0
    )

    initial_envelope = ContextEnvelope(
        payload_data={
            "input_structure": raw_input,
            "observed_error": 4.5
        }
    )

    # Execute through the secure interlock
    final_result = await wrapper_engine.execute_interlock(initial_envelope)

    print(f"Final Status: {final_result.status_string}")
    print(f"Secured Hash: {final_result.header_mapping.get('gsa_interlock_hash')}")


if __name__ == "__main__":
    asyncio.run(main())
