"""Image and access assertions for the server unit (ported from image.sh)."""

from __future__ import annotations

import re
import tempfile
from pathlib import Path

from .check import Context, Report

CF = "units/hosts/server/image/Containerfile"
ROOTFS = "units/hosts/server/state/rootfs"
SYSTEMD = "units/hosts/server/state/systemd"
IGNITION = "units/hosts/server/state/ignition/smortress.bu"
MATERIA = "units/materia/state/components"


def _update_upgrades_the_deployment(text: str) -> bool:
    return (
        "ExecStart=/usr/bin/bootc upgrade --apply --soft-reboot=auto" in text.splitlines()
        and "skopeo" not in text
        and "bootc switch" not in text
    )


def run(ctx: Context, report: Report) -> None:
    pins = ctx.pins
    ucore = pins.get("UCORE_IMAGE", "")
    report.check(
        "base image tracks a stream tag",
        re.fullmatch(r"[a-z0-9][a-z0-9./_-]*:[A-Za-z0-9][A-Za-z0-9._-]*", ucore) is not None,
        ucore,
    )
    report.check(
        "base image is neither :latest nor digest-pinned",
        bool(ucore) and not ucore.endswith(":latest") and "@sha256:" not in ucore,
        ucore,
    )
    report.check(
        "image repository is set",
        bool(ctx.host_env.get("IMAGE_REPO")),
        ctx.host_env.get("IMAGE_REPO", ""),
    )

    update_unit = "image-update.service"
    update_text = ctx.plane_text(update_unit)
    report.check(
        "the daily update upgrades the deployment it boots",
        _update_upgrades_the_deployment(update_text),
    )
    report.check(
        "the daily update counts its own restart as success",
        "SuccessExitStatus=SIGTERM" in update_text.splitlines(),
    )
    with tempfile.TemporaryDirectory() as fixture_dir:
        fixture = Path(fixture_dir) / "image-update.service"
        fixture.write_text(
            'ExecStart=/bin/sh -c \'digest=$(skopeo inspect --format "{{.Digest}}" '
            "docker://ghcr.io/x/server:latest)'\n",
            encoding="utf-8",
        )
        report.check(
            "a digest-resolving update is refused",
            not _update_upgrades_the_deployment(fixture.read_text()),
        )
    report.check(
        "the daily update lets bootc remount /sysroot",
        "ReadWritePaths=/sysroot" in update_text.splitlines(),
    )
    for pin in (
        "SOPS_SHA256",
        "AGE_SHA256",
        "RESTIC_SHA256",
        "BUTANE_SHA256",
        "COSIGN_SHA256",
    ):
        report.check(
            f"{pin} format",
            bool(re.fullmatch(r"[0-9a-f]{64}", pins.get(pin, ""))),
        )

    report.check("Containerfile takes a base argument", ctx.has("FROM ${BASE_IMAGE}", CF))
    report.check(
        "Containerfile rejects a floating base",
        ctx.has('*:latest) echo "BASE_IMAGE must be a stream tag, not :latest', CF),
    )
    report.check(
        "Containerfile rejects a digest-pinned base",
        ctx.has("BASE_IMAGE must be a stream tag, not a digest", CF),
    )
    report.check(
        "Containerfile requires a tagged base",
        ctx.has("BASE_IMAGE must be a tagged reference", CF),
    )
    report.check("Containerfile takes the resolved base digest", ctx.has("ARG BASE_DIGEST", CF))
    report.check(
        "the image records the base tag",
        ctx.has('org.opencontainers.image.base.name="${BASE_IMAGE}"', CF),
    )
    report.check(
        "the image records the resolved base digest",
        ctx.has('org.opencontainers.image.base.digest="${BASE_DIGEST}"', CF),
    )
    report.check(
        "the build resolves a base digest",
        ctx.has("BASE_DIGEST", "units/tooling/src/homelab/tooling/images.py"),
    )
    report.check(
        "the publish workflow resolves a base digest",
        ctx.has("BASE_DIGEST", ".github/workflows/publish-bootc.yml"),
    )
    pins_program = ctx.text("units/tooling/src/homelab/tooling/pins.py")
    report.check(
        "nothing rewrites a base pin",
        "WRITABLE_PIN_KEYS" not in pins_program
        and "_rewrite_pins" not in pins_program
        and "--write" not in pins_program,
    )
    report.check(
        "Containerfile installs the public key",
        ctx.has(
            "units/platform/state/containers/cosign.pub /etc/pki/containers/homelab.pub",
            CF,
        ),
    )
    report.check(
        "Containerfile leaves Podman's auto-update timer alone",
        ctx.lacks("podman-auto-update.timer", CF),
    )
    report.check(
        "the pre-update snapshot timer is a host-jobs component unit",
        ctx.has('Service = "state-snapshot.timer"', f"{MATERIA}/host-jobs/MANIFEST.toml"),
    )
    report.check(
        "the pre-update snapshot timer starts at boot",
        ctx.has_line(
            "WantedBy=timers.target",
            f"{MATERIA}/host-jobs/state-snapshot.timer",
        ),
    )
    report.check("Containerfile enables the image update timer", ctx.has("image-update.timer", CF))
    report.check(
        "the image installs no Zellij binary or download",
        ctx.lacks("install -m 0755 /tmp/zellij /usr/bin/zellij", CF)
        and ctx.lacks("zellij-x86_64-unknown-linux-musl.tar.gz", CF),
    )
    report.check(
        "the image carries no Zellij pin",
        ctx.lacks("ZELLIJ_VERSION", "units/platform/state/pins.env")
        and ctx.lacks("ZELLIJ_SHA256", "units/platform/state/pins.env"),
    )
    images_py = ctx.text("units/tooling/src/homelab/tooling/images.py")
    report.check(
        "the build passes no Zellij pins",
        '"ZELLIJ_VERSION"' not in images_py and '"ZELLIJ_SHA256"' not in images_py,
    )
    report.check(
        "the image installs no host Syncthing proxy package or configuration",
        ctx.lacks("syncthing-gui.Caddyfile", CF)
        and ctx.lacks("install caddy", CF)
        and not ctx.exists(f"{ROOTFS}/usr/share/homelab/syncthing-gui.Caddyfile")
        and not ctx.exists(f"{SYSTEMD}/selinux-caddy-proxy.service"),
    )
    report.check(
        "the Syncthing GUI proxy runs as a Materia Caddy container on loopback",
        ctx.has_line(
            "Image=docker.io/library/caddy:2", f"{MATERIA}/syncthing/syncthing-gui-proxy.container"
        )
        and ctx.has_line("Network=host", f"{MATERIA}/syncthing/syncthing-gui-proxy.container")
        and ctx.has_line(
            "Volume=/var/lib/materia/components/syncthing/Caddyfile:/etc/caddy/Caddyfile:ro",
            f"{MATERIA}/syncthing/syncthing-gui-proxy.container",
        )
        and ctx.has("bind 127.0.0.1", f"{MATERIA}/syncthing/Caddyfile")
        and ctx.has("http://:8385", f"{MATERIA}/syncthing/Caddyfile")
        and ctx.has("reverse_proxy 127.0.0.1:8384", f"{MATERIA}/syncthing/Caddyfile"),
    )
    report.check(
        "the image installs no host CJK font package or font mount",
        ctx.lacks("google-noto-sans-cjk-vf-fonts", CF)
        and ctx.lacks("fonts-noto", CF)
        and ctx.lacks("Volume=/usr/share/fonts", f"{MATERIA}/agent/browser.container"),
    )
    report.check(
        "the browser container runs the derived signed image with loopback CDP",
        ctx.has_line(
            "Image=ghcr.io/smores56/homelab/browser:latest", f"{MATERIA}/agent/browser.container"
        )
        and ctx.has_line("PublishPort=127.0.0.1:9222:9222", f"{MATERIA}/agent/browser.container"),
    )
    report.check(
        "the derived browser image bakes Noto CJK and proves fontconfig sees it",
        ctx.has("FROM ${BROWSER_BASE_IMAGE}", "units/agents/browser/image/Containerfile")
        and ctx.has("fonts-noto-cjk", "units/agents/browser/image/Containerfile")
        and ctx.has("fc-cache -f", "units/agents/browser/image/Containerfile")
        and ctx.has("fc-list :lang=zh", "units/agents/browser/image/Containerfile"),
    )
    report.check(
        "the agent templates live in the agent component, not the image rootfs",
        all(
            not ctx.exists(f"{ROOTFS}/usr/share/homelab/agent/{name}")
            for name in (
                "AGENTS.md",
                "egress-policy.json",
                "hledger-accounts.json",
                "opencode.json",
                "watch-roots.json",
            )
        )
        and all(
            ctx.nonempty(f"{MATERIA}/agent/templates/{name}")
            for name in (
                "AGENTS.md",
                "egress-policy.json",
                "hledger-accounts.json",
                "opencode.json",
                "watch-roots.json",
            )
        ),
    )
    report.check(
        "the host image carries no git-core package for mirror verification",
        ctx.lacks("git-core", CF),
    )
    report.check(
        "the image ships the shared runtime layer updater",
        ctx.has("COPY units/platform/state/sysext/sysext-update.sh /usr/libexec/sysext-update", CF),
    )
    report.check(
        "the image ships the sysext trust anchor and signed policy",
        ctx.has(
            "COPY units/platform/state/containers/sysext-verity.pem "
            "/usr/lib/verity.d/homelab-sysext.crt",
            CF,
        )
        and ctx.has(
            "COPY units/platform/state/sysext/10-signed.conf "
            "/usr/lib/systemd/system/systemd-sysext.service.d/10-signed.conf",
            CF,
        ),
    )
    report.check(
        "the image ships no terminal user unit sources",
        all(
            not ctx.exists(f"{ROOTFS}/usr/lib/systemd/user/{unit}")
            for unit in ("zellij-main.service", "zellij-main.timer", "zellij-web.service")
        ),
    )
    report.check(
        "the image writes no terminal wants links from tmpfiles",
        not ctx.has_re(
            f"{ROOTFS}/etc/tmpfiles.d/homelab.conf",
            r"^L /etc/systemd/user/.*wants/zellij-",
            flags=re.MULTILINE,
        ),
    )
    report.check(
        "the image enables no terminal unit at build time",
        ctx.lacks("systemctl --global enable zellij-", CF),
    )

    # SELinux build-time store baking.
    report.check(
        "Containerfile asserts semodule for the baked store",
        ctx.has("test -x /usr/bin/semodule", CF),
    )
    report.check(
        "Containerfile asserts semanage for the scripts directory label",
        ctx.has("test -x /usr/bin/semanage", CF),
    )
    report.check(
        "Containerfile refuses a shipped /usr SELinux store",
        ctx.has("test ! -e /usr/etc/selinux", CF),
    )
    report.check(
        "the build bakes homelab into the store at priority 400",
        ctx.has("semodule -N -X 400 -i /usr/share/selinux/homelab/homelab.cil", CF),
    )
    report.check(
        "the build labels no GUI proxy ports in the SELinux store",
        ctx.lacks("semanage port", CF) and ctx.lacks("8384", CF) and ctx.lacks("8385", CF),
    )
    report.check(
        "the build labels the Materia scripts dir bin_t",
        ctx.has("semanage fcontext -N -a -t bin_t '/var/lib/materia/scripts(/.*)?'", CF),
    )
    report.check(
        "the build takes the idempotent add-or-modify fcontext pair",
        ctx.has("semanage fcontext -N -m -t bin_t '/var/lib/materia/scripts(/.*)?'", CF),
    )
    report.check(
        "the build verifies the Materia scripts dir is bin_t",
        ctx.has("semanage fcontext -l | awk", CF),
    )
    tmpfiles = f"{ROOTFS}/etc/tmpfiles.d/homelab.conf"
    report.check(
        "tmpfiles creates the Materia scripts dir",
        ctx.has("d /var/lib/materia/scripts 0755 root root -", tmpfiles),
    )
    report.check(
        "tmpfiles relabels the Materia scripts dir",
        ctx.has("Z /var/lib/materia/scripts - - - -", tmpfiles),
    )
    report.check(
        "the build refreshes the store after baking it", ctx.has("semodule -N --refresh", CF)
    )
    report.check(
        "the build requires a compiled policy.35",
        ctx.has("test -f /etc/selinux/targeted/policy/policy.35", CF),
    )
    report.check(
        "the build verifies homelab at priority 400",
        ctx.has("semodule -lfull | grep -E '^[[:space:]]*400[[:space:]]+homelab", CF),
    )
    report.check(
        "Containerfile masks the vendor bootc update timer",
        ctx.has("bootc-fetch-apply-updates.timer", CF),
    )
    report.check(
        "Containerfile sets the default firewall zone to drop",
        ctx.has("--set-default-zone=drop", CF),
    )

    # Shared Python runtime and workspace venv contracts.
    report.check(
        "Containerfile consumes the shared python-base runtime",
        ctx.has("ARG PYTHON_BASE_IMAGE=ghcr.io/smores56/homelab/python-base:latest", CF)
        and ctx.has("FROM ${PYTHON_BASE_IMAGE} AS python-runtime", CF),
    )
    report.check(
        "Containerfile builds only the tiny boot-helper closure from the frozen workspace lock",
        "uv sync --frozen --package homelab-boot-helper --no-dev --no-editable"
        in ctx.containerfile_text()
        and "--package homelab-server" not in ctx.containerfile_text(),
    )
    report.check(
        "the runtime venv carries no check module and no full tooling package",
        "find /usr/libexec/homelab/venv -name 'check*.py'" in ctx.containerfile_text()
        and "! -e /usr/libexec/homelab/venv/lib/python3.14/site-packages/homelab/tooling"
        in ctx.containerfile_text()
        and "site-packages/homelab/boot_helper" in ctx.containerfile_text(),
    )
    report.check(
        "Containerfile copies the shared runtime and venv into the final image",
        ctx.has(
            "COPY --from=python-runtime /usr/libexec/homelab/python /usr/libexec/homelab/python", CF
        )
        and ctx.has(
            "COPY --from=python-runtime /usr/libexec/homelab/venv /usr/libexec/homelab/venv",
            CF,
        ),
    )
    report.check(
        "Containerfile sets PATH so python3 resolves to the shared runtime",
        ctx.has_line_re(
            CF,
            r"^ENV PATH=/usr/libexec/homelab/venv/bin:/usr/libexec/homelab/python/current/bin",
        ),
    )
    report.check(
        "Containerfile installs no distro python3 package",
        not re.search(r"\b(?:dnf5?|apt-get).*install[^\n]*\bpython3\b", ctx.containerfile_text()),
    )
    report.check(
        "Containerfile ships no loose tooling source tree",
        ctx.lacks("/usr/lib/homelab/tooling-src", CF),
    )
    report.check(
        "Containerfile shims exec the boot-helper CLI from the installed venv",
        ctx.has("exec /usr/libexec/homelab/venv/bin/python -m homelab.boot_helper.cli", CF)
        and ctx.lacks("homelab.tooling.cli", CF)
        and ctx.lacks("PYTHONPATH=/usr/lib/homelab/tooling-src", CF),
    )
    report.check(
        "Containerfile receives the rendered boot plane and policy from the build context",
        ctx.has("COPY .rendered/systemd/ /usr/lib/systemd/system/", CF)
        and ctx.has("COPY .rendered/containers/policy.json /etc/containers/policy.json", CF)
        and ctx.lacks("render_units.py", CF)
        and ctx.lacks("render-policy.sh", CF),
    )
    report.check(
        "no host check module is imported by the image build",
        ctx.lacks("homelab.server.check", CF) and ctx.lacks("homelab.*.check", CF),
    )

    # No Cloudflare SSH route may return.
    report.check("no tunnel connector unit ships", not ctx.exists(f"{SYSTEMD}/cloudflared.service"))
    report.check("the image enables no tunnel connector", ctx.lacks("cloudflared", CF))
    report.check(
        "no release pin installs a tunnel connector",
        ctx.lacks("CLOUDFLARED", "units/platform/state/pins.env"),
    )
    report.check("the build fetches no tunnel connector", ctx.lacks("cloudflared", CF))
    report.check(
        "the build script passes no tunnel connector pin",
        ctx.lacks("CLOUDFLARED", "units/tooling/src/homelab/tooling/images.py"),
    )
    report.check(
        "the central vault carries no tunnel ciphertext key",
        ctx.lacks("cloudflared-tunnel", "units/materia/state/secrets/vault.yml"),
    )
    report.check(
        "the decrypt manifest lists no tunnel ciphertext",
        not any(
            re.match(r"^cloudflared-tunnel\.yaml\s", line)
            for line in ctx.lines(f"{ROOTFS}/usr/share/homelab/secrets.manifest")
        ),
    )
    report.check("no tofu object plans an ssh tunnel", ctx.lacks("ssh_tunnel", "units/tofu/state"))
    report.check(
        "no tofu object routes an ssh hostname",
        not re.search(r'uri\s*=\s*"ssh\.\$\{var\.domain\}"', ctx.search("units/tofu/state")),
    )
    report.check(
        "no ssh service token is authored",
        ctx.lacks('"cloudflare_zero_trust_access_service_token" "ssh"', "units/tofu/state"),
    )

    # sshd policy.
    sshd_dir = f"{ROOTFS}/etc/ssh/sshd_config.d"
    dropins = [path for path in ctx.glob(f"{sshd_dir}/*.conf")]
    report.check("sshd ships exactly one drop-in", len(dropins) == 1, str(dropins))
    dropin = f"{sshd_dir}/05-tailnet-ssh.conf"
    report.check("the drop-in is the tailnet one", ctx.is_file(dropin))
    report.check(
        "sshd leaves the listen addresses at its default",
        not ctx.has_re(dropin, r"^[ \t]*ListenAddress", flags=re.MULTILINE),
    )
    report.check(
        "no address is exempt from the penalty counter",
        ctx.lacks("PerSourcePenaltyExemptList", dropin),
    )
    dropin_directives = ctx.directive_text(dropin)
    report.check(
        "ssh reads the per-user image-shipped key file",
        ctx.has_line("AuthorizedKeysFile /etc/ssh/authorized_keys.d/%u", dropin)
        and "AuthorizedKeysFile /etc/ssh/authorized_keys.d/smores" not in dropin_directives,
    )
    report.check(
        "no authorised keys are delivered through /var",
        "/var/lib/homelab" not in dropin_directives,
    )
    report.check("ssh never accepts a password", ctx.has("PasswordAuthentication no", dropin))
    report.check(
        "ssh never re-enables a password for loopback",
        "PasswordAuthentication yes" not in dropin_directives,
    )
    report.check(
        "keyboard-interactive stays off", ctx.has("KbdInteractiveAuthentication no", dropin)
    )
    report.check(
        "root logs in by key only",
        ctx.has_line("PermitRootLogin prohibit-password", dropin)
        and "PermitRootLogin no" not in dropin_directives
        and "PermitRootLogin yes" not in dropin_directives,
    )
    report.check(
        "exactly smores and root may log in",
        ctx.has_line("AllowUsers smores root", dropin)
        and "AllowUsers smores" not in dropin_directives.splitlines(),
    )
    report.check("no TCP forwarding", ctx.has("AllowTcpForwarding no", dropin))
    report.check("no stream-local forwarding", ctx.has("AllowStreamLocalForwarding no", dropin))
    report.check(
        "agent forwarding is on for the sudo tap", ctx.has("AllowAgentForwarding yes", dropin)
    )
    report.check("no user rc file runs at login", ctx.has("PermitUserRC no", dropin))
    report.check("auth tries are bounded", ctx.has("MaxAuthTries 10", dropin))
    report.check("the grace time is bounded", ctx.has("LoginGraceTime 60", dropin))
    for option in ("verify-required", "touch-required"):
        report.check(
            f"ssh never pins sk signatures to {option}",
            option not in dropin_directives,
        )
    report.check(
        "the loopback block comes last and re-denies passwords",
        _loopback_block_last(ctx.text(dropin)),
    )
    smores_key = "units/platform/state/ssh/authorized-keys.d/smores"
    root_key = "units/platform/state/ssh/authorized-keys.d/warpgate"
    login_re = re.compile(r"^(ssh-ed25519|ecdsa-sha2-nistp384) [A-Za-z0-9+/]+[=]{0,2}(\s.*)?$")
    ed25519_re = re.compile(r"^ssh-ed25519 [A-Za-z0-9+/]+[=]{0,2}(\s.*)?$")
    report.check("the image ships the smores key file", ctx.nonempty(smores_key))
    report.check("the image ships the Warpgate root key file", ctx.nonempty(root_key))
    if ctx.nonempty(smores_key) and ctx.nonempty(root_key):
        smores_lines = ctx.lines(smores_key)
        root_lines = ctx.lines(root_key)
        report.check(
            "the smores key file carries only login key lines",
            bool(smores_lines) and all(login_re.match(line) for line in smores_lines),
        )
        report.check(
            "the smores set is one key",
            sum(1 for line in smores_lines if login_re.match(line)) == 1,
        )
        report.check("the smores key file carries no FIDO handle", ctx.lacks("sk-", smores_key))
        report.check(
            "the Warpgate root key file is one OpenSSH Ed25519 public-key line",
            len(root_lines) == 1 and ed25519_re.match(root_lines[0]) is not None,
        )
        report.check(
            "the root key file carries no private key material",
            "PRIVATE KEY" not in ctx.text(root_key),
        )
        report.check(
            "the root key file is distinct from the smores key file",
            ctx.text(root_key) != ctx.text(smores_key),
        )
    else:
        report.check("the smores key file carries only login key lines", False)
        report.check("the smores set is one key", False)
        report.check("the smores key file carries no FIDO handle", False)
        report.check("the Warpgate root key file is one OpenSSH Ed25519 public-key line", False)
        report.check("the root key file carries no private key material", False)
        report.check("the root key file is distinct from the smores key file", False)
    report.check(
        "the image installs the smores key from the shared root",
        ctx.has(
            "COPY units/platform/state/ssh/authorized-keys.d/smores /etc/ssh/authorized_keys.d/smores",
            CF,
        ),
    )
    report.check(
        "the image installs the Warpgate key as root's authorized key",
        ctx.has(
            "COPY units/platform/state/ssh/authorized-keys.d/warpgate /etc/ssh/authorized_keys.d/root",
            CF,
        ),
    )
    report.check(
        "root does not share the smores authorized key file",
        not ctx.has(
            "COPY units/platform/state/ssh/authorized-keys.d/smores /etc/ssh/authorized_keys.d/root",
            CF,
        ),
    )
    report.check(
        "the build compares the root key with the shared Warpgate public key",
        ctx.has("cmp -s /run/warpgate.pub /etc/ssh/authorized_keys.d/root", CF),
    )
    report.check(
        "the build refuses empty key files",
        ctx.has("test -s /etc/ssh/authorized_keys.d/smores", CF)
        and ctx.has("test -s /etc/ssh/authorized_keys.d/root", CF),
    )
    report.check(
        "the build refuses a FIDO handle in both key files",
        ctx.has("! grep -q 'sk-ssh-ed25519' /etc/ssh/authorized_keys.d/smores", CF)
        and ctx.has("! grep -q 'sk-ssh-ed25519' /etc/ssh/authorized_keys.d/root", CF),
    )
    report.check(
        "the build checks the effective per-user sshd policy",
        ctx.has(
            "awk '{ print tolower($0) }' | grep -qxE 'permitrootlogin (prohibit-password|without-password)'",
            CF,
        )
        and ctx.has(
            'allowusers=$(sshd -T -o HostKey="$tmp/hostkey" -C user=root,host=localhost,addr=127.0.0.1 | awk \'tolower($1) == "allowusers" { print tolower($2) }\' | sort | paste -sd, -)',
            CF,
        )
        and ctx.has('test "$allowusers" = "root,smores"', CF)
        and ctx.has(
            "awk '{ print tolower($0) }' | grep -qx 'authorizedkeysfile /etc/ssh/authorized_keys.d/%u'",
            CF,
        ),
    )
    report.check(
        "ignition no longer writes an authorised-keys file",
        ctx.lacks("path: /var/lib/homelab/.ssh", IGNITION),
    )
    report.check(
        "the Ignition key source is gone",
        not ctx.exists("units/hosts/server/state/ignition/authorized-keys"),
    )
    report.check(
        "the state directory keeps its traversal mode",
        ctx.has("d /var/lib/homelab 0711 root root -", tmpfiles),
    )
    report.check(
        "the enrollment unit creates the state directory at the same mode",
        ctx.plane_has("tailscale-up.service", "install -d -m 0711 /var/lib/homelab"),
    )
    sk_excludes = [
        "units/hosts/server/src/homelab/server/**",
        "units/hosts/server/tests/**",
        f"{ROOTFS}/etc/ssh/sudo_authorized_keys",
        "units/dotfiles/**",
    ]
    report.check(
        "no sk- handle is committed anywhere but the sudo key file",
        not ctx.git_grep_exists(["sk-ssh-ed25519@openssh.com"], excludes=sk_excludes),
    )

    # Tailscale SSH off.
    tailscale_off = f"{SYSTEMD}/tailscale-ssh-off.service"
    report.check(
        "enrollment no longer asks for Tailscale SSH",
        ctx.plane_has("tailscale-up.service", "tailscale up --hostname=smortress"),
    )
    report.check(
        "enrollment never passes --ssh",
        not re.search(
            r"--ssh([= ]|$)",
            "".join(
                line
                for line in ctx.plane_text("tailscale-up.service").splitlines(keepends=True)
                if not line.lstrip().startswith("#")
            ),
        ),
    )
    enrollment_lines = ctx.plane_text("tailscale-up.service").splitlines()
    marker_line = next(
        (
            index
            for index, line in enumerate(enrollment_lines, 1)
            if "ExecStart=/usr/bin/touch /var/lib/homelab/tailscale-enrolled" in line
        ),
        None,
    )
    lockdown_line = next(
        (
            index
            for index, line in enumerate(enrollment_lines, 1)
            if "ExecStart=/usr/libexec/access-lockdown" in line
        ),
        None,
    )
    report.check(
        "the enrollment marker is written after the LAN is closed",
        marker_line is not None and lockdown_line is not None and marker_line > lockdown_line,
    )
    report.check(
        "a unit re-asserts the preference at boot",
        ctx.has("ExecStart=/usr/bin/tailscale set --ssh=false", tailscale_off),
    )
    report.check(
        "the preference is re-asserted after tailscaled starts",
        ctx.has_line_re(tailscale_off, r"^Requires=tailscaled\.service"),
    )
    report.check(
        "the preference is re-asserted after enrollment",
        ctx.has_line_re(tailscale_off, r"^After=.*tailscale-up\.service"),
    )
    report.check(
        "the preference is not set before there is a state file",
        ctx.has("ConditionPathExists=/var/lib/tailscale/tailscaled.state", tailscale_off),
    )
    report.check("image enables the preference unit", ctx.has("tailscale-ssh-off.service", CF))
    report.check(
        "the preference unit only ever disables Tailscale SSH",
        not ctx.has_line_re(
            tailscale_off,
            r"^ExecStart=.*tailscale (up|set).*--ssh(=true)?([ \t]|$)",
        ),
    )

    # sudo gate.
    pam_sudo = f"{ROOTFS}/etc/pam.d/sudo"
    expected_pam = """auth required pam_faillock.so preauth deny=5 unlock_time=300
auth [success=2 default=ignore] libpam_rssh.so auth_key_file=/etc/ssh/sudo_authorized_keys cue
auth [success=1 default=ignore] pam_unix.so try_first_pass
auth [default=die] pam_faillock.so authfail deny=5 unlock_time=300
auth sufficient pam_faillock.so authsucc deny=5 unlock_time=300
account include system-auth
password include system-auth
session optional pam_keyinit.so revoke
session required pam_limits.so
session include system-auth"""
    actual_pam_lines = []
    for line in ctx.lines(pam_sudo):
        if line.lstrip().startswith("#") or not line.strip():
            continue
        actual_pam_lines.append(re.sub(r"\s+", " ", line).strip())
    report.check(
        "the sudo stack is the reviewed ten rows in order",
        "\n".join(actual_pam_lines) == expected_pam,
        ";".join(actual_pam_lines),
    )
    report.check(
        "the touch is checked against the sudo key file",
        ctx.has("auth_key_file=/etc/ssh/sudo_authorized_keys", pam_sudo),
    )
    report.check(
        "the touch row jumps to authsucc instead of terminating",
        ctx.has_line_re(pam_sudo, r"^auth[ \t]+\[success=2 default=ignore\][ \t]+libpam_rssh\.so"),
    )
    report.check(
        "the password row jumps to authsucc too",
        ctx.has_line_re(pam_sudo, r"^auth[ \t]+\[success=1 default=ignore\][ \t]+pam_unix\.so"),
    )
    report.check("no console break-glass row remains", ctx.lacks("pam_succeed_if", pam_sudo))
    report.check(
        "the build deletes the base's NOPASSWD grant",
        ctx.has("rm -f /etc/sudoers.d/coreos-sudo-group", CF),
    )
    report.check(
        "the NOPASSWD guard still inspects the finished tree",
        ctx.has("grep -rhvE '^[[:space:]]*#' /etc/sudoers /etc/sudoers.d", CF),
    )
    report.check(
        "the agent socket is kept for pam_rssh",
        ctx.has(
            'Defaults env_keep += "SSH_AUTH_SOCK"', "units/platform/state/sudoers/11-agent-socket"
        ),
    )
    env_keep_files = (
        ctx.text("units/platform/state/sudoers/10-human-gate")
        + "\n"
        + ctx.text("units/platform/state/sudoers/11-agent-socket")
    )
    report.check(
        "no other variable is kept across the sudo boundary",
        sum(1 for line in env_keep_files.splitlines() if line.startswith("Defaults env_keep")) == 1,
    )
    report.check("the PIN database is gone from the stack", ctx.lacks("pam_userdb", pam_sudo))
    report.check(
        "the account phase is still declared",
        ctx.has_line_re(pam_sudo, r"^account[ \t]+include[ \t]+system-auth$"),
    )
    report.check(
        "the password phase is still declared",
        ctx.has_line_re(pam_sudo, r"^password[ \t]+include[ \t]+system-auth$"),
    )
    report.check(
        "the session phase is still declared",
        ctx.has_line_re(pam_sudo, r"^session[ \t]+include[ \t]+system-auth$"),
    )
    report.check(
        "the only login account is smores",
        ctx.has_line_re(IGNITION, r"^[ \t]*- name: smores$"),
    )
    expected_sudoers = (
        "Defaults timestamp_timeout=30\n"
        "Defaults timestamp_type=tty\n"
        "Defaults log_subcmds\n"
        'Defaults env_keep += "SSH_AUTH_SOCK"'
    )
    actual_sudoers = [
        line
        for path in (
            "units/platform/state/sudoers/10-human-gate",
            "units/platform/state/sudoers/11-agent-socket",
        )
        for line in ctx.lines(path)
        if re.match(r"^Defaults[ \t]", line)
    ]
    report.check(
        "the sudoers gate is the reviewed four defaults in order",
        "\n".join(actual_sudoers) == expected_sudoers,
        ";".join(actual_sudoers),
    )
    report.check(
        "the image installs the pair from lib",
        ctx.has(
            "COPY units/platform/state/sudoers/10-human-gate "
            "units/platform/state/sudoers/11-agent-socket "
            "units/platform/state/sudoers/20-sops-env",
            CF,
        ),
    )
    report.check(
        "the sudoers drop-in is installed 0440",
        ctx.has(
            "chmod 0440 /etc/sudoers.d/10-human-gate "
            "/etc/sudoers.d/11-agent-socket /etc/sudoers.d/20-sops-env",
            CF,
        ),
    )
    report.check(
        "the sudoers drop-in is parsed at build time",
        ctx.has("visudo -cf /etc/sudoers.d/10-human-gate", CF),
    )
    report.check(
        "the agent-socket keep is parsed at build time",
        ctx.has("visudo -cf /etc/sudoers.d/11-agent-socket", CF),
    )
    report.check(
        "the sops env drop-in is parsed at build time",
        ctx.has("visudo -cf /etc/sudoers.d/20-sops-env", CF),
    )
    report.check(
        "the sops env drop-in drops every identity source",
        ctx.has_line_re("units/platform/state/sudoers/20-sops-env", r"^Defaults env_delete \+= "),
    )
    report.check(
        "the build fails on a NOPASSWD grant",
        ctx.has(
            "! grep -rhvE '^[[:space:]]*#' /etc/sudoers /etc/sudoers.d | grep -q 'NOPASSWD'",
            CF,
        ),
    )
    report.check(
        "the sshd configuration is parsed at build time", ctx.has("sshd -t -o HostKey=", CF)
    )
    report.check("the image builds pam_rssh in a build stage", ctx.has("AS sudo-build", CF))
    report.check(
        "the build pins a pam_rssh tag",
        ctx.has("PAM_RSSH_VERSION", "units/platform/state/pins.env"),
    )
    report.check(
        "PAM_RSSH_COMMIT format",
        bool(re.fullmatch(r"[0-9a-f]{40}", pins.get("PAM_RSSH_COMMIT", ""))),
    )
    report.check("the build refuses a retagged release", ctx.has("rev-parse HEAD^{commit}", CF))
    report.check("the build takes the agent submodule", ctx.has("--recurse-submodules", CF))
    report.check(
        "the build uses the committed lockfile", ctx.has("cargo build --release --locked", CF)
    )
    report.check(
        "the build installs the build dependencies", ctx.has("openssl-devel pam-devel", CF)
    )
    report.check(
        "the module lands where PAM loads it", ctx.has("/usr/lib64/security/libpam_rssh.so", CF)
    )
    report.check(
        "the build fails if libpam_rssh is missing",
        ctx.has("test -f /usr/lib64/security/libpam_rssh.so", CF),
    )
    report.check(
        "the build fails if the failure counter is missing",
        ctx.has("test -f /usr/lib64/security/pam_faillock.so", CF),
    )
    report.check(
        "the build fails if the password fallback is missing",
        ctx.has("test -f /usr/lib64/security/pam_unix.so", CF),
    )
    report.check("no package installs pam_oath", ctx.lacks("install pam_oath", CF))
    report.check(
        "the build fails if the OATH module is present",
        ctx.has("! test -f /usr/lib64/security/pam_oath.so", CF),
    )
    report.check("no pam_userdb assert remains", ctx.lacks("pam_userdb", CF))
    report.check("no gdbmtool assert remains", ctx.lacks("gdbmtool", CF))
    report.check(
        "tmpfiles no longer creates a sudo usersfile directory",
        ctx.lacks("/var/lib/homelab/sudo", tmpfiles),
    )

    # Every image reference the host runs is a table row.
    def app_refs_ok(files: list[Path]) -> bool:
        for file in files:
            for line in ctx.text(file).splitlines():
                match = re.match(r"^Image=(.*)$", line) or re.match(
                    r"^Environment=[A-Z][A-Z0-9_]*_IMAGE=(.*)$", line
                )
                if not match:
                    continue
                if (
                    ctx.tooling("quadlet-images", "app-image-matches", match.group(1)).returncode
                    != 0
                ):
                    return False
        return True

    component_files = [
        *ctx.glob(f"{MATERIA}/*/*.container"),
        *ctx.glob(f"{MATERIA}/*/*.service"),
        *ctx.glob(f"{SYSTEMD}/*.service"),
        *ctx.glob(f"{SYSTEMD}/*.service.d/*.conf"),
    ]
    report.check(
        "every image reference the host runs is in the table", app_refs_ok(component_files)
    )
    with tempfile.TemporaryDirectory() as fixture_dir:
        fixture = Path(fixture_dir) / "pinned.container"
        fixture.write_text(
            "Image=ghcr.io/smores56/homelab/immich-server@sha256:" + "a" * 64 + "\n",
            encoding="utf-8",
        )
        report.check("a digest-pinned application image is refused", not app_refs_ok([fixture]))
        upstream = Path(fixture_dir) / "upstream.service"
        upstream.write_text(
            "Environment=RESTICPROFILE_IMAGE=docker.io/creativeprojects/resticprofile:0.34.0\n",
            encoding="utf-8",
        )
        report.check("an off-table application reference is refused", not app_refs_ok([upstream]))

    # Sysext release derivation stays declared rather than hand-written.
    build_sh = ctx.text("units/platform/state/sysext/build.sh")
    sysext_ok = True
    if build_sh or ctx.exists(".github/workflows/publish-sysext.yml"):
        sysext_ok = (
            "--release-image" in build_sh
            and "extension-release.d/$LAYER_EXTENSION_RELEASE" in build_sh
            and "SYSEXT_VERSION_ID" not in ctx.search("units/platform/state/hosts.d")
            and ctx.has('--release-image "$RELEASE"', ".github/workflows/publish-sysext.yml")
        )
    report.check("the extension release is derived from the payload's release image", sysext_ok)


def _loopback_block_last(text: str) -> bool:
    in_block = False
    collected: list[str] = []
    for line in text.splitlines():
        if re.match(r"^[ \t]*(#|$)", line):
            continue
        if re.match(r"^Match Address 127\.0\.0\.1,::1$", line):
            in_block = True
            continue
        if in_block:
            collected.append(line)
    return "".join("".join(collected).split()) == "PasswordAuthenticationno"
