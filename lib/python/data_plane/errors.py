"""Errors shared by the data-plane libraries.

Every error is a plain exception so the libraries stay stdlib-only and portable
across the local and external planes.
"""

from __future__ import annotations


class DataPlaneError(Exception):
    """Base class for every data-plane failure."""


class ContractError(DataPlaneError):
    """A contract value or declaration does not match its declared shape."""


class ValidationError(DataPlaneError):
    """An input record or manifest does not match the declared schema."""


class AuthenticationError(DataPlaneError):
    """A credential cannot be authenticated: malformed, tampered, or expired."""


class EpochError(DataPlaneError):
    """A log or source epoch changed; the consumer must reconcile."""


class PublishError(DataPlaneError):
    """A replica pass cannot be committed; nothing was published."""


class ManifestError(DataPlaneError):
    """A generated recovery manifest or backup plan is incomplete."""
