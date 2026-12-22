"""The expected-thumbprint checker ties the staged signing key to the pin."""

from __future__ import annotations

import subprocess
from pathlib import Path

SIGNING_THP = "9zCJgoh544L7g3JzABp_Ypp0K7s31cYB5Eh1NiuRUVE"
EXCHANGE_THP = "_yhz0I6vSGupRMsRm0iqjyKSgo3LPkeZAwgkBQ7mnKM"
SIGNING_JWK = (
    '{"alg":"ES512","crv":"P-521","d":"ANF04zfIVxNldUi3xBgJnuIxLoXIxkBna13yXHg4AZ6ZAnsUJOjSDEM5ffFE77'
    'LOzQBZAAfV-Z6FFeH9c9GNH15h","key_ops":["sign","verify"],"kty":"EC","x":"AFtTx0lQyEyhofuF5b08vskNAhxTR'
    'wapc1d3DfUSu2QVm2Ug3VPB8RStOkepQ5BHpak12n_vYpe9tXqK30YbM2MI","y":"ARvBXebens3f14B5n2g-4P1F60t0tWK7'
    'exIdSbiPcpHhdH_KulT0kZHKgRlnklDbcZRDLE-0MZOhLjmmLToJtUIy"}'
)
HELPER = Path(__file__).resolve().parents[1] / "state/rootfs/usr/libexec/expected-thumbprint"
EXCHANGE_JWK = (
    '{"alg":"ECMR","crv":"P-521","d":"ACrmjv0t1j3lppaA_xPk8IrgXfHm4uhAXCwm6Co_2anjiW9c2GTxME37TXYR7HD72'
    'nzINRPJ6GjgcoX1WbLgXDSp","key_ops":["deriveKey"],"kty":"EC","x":"AfXhF3hF3iJWcRTca7lrK0Pcp4JoFbnCMvVTs0Nr'
    'SPG5Kj1iHQjzlyL1vckvhNuKEXtFl4iCg0iyTLqNEPtLgK0u","y":"ADuu6MOER_hsrBhNwzXUgA9iAkyzXh3vqv1ZAiwQm7e'
    'kdkXnTA6AFdEwO5gvFqLpRL-cFVhVid6_CAkjntQNzS6v"}'
)


def staged_keys(directory: Path, signing_name: str) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / signing_name).write_text(SIGNING_JWK, encoding="utf-8")
    (directory / f"{EXCHANGE_THP}.jwk").write_text(EXCHANGE_JWK, encoding="utf-8")


def run_thumbprint(keys: Path, expected: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            str(HELPER),
            "--keys-dir",
            str(keys),
            "--expected",
            str(expected),
        ],
        capture_output=True,
        text=True,
        check=False,
    )


def test_thumbprint_check_ties_staged_signing_key_to_expected_file(tmp_path: Path) -> None:
    keys = tmp_path / "keys"
    expected = tmp_path / "expected-thumbprint"
    staged_keys(keys, f"{SIGNING_THP}.jwk")
    expected.write_text(f"{SIGNING_THP}\n", encoding="utf-8")
    proc = run_thumbprint(keys, expected)
    assert proc.returncode == 0, proc.stderr
    assert f"{SIGNING_THP} matches {SIGNING_THP}.jwk" in proc.stdout


def test_thumbprint_check_refuses_a_pin_no_staged_signing_key_carries(tmp_path: Path) -> None:
    keys = tmp_path / "keys"
    expected = tmp_path / "expected-thumbprint"
    staged_keys(keys, f"{SIGNING_THP}.jwk")
    expected.write_text(f"{EXCHANGE_THP}\n", encoding="utf-8")
    proc = run_thumbprint(keys, expected)
    assert proc.returncode != 0
    assert f"advertised signing keys carry {SIGNING_THP}" in proc.stderr


def test_thumbprint_check_refuses_a_key_named_away_from_its_thumbprint(tmp_path: Path) -> None:
    keys = tmp_path / "keys"
    expected = tmp_path / "expected-thumbprint"
    staged_keys(keys, "renamed.jwk")
    expected.write_text(f"{SIGNING_THP}\n", encoding="utf-8")
    proc = run_thumbprint(keys, expected)
    assert proc.returncode != 0
    assert f"renamed.jwk is named renamed but its thumbprint is {SIGNING_THP}" in proc.stderr


def test_thumbprint_check_keeps_a_rotated_key_out_of_the_advert(tmp_path: Path) -> None:
    keys = tmp_path / "keys"
    expected = tmp_path / "expected-thumbprint"
    staged_keys(keys, f".{SIGNING_THP}.jwk")
    expected.write_text(f"{SIGNING_THP}\n", encoding="utf-8")
    proc = run_thumbprint(keys, expected)
    assert proc.returncode != 0
    assert "no advertised signing key" in proc.stderr


def test_thumbprint_check_trims_expected_whitespace(tmp_path: Path) -> None:
    keys = tmp_path / "keys"
    expected = tmp_path / "expected-thumbprint"
    staged_keys(keys, f"{SIGNING_THP}.jwk")
    expected.write_text(f"  {SIGNING_THP}\n\n", encoding="utf-8")
    proc = run_thumbprint(keys, expected)
    assert proc.returncode == 0, proc.stderr


def test_thumbprint_check_refuses_unsupported_or_incomplete_keys(tmp_path: Path) -> None:
    cases = (
        ('{"kty":"OKP"}', "unsupported key type 'OKP'"),
        ('{"kty":"EC","crv":"P-521","x":"a"}', "missing y"),
    )
    for index, (contents, message) in enumerate(cases):
        keys = tmp_path / f"keys-{index}"
        keys.mkdir()
        (keys / f"{SIGNING_THP}.jwk").write_text(contents, encoding="utf-8")
        expected = tmp_path / f"expected-{index}"
        expected.write_text(f"{SIGNING_THP}\n", encoding="utf-8")
        proc = run_thumbprint(keys, expected)
        assert proc.returncode != 0
        assert message in proc.stderr


def test_thumbprint_check_reports_missing_keys_empty_expected_and_bad_json(
    tmp_path: Path,
) -> None:
    expected = tmp_path / "expected-thumbprint"
    expected.write_text(f"{SIGNING_THP}\n", encoding="utf-8")
    empty = tmp_path / "empty-keys"
    empty.mkdir()
    proc = run_thumbprint(empty, expected)
    assert proc.returncode != 0
    assert "no .jwk files" in proc.stderr

    keys = tmp_path / "keys"
    staged_keys(keys, f"{SIGNING_THP}.jwk")
    expected.write_text("\n", encoding="utf-8")
    proc = run_thumbprint(keys, expected)
    assert proc.returncode != 0
    assert "is empty" in proc.stderr

    proc = run_thumbprint(keys, tmp_path / "missing")
    assert proc.returncode != 0
    assert "cannot read" in proc.stderr

    bad = tmp_path / "bad-keys"
    bad.mkdir()
    (bad / "x.jwk").write_text("{not json", encoding="utf-8")
    expected.write_text(f"{SIGNING_THP}\n", encoding="utf-8")
    proc = run_thumbprint(bad, expected)
    assert proc.returncode != 0
    assert "cannot read" in proc.stderr
