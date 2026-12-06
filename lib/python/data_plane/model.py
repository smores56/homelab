"""Portable contract types for the Nix-free data plane.

These types are deliberately service-independent: a fidelity declaration names
a field a provider cannot preserve faithfully, and nothing here imports
Kubernetes, Nix, or a provider SDK.
"""

from __future__ import annotations

from dataclasses import dataclass

from .errors import ContractError


@dataclass(frozen=True)
class FidelityLimit:
    """A provider or source field that cannot be preserved faithfully."""

    field: str
    reason: str

    def validate(self) -> None:
        if not self.field.strip():
            raise ContractError("fidelity limit has an empty field")
        if not self.reason.strip():
            raise ContractError(f"fidelity limit {self.field!r} has no reason")
