"""Portable contract types for the Nix-free data plane.

These types are deliberately service-independent: a fidelity declaration names
a field a provider cannot preserve faithfully, and nothing here imports
Kubernetes, Nix, or a provider SDK.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class FidelityLimit:
    """A provider or source field that cannot be preserved faithfully."""

    field: str
    reason: str
