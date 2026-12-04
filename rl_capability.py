"""The rl capability contract, owned by GSA-815.

The kernel is domain-blind; a reward signal for a learner is this
application's business. Importing this module registers the capability
with the kernel's validator (cassette_capabilities.CAPABILITIES) so a
cassette that declares "rl" still validates. Registration is
idempotent: against a kernel that still ships its own copy, the
kernel's entry is left in place.

CAPABILITY_RL is defined here, not imported from the kernel, so this
module keeps working once the kernel stops declaring "rl" (ledger
DR-G4-020). The string is the same, because it rides in ledger
snapshots.
"""
from abc import ABC, abstractmethod
from typing import Dict, Tuple

from cassette_capabilities import CAPABILITIES, PARAMETER_OWNERS

# Manifest name: a stable string, it rides in ledger snapshots.
CAPABILITY_RL = "rl"


class ReinforcementLearning(ABC):
    """Contract for domains that train against a reward signal."""

    NAME = CAPABILITY_RL
    REQUIRED_PARAMETERS: Dict[str, str] = {}
    REQUIRED_METHODS: Tuple[str, ...] = ("compute_reward",)

    @abstractmethod
    def compute_reward(self, outcome: Dict) -> float:
        """RL reward signal for this domain."""


def register() -> None:
    """Make the kernel's validator know this capability. Safe to repeat."""
    CAPABILITIES.setdefault(ReinforcementLearning.NAME, ReinforcementLearning)
    for param in ReinforcementLearning.REQUIRED_PARAMETERS:
        PARAMETER_OWNERS.setdefault(param, ReinforcementLearning.NAME)


register()
