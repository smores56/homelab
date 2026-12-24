"""Behavior tests for the shared websites component's caddy-apply program."""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    shutil.which("bash") is None,
    reason="bash is required to run the websites caddy-apply script",
)


@dataclass
class ApplyEnv:
    repo_root: Path
    root: Path
    stub: Path
    log: Path
    answers: Path
    config: Path
    env_file: Path
    site_root: Path
    site_source: Path
    apply: Path
    env: dict[str, str]

    def run(self, **overrides: str) -> subprocess.CompletedProcess[str]:
        env = dict(self.env)
        env.update(overrides)
        return subprocess.run(
            ["bash", str(self.apply)],
            check=False,
            capture_output=True,
            text=True,
            env=env,
        )

    def answer(self, name: str, code: int, *headers: str) -> None:
        key = f"{name}:443"
        (self.answers / key).write_text(f"{code}\n", encoding="utf-8")
        (self.answers / f"{key}.headers").write_text(
            "".join(f"{line}\n" for line in headers), encoding="utf-8"
        )

    def log_lines(self) -> list[str]:
        return self.log.read_text(encoding="utf-8").splitlines()


def _script(path: Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    path.chmod(0o755)


@pytest.fixture
def apply_env(tmp_path: Path, repo_root: Path) -> ApplyEnv:
    stub = tmp_path / "stub"
    stub.mkdir()
    log = tmp_path / "calls"
    log.write_text("", encoding="utf-8")
    answers = tmp_path / "answers"
    answers.mkdir()
    config = tmp_path / "Caddyfile"
    config.write_text(
        "photos.sammohr.dev {\n\treverse_proxy {$IMMICH_UPSTREAM}\n}\n",
        encoding="utf-8",
    )
    env_file = tmp_path / "edge.env"
    env_file.write_text(
        "EDGE_ACME_EMAIL=acme@example.invalid\nIMMICH_UPSTREAM=https://immich.example.invalid\n",
        encoding="utf-8",
    )
    site_source = tmp_path / "source-site"
    site_root = tmp_path / "installed-site"
    (site_source / "fonts").mkdir(parents=True)
    (site_root / "fonts").mkdir(parents=True)
    source_files = {
        "index.html": b"<!doctype html><title>source</title>\n",
        "favicon.ico": b"\x00\x00\x01\x00\xff\xfe",
        "collage-small.jpg": b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\xff\xd9",
        "collage.jpg": b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\xff\xd9",
        "fonts/work-sans-latin.woff2": b"wOF2\x00\xff\x80\xfe",
    }
    for relative, content in source_files.items():
        (site_source / relative).write_bytes(content)
        mangled = content.decode("utf-8", errors="replace").encode("utf-8")
        (site_root / relative).write_bytes(mangled)
    _script(
        stub / "podman",
        """#!/usr/bin/env bash
printf 'podman %s\\n' "$*" >>"$STUB_LOG"
[[ $1 == run ]] || exit 9
[[ " $* " == *" --rm "* ]] || exit 9
[[ " $* " == *" --network=none "* ]] || exit 9
[[ " $* " == *" --security-opt label=disable "* ]] || exit 9
[[ " $* " == *" --volume $STUB_CONFIG:$STUB_CONFIG:ro "* ]] || exit 9
[[ " $* " == *" --volume $STUB_ENV_FILE:$STUB_ENV_FILE:ro "* ]] || exit 9
[[ " $* " == *" --entrypoint /usr/bin/caddy "* ]] || exit 9
[[ " $* " == *" validate --config $STUB_CONFIG --adapter caddyfile --envfile $STUB_ENV_FILE "* ]] || exit 9
exit "${STUB_VALIDATE_RC:-0}"
""",
    )
    _script(
        stub / "systemctl",
        """#!/usr/bin/env bash
printf 'systemctl %s\\n' "$*" >>"$STUB_LOG"
[[ $1 == restart && $2 == caddy.service ]] || exit 9
exit "${STUB_RESTART_RC:-0}"
""",
    )
    _script(
        stub / "curl",
        """#!/usr/bin/env bash
printf 'curl %s\\n' "$*" >>"$STUB_LOG"
out='' hdr='' url='' name=''
while (($#)); do
    case $1 in
        --output) out=$2; shift 2 ;;
        --dump-header) hdr=$2; shift 2 ;;
        --write-out | --max-time) shift 2 ;;
        --resolve) name=$2; shift 2 ;;
        -*) shift ;;
        *) url=$1; shift ;;
    esac
done
[[ ${url#https://} == "${name%%:*}"/* ]] || exit 9
key=${name%:*}
printf 'body of %s\\n' "$url" >"$out"
: >"$hdr"
[[ -r $STUB_ANSWERS/$key ]] || exit 7
read -r code <"$STUB_ANSWERS/$key"
[[ -r $STUB_ANSWERS/$key.headers ]] && cat "$STUB_ANSWERS/$key.headers" >"$hdr"
printf '%s' "$code"
""",
    )
    env = os.environ.copy()
    env.update(
        {
            "STUB_LOG": str(log),
            "STUB_CONFIG": str(config),
            "STUB_ENV_FILE": str(env_file),
            "STUB_ANSWERS": str(answers),
            "PATH": f"{stub}:{os.environ['PATH']}",
            "PODMAN_BIN": str(stub / "podman"),
            "SYSTEMCTL_BIN": str(stub / "systemctl"),
            "CURL_BIN": str(stub / "curl"),
            "CADDY_IMAGE": "docker.io/library/caddy:2",
            "CADDY_CONFIG": str(config),
            "CADDY_ENV_FILE": str(env_file),
            "CADDY_SITE": str(site_root),
            "CADDY_SITE_SOURCE": str(site_source),
        }
    )
    apply = repo_root / "units/materia/state/components/websites/caddy-apply.sh"
    result = ApplyEnv(
        repo_root=repo_root,
        root=tmp_path,
        stub=stub,
        log=log,
        answers=answers,
        config=config,
        env_file=env_file,
        site_root=site_root,
        site_source=site_source,
        apply=apply,
        env=env,
    )
    return result


def _all_names_answer(env: ApplyEnv) -> None:
    env.answer("photos.sammohr.dev", 200)
    env.answer("opds.sammohr.dev", 401, 'WWW-Authenticate: Basic realm="OPDShelf"')
    env.answer(
        "recovery.sammohr.dev",
        401,
        'WWW-Authenticate: Basic realm="Smores recovery", charset="UTF-8"',
    )
    env.answer("bootstrap.sammohr.dev", 302)
    env.answer("mta-sts.sammohr.dev", 200)
    env.answer("wallpapers.sammohr.dev", 200)
    env.answer("sammohr.dev", 200)
    env.answer(
        "resume.sammohr.dev",
        302,
        "Location: https://github.com/smores56/resume/releases/latest/download/samuel-mohr-resume.pdf",
    )
    env.answer("keyboards.sammohr.dev", 301, "Location: https://github.com/smores56/keyboards")
    env.answer("www.sammohr.dev", 301, "Location: https://sammohr.dev/")


OWNED_NAMES = (
    "sammohr.dev",
    "resume.sammohr.dev",
    "keyboards.sammohr.dev",
    "www.sammohr.dev",
    "bootstrap.sammohr.dev",
    "mta-sts.sammohr.dev",
)


def test_merged_config_validated_loaded_then_proved(apply_env: ApplyEnv) -> None:
    _all_names_answer(apply_env)
    proc = apply_env.run()
    assert proc.returncode == 0, proc.stdout + proc.stderr

    def files(directory: Path) -> dict[str, bytes]:
        return {
            path.relative_to(directory).as_posix(): path.read_bytes()
            for path in sorted(directory.rglob("*"))
            if path.is_file()
        }

    assert files(apply_env.site_root) == files(apply_env.site_source)
    lines = apply_env.log_lines()
    validate_lines = [line for line in lines if line.startswith("podman ") and " validate " in line]
    assert len(validate_lines) == 1
    validate = validate_lines[0]
    assert f"--config {apply_env.config}" in validate
    assert "--adapter caddyfile" in validate
    assert "--envfile" in validate
    assert "--pull=never" not in validate
    assert "--security-opt label=disable" in validate
    assert "systemctl restart caddy.service" in lines
    validate_index = lines.index(validate)
    restart_index = lines.index("systemctl restart caddy.service")
    first_curl = next(index for index, line in enumerate(lines) if line.startswith("curl "))
    assert validate_index < restart_index < first_curl
    for name in OWNED_NAMES:
        assert any(f"--resolve {name}:443:127.0.0.1" in line for line in lines)
    assert any("https://mta-sts.sammohr.dev/.well-known/mta-sts.txt" in line for line in lines)
    assert any("--resolve wallpapers.sammohr.dev:443:127.0.0.1" in line for line in lines)
    output = proc.stdout + proc.stderr
    assert "6 owned names answered" in output
    assert "photos.sammohr.dev 200" in output
    assert "wallpapers.sammohr.dev 200" in output
    assert "cache.sammohr.dev" not in script_and_apply(apply_env)


def test_invalid_config_never_replaces_running(apply_env: ApplyEnv) -> None:
    _all_names_answer(apply_env)
    proc = apply_env.run(STUB_VALIDATE_RC="1")
    assert proc.returncode != 0
    lines = apply_env.log_lines()
    assert not any(line.startswith("systemctl") for line in lines)
    assert not any(line.startswith("curl ") for line in lines)
    assert "does not validate" in proc.stdout + proc.stderr
    assert (apply_env.site_root / "collage-small.jpg").read_bytes() == (
        apply_env.site_source / "collage-small.jpg"
    ).read_bytes()


def test_missing_synced_site_source_fails_before_validation(apply_env: ApplyEnv) -> None:
    _all_names_answer(apply_env)
    shutil.rmtree(apply_env.site_source)
    proc = apply_env.run()
    assert proc.returncode != 0
    assert "cannot restore" in proc.stdout + proc.stderr
    assert not any(line.startswith("podman ") for line in apply_env.log_lines())


def test_load_is_restart_not_reload(apply_env: ApplyEnv) -> None:
    _all_names_answer(apply_env)
    assert apply_env.run().returncode == 0
    assert not any(line.startswith("systemctl reload") for line in apply_env.log_lines())


def test_owned_name_wrong_fails_and_names_itself(apply_env: ApplyEnv) -> None:
    _all_names_answer(apply_env)
    apply_env.answer("sammohr.dev", 502)
    proc = apply_env.run()
    assert proc.returncode != 0
    output = proc.stdout + proc.stderr
    assert "sammohr.dev" in output
    lines = apply_env.log_lines()
    assert any("--resolve resume.sammohr.dev:443:127.0.0.1" in line for line in lines)
    assert any("--resolve mta-sts.sammohr.dev:443:127.0.0.1" in line for line in lines)
    assert "1 of 6 owned names" in output


def test_smortress_upstreams_are_advisory(apply_env: ApplyEnv) -> None:
    _all_names_answer(apply_env)
    apply_env.answer("photos.sammohr.dev", 502)
    apply_env.answer("opds.sammohr.dev", 502)
    apply_env.answer("recovery.sammohr.dev", 502)
    apply_env.answer("wallpapers.sammohr.dev", 502)
    proc = apply_env.run()
    assert proc.returncode == 0, proc.stdout + proc.stderr
    output = proc.stdout + proc.stderr
    assert "photos.sammohr.dev 502" in output
    assert "opds.sammohr.dev 502" in output
    assert "recovery.sammohr.dev 502" in output
    assert "wallpapers.sammohr.dev 502" in output
    for name in ("photos", "opds", "recovery", "wallpapers"):
        lines = apply_env.log_lines()
        assert sum(f"--resolve {name}.sammohr.dev:443:127.0.0.1" in line for line in lines) == 1


def test_advisory_probes_use_short_timeout(apply_env: ApplyEnv) -> None:
    _all_names_answer(apply_env)
    assert apply_env.run().returncode == 0
    lines = apply_env.log_lines()
    for name in ("photos", "opds", "recovery", "wallpapers"):
        assert any(
            f"--max-time 3 --resolve {name}.sammohr.dev:443:127.0.0.1" in line for line in lines
        )


def test_certificate_still_being_issued_is_retried(apply_env: ApplyEnv) -> None:
    _all_names_answer(apply_env)
    _script(
        apply_env.stub / "curl",
        """#!/usr/bin/env bash
printf 'curl %s\\n' "$*" >>"$STUB_LOG"
out='' hdr='' url='' name=''
while (($#)); do
    case $1 in
        --output) out=$2; shift 2 ;;
        --dump-header) hdr=$2; shift 2 ;;
        --write-out | --max-time) shift 2 ;;
        --resolve) name=$2; shift 2 ;;
        -*) shift ;;
        *) url=$1; shift ;;
    esac
done
printf 'body of %s\\n' "$url" >"$out"
: >"$hdr"
key=${name%:*}
if [[ $key == www.sammohr.dev ]]; then
    attempts=$(cat "$STUB_ANSWERS/www.attempt" 2>/dev/null || printf 0)
    if ((attempts < 2)); then
        printf '%s\\n' "$((attempts + 1))" >"$STUB_ANSWERS/www.attempt"
        exit 7
    fi
fi
read -r code <"$STUB_ANSWERS/$key"
[[ -r $STUB_ANSWERS/$key.headers ]] && cat "$STUB_ANSWERS/$key.headers" >"$hdr"
printf '%s' "$code"
""",
    )
    proc = apply_env.run(CADDY_PROBE_RETRY_SECONDS="3")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    output = proc.stdout + proc.stderr
    assert "ok www.sammohr.dev answers the apex redirect (301)" in output
    assert "6 owned names answered" in output


@pytest.mark.parametrize(
    ("name", "code", "header", "fragment"),
    [
        (
            "resume.sammohr.dev",
            302,
            "Location: https://github.com/smores56/other/releases/latest/download/x.pdf",
            "got '302' to 'https://github.com/smores56/other/releases/latest/download/x.pdf'",
        ),
        (
            "keyboards.sammohr.dev",
            301,
            "Location: https://github.com/smores56/other",
            "keyboards.sammohr.dev",
        ),
        ("www.sammohr.dev", 301, "Location: https://sammohr.dev/other", "www.sammohr.dev"),
    ],
)
def test_redirect_location_drift_fails(
    apply_env: ApplyEnv, name: str, code: int, header: str, fragment: str
) -> None:
    _all_names_answer(apply_env)
    apply_env.answer(name, code, header)
    proc = apply_env.run()
    assert proc.returncode != 0
    output = proc.stdout + proc.stderr
    assert name in output
    assert fragment in output


def test_owned_set_excludes_advisory_names(apply_env: ApplyEnv) -> None:
    script = apply_env.apply.read_text(encoding="utf-8")
    for name in ("photos", "opds", "recovery", "wallpapers"):
        assert f"probe_advisory {name}.sammohr.dev" in script
        assert not any(
            line.lstrip().startswith(("expect_status ", "expect_redirect "))
            and f" {name}.sammohr.dev " in line
            for line in script.splitlines()
        )
    for name in (
        "sammohr.dev",
        "resume.sammohr.dev",
        "keyboards.sammohr.dev",
        "www.sammohr.dev",
        "bootstrap.sammohr.dev",
        "mta-sts.sammohr.dev",
    ):
        assert any(
            line.lstrip().startswith(("expect_status ", "expect_redirect ")) and name in line
            for line in script.splitlines()
        )


def script_and_apply(env: ApplyEnv) -> str:
    return env.apply.read_text(encoding="utf-8") + (
        env.repo_root / "units/materia/state/components/gateway/Caddyfile"
    ).read_text(encoding="utf-8")


def test_cache_route_is_gone(apply_env: ApplyEnv) -> None:
    text = script_and_apply(apply_env)
    assert "cache.sammohr.dev" not in text
    assert "CACHE_UPSTREAM" not in text


def test_no_operator_env_has_nothing_to_apply(apply_env: ApplyEnv) -> None:
    apply_env.env_file.unlink()
    proc = apply_env.run()
    assert proc.returncode == 0
    assert not any(line.startswith("podman ") for line in apply_env.log_lines())
    assert "nothing to apply" in proc.stdout + proc.stderr
    assert (apply_env.site_root / "collage-small.jpg").read_bytes() == (
        apply_env.site_source / "collage-small.jpg"
    ).read_bytes()


def test_websites_component_ships_program_and_service(apply_env: ApplyEnv) -> None:
    component = apply_env.repo_root / "units/materia/state/components/websites"
    manifest = (component / "MANIFEST.toml").read_text(encoding="utf-8")
    assert 'Scripts = ["caddy-apply.sh", "websites-cleanup.sh"]' in manifest
    assert 'SetupScript = "caddy-apply.sh"' in manifest
    assert 'CleanupScript = "websites-cleanup.sh"' in manifest
    assert 'Service = "caddy-apply.service"' in manifest
    service = (component / "caddy-apply.service").read_text(encoding="utf-8")
    assert "ExecStart=/var/lib/materia/scripts/caddy-apply.sh" in service
    assert (
        (component / "caddy-apply.sh")
        .read_text(encoding="utf-8")
        .startswith("#!/usr/bin/env bash\n")
    )
    assert not (apply_env.repo_root / "units/hosts/edge/state/sysext").exists()
    containerfile = (apply_env.repo_root / "units/hosts/edge/image/Containerfile").read_text(
        encoding="utf-8"
    )
    assert "units/hosts/edge/state/sysext" not in containerfile
