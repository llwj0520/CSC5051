from src.policies.base import PolicyContext, PolicyOutcome, RecoveryPolicy
from src.policies.baselines import BoundedRepair, NoRecovery, SimpleRetry, TypedErrorFeedback
from src.policies.tvr import TVRPolicy

POLICY_NAMES = ["B0", "B1", "B2", "B3", "TVR", "TVR-noTriage", "TVR-noVerify", "TVR-noFailFast", "TVR+Idem"]


def make_policy(name: str) -> RecoveryPolicy:
    """Factory used by experiment configs. Ablation variants follow exp5 in PROJECT_PLAN §8.1."""
    factories = {
        "B0": NoRecovery,
        "B1": SimpleRetry,
        "B2": TypedErrorFeedback,
        "B3": BoundedRepair,
        "TVR": lambda: TVRPolicy(name="TVR"),
        "TVR-noTriage": lambda: TVRPolicy(triage=False, name="TVR-noTriage"),
        "TVR-noVerify": lambda: TVRPolicy(verify=False, name="TVR-noVerify"),
        "TVR-noFailFast": lambda: TVRPolicy(fail_fast=False, name="TVR-noFailFast"),
        "TVR+Idem": lambda: TVRPolicy(idempotency=True, name="TVR+Idem"),
    }
    if name not in factories:
        raise ValueError(f"unknown policy {name!r}; choose from {POLICY_NAMES}")
    return factories[name]()


__all__ = ["PolicyContext", "PolicyOutcome", "RecoveryPolicy", "make_policy", "POLICY_NAMES",
           "NoRecovery", "SimpleRetry", "TypedErrorFeedback", "BoundedRepair", "TVRPolicy"]
