"""The static container policy is the one minimal default-allow pull policy."""

from __future__ import annotations

import json
from pathlib import Path

POLICY_DIR = Path("units/platform/state/containers")
POLICY = POLICY_DIR / "policy.json"


def test_static_policy_is_minimal_default_allow(repo_root: Path):
    text = (repo_root / POLICY).read_text(encoding="utf-8")
    parsed = json.loads(text)
    assert parsed == {"default": [{"type": "insecureAcceptAnything"}]}
    for token in ("sigstoreSigned", "signedBy", "keyPath"):
        assert token not in text


def test_signing_and_policy_renderer_artifacts_are_gone(repo_root: Path):
    for relative in (
        "cosign.pub",
        "sysext-verity.pem",
        "render-policy.sh",
        "policy.d",
        "registries.d",
    ):
        assert not (repo_root / POLICY_DIR / relative).exists(), relative
