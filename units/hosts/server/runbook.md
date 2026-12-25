# Server runbook

Operator steps for `smortress`, in order: install, GitHub secrets, rotation,
deploy, applications and agents, recovery, tailnet access. Run one procedure to
completion and record the date and operator.

## 1. Install the server from the image

### 1.1 Preflight

**The install wipes the target disk.** A line that does not print what its
comment says stops the install.

```sh
tang_url=$(cat units/hosts/server/state/ignition/operator/tang-url 2>/dev/null \
  || printf '%s\n' http://10.0.0.193:80)          # P1: Tang serves the bound key
curl -sS -m5 -o /tmp/tang-adv.json "$tang_url/adv"
served=$(jose fmt -j /tmp/tang-adv.json -g payload -y -o - \
  | jose jwk thp -i - -a S256 | head -n1)
printf 'served: %s\npinned: %s\n' "$served" "$(cat units/hosts/server/state/ignition/operator/tang-thumbprint)"
rm -f /tmp/tang-adv.json                            # both thumbprints must match
ls -l /dev/tpmrm0                                   # P2: TPM2 present
cat /sys/class/tpm/tpm0/tpm_version_major
export SOPS_AGE_KEY_FILE=/path/to/admin-keys.txt    # P3: kit decrypts (expect $6$)
sops --decrypt --extract '["hosts"]["server"]["smores"]["password_hash"]' units/materia/state/secrets/vault.yml | cut -c1-3
disk=$(cat units/hosts/server/state/ignition/operator/disk)                  # P4: the 980
lsblk -dno MODEL,SIZE,TRAN "$disk"
lsblk -bno SIZE "$disk"
lsblk -rno MOUNTPOINTS "$disk" | grep -c .
grep -qxF 'ghcr.io/smores56/homelab/server:latest' units/hosts/server/state/ignition/operator/derived-image \
  && echo tracking-latest                           # P5: tracked tag
ip -o link show | awk '$2 != "lo:" {print $2, $9}'  # P6: from live media
ip -4 route get 10.0.0.193                          # wired UP, route, 200
curl -sS -m5 -o /dev/null -w '%{http_code}\n' http://10.0.0.193:80/adv
```

P4 expects a `/dev/disk/by-id/nvme-…` path, a MODEL containing `980`, `931.5G`,
`nvme`, `1000204886016` bytes and `0` mounts. P6 expects a wired link `UP`, a
route and an answer of `200`. Have the kit ready: both LUKS passphrases, the
admin age identity and the server SSH host key (`docs/recovery-kit.md`). The
console is the only way to enter a LUKS passphrase.

### 1.2 Build and publish the image

The repository workflow builds and publishes; no signing key or secret is
staged. Record the published tag in the operator directory:

```sh
gh workflow run publish.yml
gh run watch "$(gh run list --workflow publish.yml --limit 1 --json databaseId --jq '.[0].databaseId')"
read -r ref     # the `pin: ` line from the run summary
printf '%s\n' "$ref" >units/hosts/server/state/ignition/operator/derived-image
```

### 1.3 Stage the operator values

`units/hosts/server/state/ignition/operator/` is gitignored. No secret enters
Ignition or the installer media; recovery passphrases are not staged for
rendering.

```sh
install -d -m 0700 units/hosts/server/state/ignition/operator /tmp/homelab-kit
install -m 0644 "$HOME/.ssh/id_ed25519.pub" units/hosts/server/state/ignition/operator/ssh_authorized_keys
( umask 077
  openssl rand -base64 48 >/tmp/homelab-kit/root-recovery-passphrase
  openssl rand -base64 48 >/tmp/homelab-kit/data-recovery-passphrase
)
curl -sf "$(cat units/hosts/server/state/ignition/operator/tang-url 2>/dev/null \
  || printf '%s\n' http://10.0.0.193:80)/adv" >/tmp/tang-adv.json
jose fmt -j /tmp/tang-adv.json -g payload -y -o - \
  | jose jwk thp -i - -a S256 | head -n1 >units/hosts/server/state/ignition/operator/tang-thumbprint
chmod 0600 units/hosts/server/state/ignition/operator/tang-thumbprint
rm -f /tmp/tang-adv.json
read -r disk     # /dev/disk/by-id path of the 931.5G 980
printf '%s\n' "$disk" >units/hosts/server/state/ignition/operator/disk
shred -u /tmp/homelab-kit/root-recovery-passphrase \
  /tmp/homelab-kit/data-recovery-passphrase
rmdir /tmp/homelab-kit
```

The account hash (`hosts.server.smores.password_hash`) and other boot-only
leaves live in `units/materia/state/secrets/vault.yml`. Project them into the
host-staged age bundle before rendering Ignition:

```sh
export SOPS_AGE_KEY_FILE=/path/to/admin-keys.txt
uv run --locked --all-packages homelab-tooling boot-secrets render
stat -c '%a %n' units/hosts/server/state/ignition/operator/boot-secrets   # 600
```

`boot-secrets render` decrypts only indexed `hosts.server` leaves, encrypts to
the canonical machine recipient, refuses overwrite without `--force`, and never
prints values. `render-ignition` embeds that ciphertext at
`/var/lib/homelab/boot-secrets` (`0600` root), so no vault, index or plaintext
enters the installer or image.

### 1.4 Render Ignition and install

```sh
export SOPS_AGE_KEY_FILE=/path/to/admin-keys.txt
uv run --locked --all-packages homelab-tooling render-ignition --check
uv run --locked --all-packages homelab-tooling render-ignition
stat -c '%a %n' units/hosts/server/state/ignition/smortress.ign
jq -r '.storage.luks | map(.name) | join(",")' units/hosts/server/state/ignition/smortress.ign
jq -r '.storage.luks | map(has("keyFile")) | join(",")' units/hosts/server/state/ignition/smortress.ign
jq -r '.storage.luks | map(.clevis.threshold) | join(",")' units/hosts/server/state/ignition/smortress.ign
jq -r '.passwd.users[] | select(.name == "smores") | .homeDir' units/hosts/server/state/ignition/smortress.ign
test "$(jq -r '.passwd.users[] | select(.name == "smores") | .homeDir' units/hosts/server/state/ignition/smortress.ign)" \
  = "/var/home/smores" \
  && echo smores-homeDir-matches-layout
```

Expect `root`, `false`, `2`, `/var/home/smores` and
`smores-homeDir-matches-layout`. Keep the rendered file `0600` and remove it
afterwards; it carries the account password hash.

Write the live media (Fedora CoreOS live matching the tag in
`units/platform/state/pins.env`), verify the read-back hash, then install:

```sh
iso=$(ls "$HOME"/Downloads/fedora-coreos-*-live.x86_64.iso | tail -n1)
expected=$(grep -oE '[0-9a-f]{64}' "${iso}.sha256" | head -n1)
test "$expected" = "$(sha256sum "$iso" | cut -d' ' -f1)" && echo iso-matches-published-sha256
read -r media    # /dev/disk/by-id/usb- path, never the 980
case "$media" in /dev/disk/by-id/usb-*) ;; *) echo "not a usb by-id path" >&2; exit 1 ;; esac
sudo dd if="$iso" of="$media" bs=4M status=progress oflag=direct
sudo head -c "$(stat -c %s "$iso")" "$media" | sha256sum
sudo coreos-installer install "$(cat units/hosts/server/state/ignition/operator/disk)" \
  --ignition-file units/hosts/server/state/ignition/smortress.ign \
  --append-karg ip=dhcp --append-karg rd.neednet=1
sudo systemctl reboot
```

After install, check partitions and that no data mapper exists yet:

```sh
lsblk -o NAME,SIZE,PARTLABEL "$(cat units/hosts/server/state/ignition/operator/disk)"
sudo blkid /dev/disk/by-partlabel/luks-root 2>/dev/null; echo "blkid exit $?"
```

Expect `p1` `BIOS-BOOT`, `p2` `EFI-SYSTEM`, `p3` `boot`, `p4`, and `blkid exit
2`: no `luks-root` label and no `p5`.

### 1.5 The first boot: prove the transition

```sh
sudo bootc status
sudo bootc upgrade --check
uv run --locked --all-packages homelab-tooling verify-image "$(cat units/hosts/server/state/ignition/operator/derived-image)"
```

Expect the booted deployment to name `server:latest` and `verify-image` to
print `verified <ref>`. From a fresh owner login prove the passwd record,
session `HOME` and refresh state:

```sh
getent passwd smores | cut -d: -f6
echo "$HOME"
systemctl --user show-environment | grep '^HOME='
mise bootstrap --prune-dotfiles --yes
find "$HOME" -type l -lname '/home/smores/*' -print
```

Expect `/var/home/smores`, `HOME=/var/home/smores`, and no stale links.

The image ships the boot contract, host units, storage, secret decryption,
tailnet, greenboot, update units and Materia controller. Application runtime
workloads — collectors, backup services/timers, Serve reconciler, Immich dump,
GitHub capture and workload Quadlets — are native Materia state under
published at the root of the `state` branch, applied by `materia-update.service`. There is no
first-boot layer fetch:

```sh
systemctl list-timers 'mbsync.timer' 'vdirsyncer.timer' 'finance.timer' \
  'ffsclient-history.timer' --all --no-pager
systemctl is-active tailscale-serve.service
```

### 1.6 Add the offline recovery passphrases

**Do not reboot before this finishes: root has no passphrase keyslot yet, and
this is the only way in when Tang is unreachable and TPM is gone.** The Clevis
slot is recovered from the running host and destroyed immediately:

```sh
slot=$(sudo clevis luks list -d /dev/disk/by-partlabel/root | awk -F: 'NR==1 {print $1}')
test -n "$slot"
sudo sh -c "clevis luks pass -d /dev/disk/by-partlabel/root -s $slot >/run/root-clevis.key && chmod 0400 /run/root-clevis.key"
sudo test -s /run/root-clevis.key
sudo cryptsetup luksAddKey --key-file /run/root-clevis.key /dev/disk/by-partlabel/root
sudo shred -u /run/root-clevis.key
sudo cryptsetup luksAddKey --key-file /etc/luks/data /dev/disk/by-partlabel/luks-data
```

```sh
sudo cryptsetup open --test-passphrase /dev/disk/by-partlabel/root
sudo cryptsetup open --test-passphrase /dev/disk/by-partlabel/luks-data
sudo cryptsetup luksDump /dev/disk/by-partlabel/root \
  | grep -cE '^[[:space:]]*[0-9]+: luks2'          # 2: Clevis plus passphrase
sudo cryptsetup luksDump /dev/disk/by-partlabel/luks-data \
  | grep -cE '^[[:space:]]*[0-9]+: luks2'          # 2: key file plus passphrase
```

Prove console recovery: power off, unplug the wired NIC so the sss threshold
cannot be met, and boot. systemd asks for the root passphrase, and data opens
from `/etc/luks/data` without a second prompt (`cryptsetup status data` →
`active`, pool → `ONLINE`). Repeat the initramfs check after every kernel
update:

```sh
sudo lsinitrd /boot/ostree/*/initramfs-*.img | grep -E '/etc/luks|/etc/crypttab' || true
```

### 1.7 Stage the age identity and prove the decrypt unit

Ignition staged the encrypted boot bundle at `/var/lib/homelab/boot-secrets`.
Stage the unwrapped `AGE-SECRET-KEY-…` machine identity root-only from the kit:

```sh
sudo stat -c '%a %U:%G %n' /var/lib/homelab/boot-secrets   # 600 root:root
sudo install -d -m 0700 -o root -g root /var/lib/homelab/age
sudo install -m 0600 -o root -g root /path/to/kit-age-identity \
  /var/lib/homelab/age/keys.txt
sudo systemctl restart sops-decrypt.service
sudo test -s /run/homelab/secrets/notifications.yaml &&
  sudo test -s /run/homelab/secrets/smores-password-hash.yaml && echo decrypt-ok
```

`sops-decrypt` reads `/var/lib/homelab/boot-secrets` and
`/usr/share/homelab/secrets.manifest`, decrypts with that identity, and writes
only `notifications.yaml` and `smores-password-hash.yaml` under
`/run/homelab/secrets` with `root:root 0400`. A missing key, bundle or manifest
or a bundle/manifest mismatch fails closed. The Restic and R2 runtime files are
rendered separately by the smortress-only `backup-secrets-render.service`.

### 1.8 Mount the plain ext4 backup disks

Both backup disks are plain ext4 and **unencrypted**. The SSD repository mounts
by label `restic-ssd` and the HDD by UUID in the mount units; both carry
`nofail`, so an absent disk never blocks boot and affected backup services page
through `deploy-page@%n.service`.

```sh
lsblk -o NAME,FSTYPE,LABEL,UUID,SIZE
sudo systemctl start var-lib-restic-ssd.mount var-lib-restic-hdd.mount
findmnt /var/lib/restic/ssd /var/lib/restic/hdd
```

Expect two ext4 entries, both read-write with `noexec`. If an HDD is replaced,
format `sudo mkfs.ext4 -L restic-hdd`, update its mount unit UUID, and mount
again; the SSD unit matches the `restic-ssd` label. Then remove the HDD and
reboot once: boot completes, the mount unit times out and its backup services
fail visibly instead of blocking boot.

### 1.9 Prove the boundaries

```sh
sudo tailscale up --ssh=false --hostname smortress
sudo touch /var/lib/homelab/tailscale-enrolled
sudo /usr/libexec/access-lockdown
sudo firewall-cmd --get-active-zones            # default drop, tailscale0 only
sudo zfs unmount tank/raw/photos
sudo systemctl restart zfs-ready@raw-photos.service
sudo zfs mount tank/raw/photos
sudo systemctl restart zfs-ready@raw-photos.service
```

While `photos` is unmounted, `zfs-ready@raw-books` and unrelated backups stay
up. From a LAN host not on Tailscale, `ssh smores@<lan-ip>` and every
application port must fail. The `05-` sshd drop-in must sort before uCore's
`90-`, otherwise the tailnet route is unavailable; recover from console if
lockout occurs.

### 1.10 Failure paths

Stop, read the state, and do not improvise.

- **P1 fails.** Fix the network or Tang, re-derive the thumbprint, re-run P1;
  an installed host is a reinstall.
- **P2 fails.** Threshold 2 cannot be met: fix the board or reinstall.
- **P4/P5 fails.** Rewrite `disk` and re-render, or restore the signing key from
  the kit and re-publish before pinning.
- **Render shows `keyFile` or a second LUKS device.** Fix
  `units/hosts/server/state/ignition/smortress.bu`, re-run
  `uv run --locked --all-packages pytest units/hosts/server/tests`.
- **No `p4` or `blkid` exits 0 on `luks-root`.** Re-run install; `wipefs -a`
  the target from live media first if it fails again.
- **No `/etc/ucore-autorebase/unverified` marker** (or later `signed`): check
  `journalctl -b -u ucore-unsigned-autorebase.service` and restart the unit.
- **No data mapper.** Check `journalctl -b -u data-init.service` and restart
  `data-init.service zpool.service`.
- **`clevis luks pass` fails.** It needs Tang and TPM; check
  `curl -sS -m5 -o /dev/null -w '%{http_code}\n' http://10.0.0.193:80/adv` and
  `sudo systemd-cryptenroll --tpm2-device=list`.
- **Wrong passphrase at `open --test-passphrase`.** Re-copy from the kit; if it
  still fails, add the value again while Tang and TPM are healthy.

### 1.11 Roll back what an install did

An install written before boot is wiped and redone with the previous digest.
After the autorebase the OS deployment is revertible and the disk is not:

```sh
sudo bootc rollback
sudo systemctl reboot
sudo rpm-ostree status
sudo zpool export tank   # before reinstalling over a host that still boots
```

### 1.12 Move a running host to a newer build

```sh
sudo bootc upgrade --apply
```

`--apply` restarts only when the run staged something: userspace for a
soft-reboot-capable deployment, full boot otherwise. `sudo bootc upgrade
--check` is read-only. A hand switch by tag stages whatever the tag points at.
**`bootc rollback` reverts the deployment only** — `/var`, ZFS datasets and
database migrations are not restored. A login-key rotation rides the same
upgrade; keep the old private key until the new one logged in once, since
`sudo bootc rollback` restores the old deployment. A kernel or boot-contract
change stays staged for an operator reboot.

## 2. GitHub: identity, environments, and tokens

### 2.1 The `cloudflare` environment secret

```sh
read -rsp 'Cloudflare API token: ' CLOUDFLARE_API_TOKEN
gh secret set CLOUDFLARE_API_TOKEN --env cloudflare --repo smores56/homelab
unset CLOUDFLARE_API_TOKEN
gh api repos/smores56/homelab/environments/cloudflare/secrets --jq '.secrets[].name'
```

The state backend R2 pair is two more secrets in the same environment:
`R2_STATE_ACCESS_KEY_ID` and `R2_STATE_SECRET_ACCESS_KEY`.

### 2.2 The plan-only credentials

`cloudflare-plan` holds read-only credentials only:

- `CLOUDFLARE_PLAN_API_TOKEN`: Zone:Read, DNS:Read and Workers R2 Storage:Read
  on the account; no Edit, Zone Settings or token/tunnel permissions.
- `R2_STATE_READONLY_ACCESS_KEY_ID` / `R2_STATE_READONLY_SECRET_ACCESS_KEY`:
  object read on `homelab-tofu-state`.
- `TAILSCALE_PLAN_OAUTH_CLIENT_ID` / `TAILSCALE_PLAN_OAUTH_CLIENT_SECRET`:
  OAuth client with exactly `policy_file:read`, `devices:core:read`,
  `devices:posture_attributes:read` and `services:read`.

```sh
read -rsp 'plan OAuth client ID: ' PLAN_CLIENT_ID
printf '%s' "$PLAN_CLIENT_ID" | gh secret set TAILSCALE_PLAN_OAUTH_CLIENT_ID --env cloudflare-plan --repo smores56/homelab
read -rsp 'plan OAuth client secret: ' PLAN_CLIENT_SECRET
printf '%s' "$PLAN_CLIENT_SECRET" | gh secret set TAILSCALE_PLAN_OAUTH_CLIENT_SECRET --env cloudflare-plan --repo smores56/homelab
gh api repos/smores56/homelab/environments/cloudflare-plan/secrets --jq '.secrets[].name'
```

The write pair stays only in `cloudflare`; delete any
`TAILSCALE_OAUTH_CLIENT_*` from `cloudflare-plan`.

### 2.3 Environments and their branch policies

Every workflow secret lives in an Environment and write/signing environments
allow `main` only.

```sh
OWNER=$(cat ~/.config/smores56-agent/owner-token)
GH_TOKEN="$OWNER" gh api -X PUT \
  repos/smores56/homelab/environments/server-image --input - <<'JSON'
{"deployment_branch_policy":{"protected_branches":false,"custom_branch_policies":true}}
JSON
GH_TOKEN="$OWNER" gh api -X POST \
  repos/smores56/homelab/environments/server-image/deployment-branch-policies \
  -f name=main -f type=branch
for p in main 'smores/*' 'refs/pull/*/merge'; do
  GH_TOKEN="$OWNER" gh api -X POST \
    repos/smores56/homelab/environments/cloudflare-plan/deployment-branch-policies \
    -f name="$p" -f type=branch
done
for e in cloudflare cloudflare-plan server-image; do
  printf '%-16s ' "$e"
  GH_TOKEN="$OWNER" gh api \
    "repos/smores56/homelab/environments/$e/deployment-branch-policies" \
    --jq '[.branch_policies[].name] | join(",")'
done
# expect: cloudflare main / cloudflare-plan main,smores/*,refs/pull/*/merge / server-image main
```

### 2.5 The coding agent's GitHub access

The coding agent holds no GitHub PAT and has no `gh` CLI or local `git push`
credential. It uses local Git for clone, edit, diff and commit, and the local
`agent-tools` MCP broker for GitHub actions
(`http://10.89.75.2:18011/coding/mcp`; the laptop has its own broker on the
same fixed address). The broker holds `agent-coding-github-token`; the initial
rollout approved reusing the owner's existing PAT temporarily, to be replaced
by a dedicated fine-grained PAT with only the repository contents,
pull-request and issue permissions the allowlisted tools need. A classic PAT
is too broad. `host-jobs-github-token` remains capture-only and is never reused.
Homelab changes land through reviewed PRs on `main`.

## 3. Secrets and rotation

A container that already mounts a rotated file keeps the old value until it
restarts.

### 3.1 Rotate the R2 backup credential and runtime Restic password

The backup R2 pair lives under `hosts.server.r2` and the Restic password under
`hosts.server.restic.password`; neither is a boot-bundle output. The
smortress-only `backups` component's `backup-secrets-render.service` extracts
both leaves with `/usr/bin/sops` and the machine age identity, rendering
`/run/homelab/secrets/r2-credentials.yaml` and
`/run/homelab/secrets/restic-password.yaml` mode `0600`:

```sh
sops --config .sops.yaml units/materia/state/secrets/vault.yml
uv run --locked --all-packages homelab-tooling materia-vault check
uv run --locked --all-packages homelab-tooling secrets-operator verify
git add units/materia/state/secrets/vault.yml
git commit -m 'chore(secrets): rotate the backup runtime credential'
```

After merge and Materia apply, restart the renderer and affected backup units:

```sh
sudo systemctl restart backup-secrets-render.service
sudo systemctl start <component>-backup-<service>-backup-r2.service
sudo test -s /run/homelab/secrets/restic-password.yaml &&
  sudo test -s /run/homelab/secrets/r2-credentials.yaml && echo runtime-ok
```

The boot bundle still carries only `notifications.yaml` and
`smores-password-hash.yaml`.

### 3.2 Add an output the index does not name

An output the index names is `edit` and `stage`; a new one is an index line and
its key in a bundle in one commit.

```sh
uv run --locked --all-packages homelab-tooling secrets-index list | grep notifications
uv run --locked --all-packages homelab-tooling secrets-operator edit notifications.yaml
uv run --locked --all-packages homelab-tooling secrets-operator stage notifications.yaml
uv run --locked --all-packages homelab-tooling secrets-operator verify
uv run --locked --all-packages homelab-tooling secrets-check --shadow
```

Only a changed manifest line needs a new image and reboot. A value-only change
edits the central vault, stages the boot bundle at `/var/lib/homelab/boot-secrets`
and restarts decrypt/consumers without a `bootc` rebuild.

### 3.3 Rotate the smores account password

```sh
read -rsp 'smores account password: ' password; echo
printf '%s\n' "$password" | openssl passwd -6 -stdin
unset password
uv run --locked --all-packages homelab-tooling secrets-operator edit smores-password-hash.yaml
uv run --locked --all-packages homelab-tooling secrets-operator stage smores-password-hash.yaml
uv run --locked --all-packages homelab-tooling secrets-operator verify
```

Commit the vault, store the password in the kit, apply it and prove at the
console — never over the SSH session the old password protects:

```sh
sudo systemctl restart user-password.service
sudo journalctl -b -u user-password.service --no-pager
sudo getent shadow smores | cut -d: -f2 | cut -c1-3   # must print $6$
```

The journal must contain `re-applied the smores password field from ciphertext`.

### 3.4 Rotate an application secret

The Immich database password is a component secret. Edit
`components.immich.immich-db-password` in the vault, commit ciphertext, and
after the host applies it change PostgreSQL from the Podman secret before
restarting consumers:

```sh
sops --config .sops.yaml units/materia/state/secrets/vault.yml
uv run --locked --all-packages homelab-tooling materia-vault check
git add units/materia/state/secrets/vault.yml
git commit -m 'chore(secrets): rotate the Immich database password'
```

After merge and apply:

```sh
pw=$(sudo podman secret inspect --showsecret --format '{{.SecretData}}' materia-immich-db-password)
sudo podman exec -i immich-postgres psql -U immich -d immich \
  -v pw="$pw" -c "ALTER USER immich WITH PASSWORD :'pw'" >/dev/null
unset pw
sudo systemctl restart immich-postgres.service immich-server.service
```

### 3.5 Rotate the assistant and gateway credentials

The assistant, coding agent, gateway brokers, collectors, owner-secrets renderer,
root-access renderer and backup renderer read from the central vault. Collector,
owner-secrets and `agent-laptop` broker leaves are owner-migration gates: add
them to the vault, manifests and tests per `docs/secrets.md` before their
resources are enabled.
Each rotation edits the vault, verifies ciphertext and commits:

```sh
sops --config .sops.yaml units/materia/state/secrets/vault.yml
uv run --locked --all-packages homelab-tooling materia-vault check
git add units/materia/state/secrets/vault.yml
git commit -m 'chore(agent): rotate the agent runtime credential'
```

After merge and apply, restart the affected services:

- `components.agent.agent-coding-github-token`: replace with a dedicated
  fine-grained GitHub PAT when practical. `agentgateway` mounts it `0400` and
  injects `Authorization: Bearer` for `/coding/mcp`; the coding container never
  holds it. `sudo systemctl restart agentgateway.service`; the secret-free
  egress proxy does not restart.
- `components.agent.agent-tinyfish-api-key`: only the server `agentgateway`
  mounts it `0400` for TinyFish `search` on both `/assistant/mcp` and
  `/coding/mcp`; no owner key file is staged. Restart `agentgateway.service`.
- `components.agent.agent-assistant-password`: delivered as the
  `OPENCODE_SERVER_PASSWORD` environment Podman secret on `agent-local`
  (`967:967`, state `/var/lib/state/agent/local`). Restart `agent-local.service`;
  there is no config-seed service or runtime JSON file. Keep the same value as
  the shared owner password when `owner-secrets` is migrated.
- `components.agent.agent-coding-password` and
  `components.agent-laptop.agent-laptop-coding-password`: delivered as the
  `OPENCODE_SERVER_PASSWORD` environment secret to coding containers. Rotate
  both with `components.owner-secrets.opencode-server-password` together, then
  restart `agent-coding.service` on both hosts and `owner-secrets-render.service`.
- `components.agent.agent-immich-api-key`: mint replacement in Immich, edit
  vault, let host apply, `sudo systemctl restart agentgateway.service`.
- `components.agent-laptop.agent-laptop-github-token` and
  `components.agent-laptop.agent-laptop-tinyfish-api-key`: owner-migration
  gated (not in the vault or manifest yet). Once added, the laptop broker mounts
  them `0400`; restart `agent-laptop-agentgateway.service` on smorespro; its
  egress proxy is secret-free.
- `components.collectors.collectors-fastmail-mail-password`: owner-migration
  gated. Delivered `0400` to `mbsync.service` at
  `/run/secrets/fastmail-mail-password` and read via `PassCmd`. After migration,
  reissue in Fastmail, edit vault, apply, restart `mbsync.service`.
- `components.collectors.collectors-fastmail-calendar-password`:
  owner-migration gated. Delivered to `vdirsyncer.service` at
  `/run/secrets/fastmail-calendar-password` and read via `password.fetch`; the
  owner-secrets CALDAV file keeps the same value.
- `components.collectors.collectors-simplefin-access-url`: owner-migration
  gated. `finance.service`/`collectors-finance.sh` reads it with
  `podman secret inspect --showsecret` into a temporary file; `hledger check`
  validates the journal.
- `components.owner-secrets.*` (five leaves): owner-migration gated per
  `docs/secrets.md`; disabled until migrated. Rotate by editing the vault, apply
  and restart `owner-secrets-render.service`; the renderer fails closed on
  missing/empty secrets and logs no values.
- `components.root-access.*` (two leaves): declared and rendered by the active
  root-access component. Rotate the password hash or TOTP secret in the vault,
  apply, then restart `root-access-render.service` and `root-access-web.service`
  (§5.40). The renderer logs no values; the broker uses the existing Warpgate
  admin-token secret through `warpgate-access.sh`.
- `hosts.server.restic.password` and `hosts.server.r2`: rotate in vault, apply,
  restart `backup-secrets-render.service` and affected backup units.

### 3.6 Change the SOPS policy

`homelab-tooling sops-policy` is canonical here: one profile and creation rule
cover only `units/materia/state/secrets/vault.yml` with the canonical five age
recipients. `check-sops-drift` fails when `.sops.yaml` or the ciphertext
recipient block drifts. Change recipients in
`units/tooling/src/homelab/tooling/secrets.py`, then render and rekey:

```sh
uv run --locked --all-packages homelab-tooling sops-policy render --profile platform >.sops.yaml
uv run --locked --all-packages homelab-tooling secrets-operator rekey --rotate
uv run --locked --all-packages homelab-tooling secrets-operator verify
```

## 4. Deploy

### 4.1 Prove the public names and CAA

```sh
CAA_ZONE=sammohr.dev PYTHONPATH=units/boot-helper/src:units/tooling/src python3 -m homelab.tooling.cli verify-caa
for name in photos opds wallpapers recovery mta-sts; do
  curl -sS -o /dev/null -w "$name.sammohr.dev %{http_code}\n" "https://$name.sammohr.dev/"
done
```

`verify-caa` exits 0 with a note until the zone's CAA records exist.

### 4.3 Create the deploy plane's check

The deploy dead-man check URL is the `smortress-deploy:` line of
`hosts.server.notifications`, projected into the host-staged boot bundle and
written to `/run/homelab/secrets/notifications.yaml`; `deploy-page` reads it.
Seed it like any output:

```sh
sops --config .sops.yaml units/materia/state/secrets/vault.yml  # hosts.server.notifications: smortress-deploy: <ping url>
uv run --locked --all-packages homelab-tooling secrets-operator stage notifications.yaml
sudo grep -q '^smortress-deploy:' /run/homelab/secrets/notifications.yaml && echo seeded
```

### 4.4 The operator's view of the deploy state

```sh
sudo bootc status
journalctl -u image-update -b --no-pager -n 50
```

Run repository commands only from the operator checkout under `~/Repos`. The
server keeps no repo tree in `/srv`; the operator owns the raw trees while other
accounts get traverse-only access through the serving application.

### 4.5 The update timers

`image-update.timer` fires at 03:00 `America/New_York` and runs
`bootc upgrade --apply --soft-reboot=auto`. `--apply` restarts only when
staging occurred, userspace for soft-reboot-capable deployments, full boot for
kernel/boot-contract changes. The timer is not persistent; the next window is
the retry. To move now:

```sh
sudo systemctl start image-update.service
sudo bootc upgrade --check
systemctl list-timers image-update.timer podman-auto-update.timer
systemctl status image-update.service podman-auto-update.service
journalctl -u image-update.service -u podman-auto-update.service -b --no-pager
```

`podman-auto-update.timer` runs every 15 minutes and restarts containers whose
`AutoUpdate=registry` digest changed; the pull uses the minimal static policy.
`TimeoutStartSec=8000` is the misfire bound. Successful windows end with the
restart bootc asked for as `SIGTERM`; `SuccessExitStatus=SIGTERM` makes that
success, so `OnFailure` is not requested. Real failures and timeouts fail the
unit and page once; operator stops and maintenance reboots also send `SIGTERM`
and do not page.

### 4.6 The boot verdict and the rollback

Greenboot owns boot judgement. `/etc/greenboot/check/required.d/10-health.sh`
sources `/etc/greenboot/assertions.d/10-health.sh`, waits up to 300 s (600 s
with drop-in) for every unit in `/usr/share/homelab/greenboot-units.txt`, and
asserts data health non-fatally. A green boot clears `boot_counter` and
`boot-counter-arm.service` restores `boot_success=1 boot_counter=3`; a red boot
records its verdict, reboots, and after the counter is spent GRUB selects the
rollback entry and greenboot runs `bootc rollback --apply`.

```sh
journalctl -b -u greenboot-healthcheck.service -u boot-counter-arm.service --no-pager
systemctl show -p Result -p ExecMainStatus greenboot-healthcheck.service
sudo grub2-editenv /boot/grub2/grubenv list
sudo bootc status --json | jq -r '.status.booted.image.imageDigest'
```

A refusal is fixed by publishing a new image; a red boot is never cleared on the
host.

### 4.7 A restored or rebuilt host

`bootc status` is the image the host runs; the next update window reaches the
same state with no deploy record to seed:

```sh
sudo bootc status --json | jq -r '.status.booted.image.imageDigest'
```

### 4.9 Serve routes

`tailscale-serve.service` declares every route at boot. **Repair an empty Serve
table by starting the unit, never by retyping `tailscale serve` commands.**
HTTPS certificates are an admin-console toggle.

```sh
sudo systemctl start tailscale-serve.service
tailscale serve status
tailscale version 2>&1 | head -1
tailscaled --version 2>&1 | head -1
tailscale serve --help >/dev/null && echo 'the CLI answers'
```

Expect the host route (`/wallpapers/` path target plus Immich) and `svc:` names
(`assistant`, `agent`, `dashboard`, `opds`, `immich`, `navidrome`,
`wallpapers`, `root-access`, and `svc:access`). Nothing is Funnel. The
Syncthing GUI is not exposed on Tailscale; both ends listen only on
`127.0.0.1:8384`:

```sh
curl -fsS https://smortress.<tailnet>.ts.net/wallpapers/ | head
systemctl status zfs-ready@raw-wallpapers.service
ssh -N -L 8384:127.0.0.1:8384 smores@smortress
sudo systemctl status syncthing.service syncthing-config.service
sudo curl -fsS -H 'Host: evil.example' -o /dev/null -w '%{http_code}\n' \
  http://127.0.0.1:8384/rest/noauth/health          # 403: the check is on
tailscale serve status                              # no svc:sync and no :10000
```

Pair Syncthing devices through the GUI (Actions → Show ID / invite). Identity
and peer list live under `/var/lib/state/syncthing/config`
(`tank/state/syncthing-config` mounted there); the config service seeds the live
file once from the component template and never overwrites identity. If a
pre-T3 mount leaves that path empty, stop Syncthing, copy the real tree, start
again. A stale `svc:sync` or port 10000 handler is pruned by
`sudo systemctl start tailscale-serve.service`.

### 4.10 Daily deploy and greenboot rollback drill

Observation after every deploy (read-only):

```sh
systemctl list-timers image-update.timer
sudo journalctl -u image-update.service --no-pager
sudo bootc status
sudo grub2-editenv /boot/grub2/grubenv list
systemctl show -p Result -p ExecMainStatus greenboot-healthcheck.service
journalctl -b -u greenboot-healthcheck.service -u boot-counter-arm.service --no-pager
```

The green verdict is `Result=success`, `ExecMainStatus=0`, and
`boot-counter-arm.service` active. The red verdict is `Result=exit-code` with
report lines and no arm; the counter is left to be spent.

Rollback rehearsal (spare host or maintenance window; reboots at least once):
the healthcheck fails → counter is not cleared → greenboot records verdict and
reboots → GRUB spends `boot_counter` → rollback entry runs
`bootc rollback --apply`.

```sh
sudo install -m 0644 /dev/null /etc/greenboot/assertions.d/99-drill.sh   # forces failure
sudo /etc/greenboot/check/required.d/10-health.sh; echo "exit $?"       # 1: 2 assertion files
sudo rm /etc/greenboot/assertions.d/99-drill.sh                         # BEFORE reboot
```

Run the check script, not `systemctl restart greenboot-healthcheck.service`. A
rollback reverts `/usr`, not `/etc`, so remove the drill file before reboot; on
a spare host you may leave it in place for the red boot. After a green boot
again confirm `boot_success=1 boot_counter=3` is back.

### 4.11 Notifications

One plane, declared in `units/platform/state/notify/checks.tsv` and enforced by
`homelab-tooling check-notify`: every ping goes through
`homelab.tooling.notify`; a check's name is its key in `notifications`, its row
in that file and its name in the account.

| check | period / grace | answered by | pushover |
| --- | --- | --- | --- |
| `smortress-deploy` | 5m / 15m | image update and `deploy-page` on failed units | high |
| `smortress-data` | 15m / 45m | `data-health.timer` probing pool, LUKS and decrypt units | high |
| `smoresnet-boot` | 1d / 6h | green boot on the edge and failed switch | emergency |

Two Pushover integrations (priority 1 `pushover`, priority 2
`pushover-emergency` with retry/expire) apply to all three checks; emergency is
only on `smoresnet-boot`; email stays enabled on all three. Verify:

```sh
uv run --locked --all-packages homelab-tooling notify-sync --assert
```

`--assert` fails on missing checks and drifted periods/graces. Rotate URLs in
`hosts.server.notifications` (§3.2); the edge's copy is staged by hand with
`smoresnet-boot:` (edge runbook). The table declares `smortress-data`; its URL
key does not exist yet, so that check is an operator follow-up.

## 5. Applications and agents

Component checks and per-application state/network/backup notes are in
[`units/materia/README.md`](../materia/README.md); this section keeps live
apply, upgrade and proof steps.

### 5.1 Publish the images this repository builds

Third-party applications run from exact upstream references through the local
Zot cache. The static policy accepts registry pulls; nothing is signed or
copied. The recovery, `ffsclient` and `github-capture` images ride the unsigned
publish path:

```sh
gh workflow run publish.yml --repo smores56/homelab
gh run watch --repo smores56/homelab
```

A green run prints each built image's row for `homelab-tooling quadlet-images`.
**Make each GHCR package public and confirm unauthenticated inspect before
deploying an image that names it.** The Zot cache config is
`units/materia/state/components/zot/config.json`, storage
`/var/lib/cache/zot`, listener loopback only; a failed Zot falls back to the
primary registry. Immich server and machine learning track the upstream
`release` tag; Postgres stays held at `17-vectorchord1.5.0` because the
extension set is the database format.

### 5.2 Deploy a Quadlet or unit change

Application Quadlets, component services/timers, configs and backup profiles
are native Materia component state; a merge applies on the next timer or with
`sudo systemctl restart materia-update.service`, restarting only resources in
`RestartedBy`. Boot-plane units or image configs need a published image and the
03:00 window/reboot (`sudo systemctl start image-update.service; sudo
systemctl reboot`). Every agent workload carries `AutoUpdate=registry`;
`podman-auto-update.timer` moves them.

```sh
journalctl -b | grep -i quadlet-generator
systemctl list-units --all 'immich-*' 'opdshelf*' 'syncthing*' 'navidrome*'
sudo podman ps --format '{{.Names}} {{.Status}}'
```

Read generator errors first: a container whose network file is missing is
dropped with `requested Quadlet unit <name>.network was not found`. Materia
installs components under `/etc/containers/systemd/<component>/`; never leave a
stale whole `.container` in `/etc` shadowing a component. Per-host boot-plane
changes are drop-ins. The `photos-backup-<target>.service` hook writes a fresh
Immich dump before each snapshot; the standalone dump timer still writes at
21:00. A failed dump leaves the previous one and fails the backup before its
snapshot.

### 5.4 Verify the applications and the closed LAN

```sh
curl -fsS -o /dev/null -w '%{http_code}\n' https://immich.<tailnet>.ts.net/api/server/ping
curl -fsS -o /dev/null -w '%{http_code}\n' https://opds.<tailnet>.ts.net/healthz
```

Both answer 200 from a tailnet device. From a non-tailnet LAN host both must
time out (a connection means the default zone or a Quadlet publication is
wrong):

```sh
curl --max-time 3 http://10.0.0.125:22000
ssh -o ConnectTimeout=3 smores@10.0.0.125
```

E-readers accept EPUB only and absolute hrefs.

### 5.5 Validate the units and check the listeners

`agentgateway` and `agentgateway-egress` are digest-pinned upstream agentgateway
Quadlets; the static policy permits the pull. Confirm the sealed bridge
addresses are unused before Materia creates them:

```sh
sudo podman network ls
sudo podman inspect --format '{{.Name}} {{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}' \
  $(sudo podman ps -aq) 2>/dev/null |
  grep -E '10\.89\.(75\.[1-4]|76\.[2-3])( |$)' || true
systemd-analyze verify units/hosts/server/state/systemd/nvidia-cdi.service
sudo /usr/lib/systemd/system-generators/podman-system-generator -dryrun -v 2>&1 |
  grep -E 'agent-(coding|entrypoint|gateway|local|model|immich|egress)'
```

The address filter prints nothing; the sealed subnets are
`agent-gateway.network` (`10.89.75.0/24`) and `agent-immich.network`
(`10.89.76.0/24`). The `collectors` component runs upstream tools on its own
`collectors` bridge: `mbsync.service` (15m) reads
`imap.fastmail.com:993` with `collectors-fastmail-mail-password`,
`vdirsyncer.service` (15m) reads `https://caldav.fastmail.com/dav/` with
`collectors-fastmail-calendar-password`, `finance.service` (daily 06:30
America/New_York) reads `collectors-simplefin-access-url`,
`ffsclient-history.service` (15m, tiny `ffsclient` image) writes
`/srv/history` and joins the sealed `agent-gateway.network` bridge at
`10.89.75.5` with `HTTPS_PROXY=http://10.89.75.4:18012` (no direct default
route), and `beets-import.service` has no timer. The three collector secrets are
owner-migration gated per `docs/secrets.md`; until migrated, the mbsync,
vdirsyncer and finance timers and services are inert/disabled while
`ffsclient-history.timer` stays enabled and skips until its session file exists.

```sh
for unit in mbsync.service vdirsyncer.service finance.service ffsclient-history.service; do
  sudo grep -E 'imap\.fastmail\.com|caldav\.fastmail\.com|collectors-finance|ffsclient|collectors/.*secret' \
    "/etc/containers/systemd/collectors/$unit"
done
systemctl is-enabled mbsync.timer vdirsyncer.timer finance.timer ffsclient-history.timer
```

Expected: mbsync names `imap.fastmail.com` and its mail secret, vdirsyncer
names `https://caldav.fastmail.com/dav/` and its calendar secret, finance
invokes `collectors-finance.sh` and `hledger check`, ffsclient names the history
state path and sealed bridge/proxy; before the owner migration the three
secret-consuming timers print `disabled` and `ffsclient-history.timer` prints
`enabled`. Collector state is `/var/lib/state/collectors`.

Recreate sealed networks after option changes, then start services in order:

```sh
sudo systemctl stop agent-coding agent-local agent-model
sudo systemctl stop agent-local-network.service agent-gateway-network.service \
  agent-immich-network.service agent-egress-network.service
sudo podman network rm systemd-agent-local 2>/dev/null || true
sudo systemctl start agent-local-network.service agent-gateway-network.service \
  agent-immich-network.service agent-egress-network.service
sudo systemctl start zfs-ready@state-agent-local.service nvidia-cdi.service
sudo nvidia-ctk cdi list                                     # nvidia.com/gpu=all
sudo systemctl start agentgateway.service agentgateway-egress.service
sudo systemctl start agent-model.service agent-local.service agent-coding.service
sudo systemctl start browser.service
sudo systemctl start assistant-automation.timer
systemctl is-active agentgateway.service agentgateway-egress.service \
  agent-coding.service agent-model.service agent-local.service browser.service
nvidia-smi --query-compute-apps=pid,process_name,used_memory --format=csv
curl -fsS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:49376/
```

Every `is-active` prints `active`. The assistant is `967:967` with state
`/var/lib/state/agent/local`; coding is `1000:1000` with state
`/var/lib/state/agent/coding`; no OS agent accounts, homes or linger exist, and
the only ACL is the tmpfiles `Documents` share for uid 1000 and the owner.
`Permission denied` under `/opt/data` means a restore left the wrong
numeric owner: `chown -R 967:967 /var/lib/state/agent/local`, never widen the
mode. Template changes apply at the next container restart; the entrypoint
symlinks read-only config into per-agent state.

The assistant config names only the `gateway` remote MCP server at
`http://10.89.75.2:18011/assistant/mcp` with OAuth off and default Code Mode, and denies
webfetch, browser, rune, subagent, skills and other providers; coding config
names only `agent-tools` at `http://10.89.75.2:18011/coding/mcp` with the
one-coordinator plugin and server-only Warpgate SSH config. The model
authenticates nothing; the OpenCode login shell is the proof.

Inspect listening sockets in each gateway namespace (the upstream image has no
shell; use host `ss` in the netns):

```sh
for name in agentgateway agentgateway-egress; do
  pid=$(sudo podman inspect -f '{{.State.Pid}}' "$name")
  printf '== %s listeners\n' "$name"
  sudo nsenter -t "$pid" -n ss -ltnH
done
test "$(sudo nsenter -t "$(sudo podman inspect -f '{{.State.Pid}}' agentgateway)" \
  -n ss -ltnH | awk '{print $4}' | sort -u)" = 10.89.75.2:18011
test "$(sudo nsenter -t "$(sudo podman inspect -f '{{.State.Pid}}' agentgateway-egress)" \
  -n ss -ltnH | awk '{print $4}' | sort -u)" = "$(printf '%s\n%s\n%s\n' \
  10.89.75.4:18012 10.89.75.4:18016 10.89.75.4:18017 | sort)"
```

Check routing and fixed addresses:

```sh
for name in agentgateway agentgateway-egress agent-local; do
  pid=$(sudo podman inspect -f '{{.State.Pid}}' "$name")
  printf '== %s IPv4 routes\n' "$name"
  sudo nsenter -t "$pid" -n cat /proc/net/route
  printf '== %s IPv6 routes\n' "$name"
  sudo nsenter -t "$pid" -n cat /proc/net/ipv6_route
done
sudo podman inspect -f '{{range $name, $net := .NetworkSettings.Networks}}{{$name}} {{$net.IPAddress}} {{$net.Gateway}}{{"\n"}}{{end}}' \
  agentgateway agentgateway-egress agent-local
for name in agentgateway agentgateway-egress agent-local immich-server; do
  printf '== %s addresses\n' "$name"
  sudo podman inspect -f '{{range $name, $net := .NetworkSettings.Networks}}{{$name}} {{$net.IPAddress}}{{"\n"}}{{end}}' "$name"
done
sudo podman network inspect systemd-agent-gateway systemd-agent-immich |
  jq -r '.[] | [.name, (.subnets | map(.subnet) | join(",")),
    (.ipv6_enabled | tostring), (((.options // {}) | .no_default_route) // "")] | @tsv'
```

Expected fixed rows: `agentgateway` on `systemd-agent-gateway 10.89.75.2` and
`systemd-agent-immich 10.89.76.2`; `agentgateway-egress` on
`systemd-agent-gateway 10.89.75.4` and `systemd-agent-egress`; `agent-local`
on `systemd-agent-local` and `systemd-agent-gateway 10.89.75.3`;
`immich-server` on `systemd-agent-immich 10.89.76.3`; `ffsclient-history`
one-shot joins `agent-gateway.network` at `10.89.75.5`. Both sealed bridges
report `ipv6_enabled=false`, `no_default_route=true`; `agent-egress.network`
carries the only public route.

Probe from the assistant's network namespace (the Wolfi image ships no Python;
use the host python via nsenter) and verify read-only mounts:

```sh
pid=$(sudo podman inspect -f '{{.State.Pid}}' agent-local)
sudo nsenter -t "$pid" -n python3 - <<'PYECONLY'
import socket
for name, host, port in (("immich", "10.89.76.3", 2283), ("internet", "1.1.1.1", 443)):
    try:
        socket.create_connection((host, port), 3)
    except OSError as error:
        print(f"refused {name}: {type(error).__name__}")
    else:
        raise SystemExit(f"unexpected reachability: {name}")
PYECONLY
curl -fsS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:49376/
```

Expected two `refused` lines and exit 0. Coding runs on host networking and
reaches fixed bridge broker/egress addresses by design.

### 5.6 Check the agent Serve routes, gateway tools and search

`svc:assistant` fronts `127.0.0.1:49376`; `svc:agent` fronts the coding server
on `127.0.0.1:49374`; the laptop coding server has no Tailscale Service. Gateway
brokers publish no host port.

```sh
curl -fsS -o /dev/null -w '%{http_code}\n' https://assistant.<tailnet>.ts.net/
cfg=$(umask 077; mktemp)
sudo podman secret inspect --showsecret --format '{{.SecretData}}' \
  materia-agent-assistant-password |
  sed 's/^/user = "opencode:/; s/$/"/' >"$cfg"
curl -fsS -K "$cfg" -o /dev/null https://assistant.<tailnet>.ts.net/api/info
rm -f "$cfg"
```

The first call answers 200 with the OpenCode login shell; `/api/info` answers
only with the password. The helper recreates `$cfg` with mkfifo or private
mode if needed; never put the password in argv. Verify templates and list tools:

```sh
sudo jq -e '(.mcp.servers | keys == ["gateway"]) and
  .mcp.servers.gateway.type == "remote" and
  .mcp.servers.gateway.url == "http://10.89.75.2:18011/assistant/mcp" and
  .mcp.servers.gateway.oauth == false and
  (.mcp.servers.gateway | has("codemode") | not) and
  (has("websearch") | not)' \
  units/materia/state/components/agent/templates/opencode.json
sudo jq -e '(.mcp.servers | keys == ["agent-tools"]) and
  .mcp.servers["agent-tools"].type == "remote" and
  .mcp.servers["agent-tools"].url == "http://10.89.75.2:18011/coding/mcp"' \
  units/materia/state/components/agent-config/templates/coding/opencode.json
sudo podman exec agent-coding sh -c 'test -n "$OPENCODE_SERVER_PASSWORD"'
```

List tool names/counts from the host network (broker has no auth of its own and
is reachable only from host/bridge namespaces):

```sh
python3 - <<'PYTOOLS'
import http.client
import json


def list_tools(path):
    conn = http.client.HTTPConnection("10.89.75.2", 18011, timeout=30)
    session = None
    counter = 0

    def post(payload):
        nonlocal session, counter
        counter += 1
        payload["jsonrpc"] = "2.0"
        payload["id"] = counter
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        if session:
            headers["Mcp-Session-Id"] = session
        conn.request("POST", path, body=json.dumps(payload), headers=headers)
        response = conn.getresponse()
        body = response.read().decode()
        session = response.getheader("Mcp-Session-Id") or session
        if response.status >= 300:
            raise SystemExit(f"MCP HTTP {response.status}: {body[:200]}")
        return body

    post({"method": "initialize", "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "runbook", "version": "1"},
    }})
    post({"method": "notifications/initialized", "params": {}})
    body = post({"method": "tools/list", "params": {}})
    events = [json.loads(line.removeprefix("data: ")) for line in body.splitlines()
              if line.startswith("data: ")]
    reply = events[-1] if events else json.loads(body)
    return sorted(tool["name"] for tool in reply["result"]["tools"])


assistant = list_tools("/assistant/mcp")
coding = list_tools("/coding/mcp")
print("assistant", len(assistant), assistant)
print("coding", len(coding), coding)
assert len(assistant) == 8 and "search" in assistant and "immich_album_list" in assistant
assert len(coding) == 34 and "search" in coding and "get_me" in coding
PYTOOLS
```

Expected: 8 assistant tools (7 Immich + `search`), 34 coding tools (33 GitHub +
`search`). The secret-free egress proxy accepts only the TLS-SNI CONNECT
allowlist and exact `/mcp` forwarders:

```sh
sudo podman exec agent-coding /var/lib/state/agent/coding/.local/bin/curl \
  -fsS --max-time 10 -o /dev/null -x http://10.89.75.4:18012 https://agent.tinyfish.ai/
sudo podman exec agent-coding /var/lib/state/agent/coding/.local/bin/curl \
  -sS --max-time 10 -o /dev/null -x http://10.89.75.4:18012 https://example.com/ ||
  echo 'refused example.com'
```

Expected: first exits 0, second prints `refused example.com` or exits nonzero.
Browser runs upstream headless Chromium on `127.0.0.1:9222` with tmpfs profile:

```sh
curl -fsS http://127.0.0.1:9222/json/version | jq -r '.Browser'
sudo journalctl -u browser.service -n 20 --no-pager
```

Weekly automation uses deterministic session `ses_weekly_briefing`, automation
`Weekly assistant briefing`, cron `0 8 * * 1` in `America/New_York`, output
`/srv/files/notes/`. Prove without printing secrets:

```sh
sudo systemctl start assistant-automation.service
sudo journalctl -u assistant-automation.service -n 20 --no-pager
sudo find /srv/files/notes -maxdepth 2 -type f -name '*.md' | tail
```

Expected: `assistant-automation: weekly automation created (Monday 08:00
America/New_York)` or already-present, and notes directory writable.

### 5.7 Collector sign-ins and verification

The three collector vault leaves are owner-migration gated; migrate them per
`docs/secrets.md` first. The `collectors` component writes raw datasets under
`/srv`: `mbsync` maps Fastmail folders into `/srv/email` with a Mail-only app
password, `vdirsyncer` pulls calendars into `/srv/calendar` with a Calendars
password, `collectors-finance.sh` writes `/srv/finance` with a SimpleFIN access
URL, and `ffsclient` snapshots Firefox Sync history into `/srv/history` through
the egress proxy. State lives under `/var/lib/state/collectors`. Never paste a
credential into a logging shell or print a value.

**SimpleFIN.** Create the access URL in SimpleFIN Bridge, update
`components.collectors.collectors-simplefin-access-url`, run `mise run check`,
let Materia apply, and run one pass:

```sh
sudo systemctl start finance.service
sudo journalctl -u finance.service -n 40 --no-pager
sudo test -s /srv/finance/provider.json && echo provider-ok
sudo test -s /srv/finance/transactions.json && echo transactions-ok
sudo test -s /srv/finance/finance.journal && echo journal-ok
sudo jq -e . /srv/finance/accounts.json
```

The service exits zero only after `hledger -f /data/finance.journal check`
succeeds in a network-less read-only container. `accounts.json` is the operator
mapping; the script preserves it.

**Fastmail mail and calendars.** `mbsync.service` reads
`collectors-fastmail-mail-password` at `/run/secrets/fastmail-mail-password`,
dials `imap.fastmail.com:993` as `sam.mohr@fastmail.com`, and is download-only.
`vdirsyncer.service` reads `collectors-fastmail-calendar-password` and pulls
`https://caldav.fastmail.com/dav/` with `read_only = true`. Create separate
Mail-only and Calendars passwords, update the two leaves without printing, run
`mise run check`, apply, remove the migration gates per `docs/secrets.md` and
restart:

```sh
sudo systemctl restart mbsync.service vdirsyncer.service
sudo systemctl start mbsync.service vdirsyncer.service
sudo systemctl is-active mbsync.timer vdirsyncer.timer
sudo find /srv/email -maxdepth 2 -type d | head
sudo find /srv/calendar -type f -name '*.ics' -print -quit
```

Only `mbsync.service` mounts the mail secret; only `vdirsyncer.service` mounts
the calendar secret. Both stay on `collectors.network` with a tmpfs
`/run/secrets`.

**Firefox Sync session.** The session file at
`/var/lib/state/collectors/ffs/session.secret` is the account login; a leak is
revoked from the account's connected devices, not by changing the account
password. Create it inside the pinned image with the password typed into the
container shell, never as a host command or Podman argument. The container joins
the sealed `agent-gateway.network` bridge and uses the egress proxy:

```sh
sudo install -d -o 1000 -g 1000 -m 0700 /var/lib/state/collectors/ffs
sudo podman run --rm -it \
  --network agent-gateway.network:ip=10.89.75.5 \
  --env HTTPS_PROXY=http://10.89.75.4:18012 \
  --env HTTP_PROXY=http://10.89.75.4:18012 \
  --env NO_PROXY=localhost,127.0.0.1,::1 \
  --user 1000:1000 --read-only --cap-drop=ALL --security-opt no-new-privileges \
  --tmpfs /tmp:rw,size=32m \
  --volume /var/lib/state/collectors/ffs:/state:z \
  ghcr.io/smores56/homelab/ffsclient:latest \
  /bin/sh
# inside the container:
read -r fxpassword
ffsclient login <the account's address> "$fxpassword" --otp <six digits> \
  --sessionfile /state/session.secret --device-name smortress
ffsclient check-session --sessionfile /state/session.secret; echo $?
exit
```

`check-session` exits 0 valid, 81 rejected, 64 missing. The service has
`ConditionPathExists=/var/lib/state/collectors/ffs/session.secret`, so it skips
cleanly before the session exists. Prove one pass:

```sh
sudo systemctl start ffsclient-history.service
sudo journalctl -u ffsclient-history.service -n 20 --no-pager
sudo test -s /srv/history/history.json && echo history-ok
sudo jq -e . /srv/history/history.json >/dev/null && echo history-json-ok
```

There is no SOPS entry for the session file; a pass killed during refresh can
leave it empty, so rerun the login.

**Beets.** `beets-import.service` has no timer; run after a music sync:

```sh
sudo systemctl start beets-import.service
sudo journalctl -u beets-import.service -n 40 --no-pager
```

It runs after `zfs-ready@raw-music.service`, `zfs-ready@state.service` and
`navidrome.service`, mounts `/srv/music` and writes `/var/lib/state/collectors/beets`.

**Backups.** The `feeds` profile covers `/raw/email`, `/raw/calendar`,
`/raw/finance`, `/raw/history`, `/raw/sdlc` and `/state/collectors`:

```sh
sudo bash -c '
set -euo pipefail
for target in ssd hdd r2; do
  systemctl start "feeds-backup-$target.service"
done
'
```

Verify each repository has a verified `unit:feeds` snapshot with those six
paths; restore collector datasets only to a scratch `--target`, never over live
trees while timers run.

### 5.8 Verify the assistant's WebUI

```sh
sudo systemctl start agent-local.service
sudo journalctl -u agent-local.service -n 60 --no-pager
curl -sS -o /dev/null -w '49376 / -> %{http_code}\n' http://127.0.0.1:49376/
sudo podman exec agent-local /var/lib/state/agent/local/.local/bin/opencode --version
sudo podman secret inspect materia-agent-assistant-password >/dev/null
sudo stat -c '%u:%g %a' /var/lib/state/agent/local
```

`/` answers 200 with the login shell; `--version` prints pinned OpenCode
`2.6.6`. The password is the `OPENCODE_SERVER_PASSWORD` environment secret from
`components.agent.agent-assistant-password`; there is no runtime JSON file. From
a tailnet device open `https://assistant.<tailnet>.ts.net/` and sign in with the
password stored in the central vault. Workspace is
`/var/lib/state/agent/local/opt/data/workspace`; `/srv/files` is mounted
read-only with `todos/` and `notes/` writable. Never make a Syncthing tree the
workspace.

### 5.9 Fetch the pinned model

The model is a cache blob, never backed up; fetch once into `tank/cache` at
`/var/lib/cache/agent/model`. The artifact is
`SC117/Qwen4-35B-A3B-abliterated-UD-GGUF`, quant `UD-IQ4_XS`, two shards.

```sh
sudo install -d -m 0750 -o 1000 -g 1000 /var/lib/cache/agent/model
base='https://huggingface.co/SC117/Qwen4-35B-A3B-abliterated-UD-GGUF/resolve/main/UD-IQ4_XS'
name=Qwen4-35B-A3B-abliterated-UD-IQ4_XS
for shard in 00001-of-00002 00002-of-00002; do
  sudo curl -fL --retry 3 --continue-at - \
    -o "/var/lib/cache/agent/model/$name-$shard.gguf.part" \
    "$base/$name-$shard.gguf?download=true"
done
sudo bash -c 'cd /var/lib/cache/agent/model && sha256sum -c -' <<'EOF'
7cfc30e5159a67346061c2084cf4e65f068b2b0ad17c12f255903767acdf317f  Qwen4-35B-A3B-abliterated-UD-IQ4_XS-00001-of-00002.gguf.part
419b93856e79a6f2338160d98d3b6b75042c57786af92c3010405b7b808dc4b4  Qwen4-35B-A3B-abliterated-UD-IQ4_XS-00002-of-00002.gguf.part
EOF
for shard in 00001-of-00002 00002-of-00002; do
  sudo mv "/var/lib/cache/agent/model/$name-$shard.gguf.part" \
          "/var/lib/cache/agent/model/$name-$shard.gguf"
done
sudo chown 1000:1000 /var/lib/cache/agent/model/Qwen4-35B-A3B-abliterated-UD-IQ4_XS-*.gguf
```

`agent-model.container` starts with
`-m /models/Qwen4-35B-A3B-abliterated-UD-IQ4_XS-00001-of-00002.gguf`. The
measured shape is `n_slots = 3`, `n_ctx_slot = 196608`, `kv_unified = true`,
22,168 MiB resident with 2.35 GiB headroom; the assistant config uses
`limit.context: 196608`. Measure a change by loading the fixed shape and
reading the server log and `nvidia-smi --query-compute-apps=pid,process_name,used_memory`;
if headroom drops below ~1.9 GiB, reduce to 131,072 context or fall back to
`UD-Q3_K_XL` with `-c 196608 --parallel 3`. `mmproj-BF16.gguf` is not enabled.
After the new model answers, remove any superseded model files under
`/var/lib/cache/agent/model`.

```sh
sudo systemctl start agent-model.service agent-local.service
for _ in $(seq 1 30); do
  sudo podman exec agent-local /var/lib/state/agent/local/.local/bin/curl \
    -fsS http://agent-model:8080/v1/models >/dev/null 2>&1 && break
  sleep 2
done
sudo podman exec agent-local /var/lib/state/agent/local/.local/bin/curl \
  -fsS http://agent-model:8080/v1/models | jq -e '.data[0].id == "local-agent"'
```

### 5.10 Restore agent data

Stop the writers in §5.5 first, then restore `/state/agent/local` (assistant) or
`/state/agent/coding` (coding) from the `agent-local`/`agent-coding` profile,
and `/raw/email`, `/raw/calendar`, `/raw/finance`, `/raw/history`,
`/raw/sdlc`, `/state/collectors` from `feeds`, using §6.1. Never restore a
pre-cutover `feeds` tree over live collector trees while timers run.

### 5.11 Reset the assistant's config links

Shared assistant config is mounted read-only from the component templates at
`/var/lib/materia/components/agent/templates/`; no seed copies it into state.
Discard local drift by removing the symlinks and restarting:

```sh
sudo rm -rf /var/lib/state/agent/local/.config/opencode \
  /var/lib/state/agent/local/.config/shell /var/lib/state/agent/local/.config/mise \
  /var/lib/state/agent/local/.config/todo
sudo systemctl restart agent-local.service
sudo jq -r .model /var/lib/materia/components/agent/templates/opencode.json
sudo journalctl -u agent-local.service -n 20 --no-pager
```

The model must be `local/local-agent`; the entrypoint recreates symlinks on
start and OpenCode reads the password from its environment secret.

### 5.12 Roll back an app update

The verified three-repository backup plane (`ssd`, `hdd`, `r2`) is the state
restore point (§6.1); the bootc deployment is the image rollback path. A bad
application image is rolled back by pinning the previous image in
`units/tooling/src/homelab/tooling/_catalog.py`, restarting the Quadlet, and
restoring affected state from its latest verified backup if the new image wrote
incompatible state. Correct the catalog row with the reason:

```sh
# homelab-tooling quadlet-images
# The extension set is the database format: vchord 1.5.0 is what the current
# Immich release requires, and an older image cannot read its data.
'immich-postgres|ghcr.io/immich-app/postgres:17-vectorchord1.5.0'
```

A hold stops `AutoUpdate=registry` from moving that unit.

### 5.13 Read the agent's owner data directly

What an agent reads is in [`docs/collectors.md`](../../docs/collectors.md):
libraries at `/srv/photos` and `/srv/music`; mail/calendar at
`/opt/data/email` and `/opt/data/calendar`; finance/history/SDLC at
`/srv/finance`, `/srv/history` and `/srv/sdlc`, read-only at the kernel.

```sh
sudo test -s /srv/email/INBOX && echo email-ok
sudo find /srv/calendar -type f -name '*.ics' -print -quit
sudo jq -e . /srv/finance/provider.json >/dev/null && echo finance-json-ok
sudo test -s /srv/finance/finance.journal && echo finance-journal-ok
sudo jq -e . /srv/history/history.json >/dev/null && echo history-json-ok
systemctl list-timers mbsync.timer vdirsyncer.timer finance.timer ffsclient-history.timer --no-pager
```

Prove the kernel mounts are read-only from the assistant container:

```sh
sudo podman exec agent-local python3 -c \
  "import json; print(sorted(json.load(open('/srv/finance/provider.json'))['accounts'][0].keys())[:3])"
sudo podman exec agent-local python3 -c \
  "open('/srv/finance/probe', 'w')"; echo "exit=$?"   # non-zero: read-only
sudo podman exec agent-local python3 -c \
  "open('/opt/data/email/probe', 'w')"; echo "exit=$?"   # non-zero: read-only
```

### 5.17 The laptop's runtime layers

The server has no runtime layer support. The only layers are the laptop's three
unsigned layers (`laptop-desktop-runtime`, `laptop-session-apps`,
`laptop-credential-apps`); their operator surface is
`units/hosts/laptop/runbook.md` §7 and `units/hosts/laptop/README.md`.

### 5.21 Soft reboot: what it resets, and forcing a full one

`image-update.service` runs `bootc upgrade --apply --soft-reboot=auto`: a
deployment with the same kernel, initramfs, kargs, bootloader and matching
SELinux store restarts userspace; otherwise it takes the full boot. A soft
reboot resets every process; the kernel, modules, sysctls and firmware survive.
SELinux policy is part of the gate: the image bakes the `homelab` module at
priority 400 and labels the Materia script directory `bin_t`, and the boot unit
`selinux-nvidia-map.service` invokes `/usr/libexec/selinux-policy-converge` only
when a piece is missing. Local `/etc/selinux` edits are divergence, not fixes.

Recovery when the store is missing a piece or still differs:

```sh
sudo ostree admin config-diff
sudo semodule -lfull                 # expect 400 homelab; no obsolete mapping module
sudo /usr/libexec/selinux-policy-converge module  # install or refresh homelab policy
sudo semodule -B                     # relink compiled policy from the store
sha256sum /etc/selinux/targeted/policy/policy.35 /usr/etc/selinux/targeted/policy/policy.35
```

A bare `systemctl soft-reboot` re-executes PID 1 from the booted root and creates
no `/run/nextroot`; only `bootc upgrade --apply` or `bootc switch --apply`
prepares it. `required` governs only the fallback once a deployment is staged.
To prove the capability, stage the booted digest as a digest-only reference:

```sh
digest=$(sudo bootc status --json | jq -r '.status.booted.image.imageDigest')
sudo bootc switch --apply --soft-reboot required \
  "ghcr.io/smores56/homelab/server@$digest"
```

The window records `soft`, `full` or `none` in
`/var/lib/homelab/update/restarts.tsv`. To force a full reboot once bootc staged
`/run/nextroot`:

```sh
sudo SYSTEMCTL_SKIP_AUTO_SOFT_REBOOT=1 systemctl reboot
```

If units are stuck, `systemctl list-jobs` names the queue and the same command
recovers. `bootc rollback` reverts the previous deployment.

### 5.22 Prepare the Beszel host plane

Beszel needs the static container policy and the cache/socket directories from
the image's tmpfiles and storage table:

```sh
sudo systemctl start image-update.service
sudo systemctl reboot
```

After reboot:

```sh
jq -e '.transports.docker["docker.io/henrygd/beszel"][0].type == "insecureAcceptAnything"' \
  /etc/containers/policy.json
jq -e '.transports.docker["docker.io/henrygd/beszel-agent"][0].type == "insecureAcceptAnything"' \
  /etc/containers/policy.json
test -d /var/lib/state/beszel && echo state-dir
test -d /var/lib/cache/beszel-agent && test -d /var/lib/cache/beszel-socket && echo cache-dirs
sudo systemctl start tailscale-serve.service
tailscale serve status | grep dashboard
```

### 5.23 Deploy the Beszel hub

The hub publishes only `127.0.0.1:8090`; `svc:dashboard` fronts it.

```sh
sudo podman pull docker.io/henrygd/beszel:latest
sudo systemctl restart materia-update.service
sudo journalctl -u materia-update.service -b --no-pager | tail -80
systemctl status beszel.service beszel-network.service --no-pager
curl -fsS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8090
sudo ss -ltnp | grep ':8090'
sudo podman port beszel
sudo stat -c '%U:%G %a %n' /var/lib/state/beszel   # root:root 750
tailscale serve status | grep dashboard
```

First boot is interactive: open `https://dashboard.stonecat-jazz.ts.net`, create
the admin account, add System `smortress` with Host/IP
`/beszel_socket/beszel.sock`, and copy the public key. Create a token at
`/settings/tokens` (`smortress`). Neither value goes into Git or chat.

### 5.24 Add the Beszel agent's secrets

Add the hub-generated key and token under `components.beszel` in the central
vault; values enter Git only as SOPS ciphertext:

```sh
sops --config .sops.yaml units/materia/state/secrets/vault.yml
uv run --locked --all-packages homelab-tooling materia-vault check
git add units/materia/state/secrets/vault.yml
git commit -m "feat(beszel): add the agent key and token"
```

After merge and publish, on the host:

```sh
sudo systemctl start image-update.service
sudo systemctl reboot
sudo systemctl restart materia-update.service
sudo journalctl -u materia-update.service -b --no-pager | tail -60
sudo podman secret ls | grep beszel
sudo systemctl status beszel-agent.service --no-pager
sudo journalctl -u beszel-agent.service -b --no-pager | tail -60
```

The dashboard's smortress system should turn green. The agent listens on the
shared unix socket, not TCP. The agent runs as `container_runtime_t` at MCS `s0`
to reach the rootful Podman socket; the `homelab.cil` policy carries the
`container_t -> container_runtime_t` connectto allow. `connect: permission
denied` in the hub log means an older image; check `ausearch -m avc -ts recent`
and boot the image with the rule.

### 5.25 Enable the Beszel agent

After §5.24 is green, merge the manifest `[Install]` section and service row,
then:

```sh
sudo systemctl restart materia-update.service
systemctl is-active beszel beszel-agent
sudo journalctl -u beszel-agent.service -b --no-pager | tail -60
sudo podman exec beszel-agent zpool list
sudo podman exec beszel-agent smartctl --scan
sudo podman exec beszel-agent smartctl -H /dev/nvme0
sudo ls -l /var/lib/cache/beszel-socket/beszel.sock
sudo ss -ltnp | grep ':8090'          # only 127.0.0.1
sudo ss -ltnp | grep ':45876'         # no listener
sudo podman port beszel beszel-agent  # only 127.0.0.1:8090
/usr/libexec/storage-layout service_paths_for beszel  # /state/beszel
/usr/libexec/storage-layout path_backed_up /var/lib/cache/beszel-agent; echo "exit $?"  # 1
```

The agent mounts the host system D-Bus socket with `SERVICE_PATTERNS=*.service`
so the dashboard reports systemd unit health.

### 5.26 Apply Navidrome as a Materia component

`navidrome` lives at `units/materia/state/components/navidrome/`; the backup
plane covers `/raw/music` and `/state/navidrome`; `AutoUpdate=registry` moves
the upstream tag.

```sh
sudo systemctl restart materia-update.service
sudo journalctl -u materia-update.service -b --no-pager | tail -80
systemctl status navidrome.service navidrome-network.service --no-pager
sudo podman port navidrome                    # 127.0.0.1:4533
sudo podman network inspect navidrome --format '{{.Name}} {{.Options}}'
curl -fsS https://navidrome.<tailnet>.ts.net/ping
systemctl is-active opdshelf.service beszel.service immich-server.service
```

`/ping` must answer and unrelated apps stay active.

### 5.28 Shared-network recovery

#### Recovery matrix for the shared networks

The shared networks use `NetworkDeleteOnStop=true`: stopping a network's
Quadlet unit deletes its bridge, and a failed or interrupted apply can leave
the bridge absent. Every consumer is listed in its component manifest's
`RestartedBy`, so a Materia apply recreates the network and restarts only those
consumers:

| Network file | Unit | Bridge | Expected dependent restarts |
| --- | --- | --- | --- |
| `agent-local.network` | `agent-local-network.service` | `systemd-agent-local` | `agent-local`, `agent-model` |
| `agent-gateway.network` | `agent-gateway-network.service` | `systemd-agent-gateway` | `agent-local`, `agentgateway`, `agentgateway-egress`, `ffsclient-history` |
| `agent-immich.network` | `agent-immich-network.service` | `systemd-agent-immich` | `agentgateway`, `immich-server` |
| `agent-egress.network` | `agent-egress-network.service` | `systemd-agent-egress` | `agentgateway-egress` |
| `collectors.network` | `collectors-network.service` | `collectors` | `mbsync`, `vdirsyncer`, `finance` |
| `immich.network` | `immich-network.service` | `systemd-immich` | `immich-postgres`, `immich-valkey`, `immich-machine-learning`, `immich-server` |

The three collector services `mbsync`, `vdirsyncer` and `finance` use the
dedicated `collectors` bridge and mount their component secrets under
`/run/secrets`; recreating that bridge restarts only those three, never an
agent service. `ffsclient-history` joins the sealed `agent-gateway.network`
bridge at `10.89.75.5` behind the egress proxy. `agentgateway-egress` remains
the only member of `agent-egress.network`; the broker and proxy share
`agent-gateway.network`, and `agent-immich.network` connects the broker to
`immich-server`.

#### Recover a missing shared network

Audit every attachment first, including stopped containers and foreign
containers another owner started. Start the network unit before its consumers,
and do not touch services outside the matrix row. The variables shown are for
`agent-local`; replace them with the row of the network being recovered.

<!-- network-recovery:missing -->
```sh
net=systemd-agent-local
unit=agent-local-network.service
consumers="agent-local.service agent-model.service"
sudo systemctl start "$unit"
sudo systemctl start $consumers
sudo podman network inspect "$net" --format '{{.Name}} {{.Options}} {{.Subnets}}'
```

#### Clear a refused network removal

`podman network rm` refuses while any container is attached, including a
stopped container or a foreign container that does not belong to this component.
Stop the expected Materia consumers, inspect every attachment by name and
status, remove only the expected consumer containers, and disconnect an unknown
or stopped foreign container only after its owner has stopped it; never remove a
foreign container. Then remove the stale bridge and start the network and its
expected consumers again. The bridge is recreated by its network unit.

<!-- network-recovery:blocked -->
```sh
net=systemd-agent-local
unit=agent-local-network.service
consumers="agent-local.service agent-model.service"
containers="agent-local agent-model"
foreign=foreign-db   # replace with the actual foreign container name
sudo systemctl stop $consumers
sudo podman ps -a --filter "network=$net" --format '{{.Names}}\t{{.Status}}'
sudo podman rm -f $containers 2>/dev/null || true
sudo podman network disconnect "$net" "$foreign" 2>/dev/null || true
if sudo podman network exists "$net"; then
  sudo podman network rm "$net"
fi
sudo systemctl start "$unit"
sudo systemctl start $consumers
```

Verify the recovered bridge, its options and the restarted consumers; no
unrelated application or network changes:

```sh
sudo podman network inspect "$net" --format '{{.Name}} {{.Options}} {{.Subnets}}'
sudo podman ps --format '{{.Names}} {{.Status}}'
systemctl is-active "$unit" $consumers
```

### 5.29 Verify rebuildable cache storage

`tank/cache` at `/var/lib/cache` is the pool's rebuildable lifecycle root and
never a backup root: no Restic repository walks it, and cache content is
regenerated rather than restored. The storage table carries no quotas or atime
tuning, and the image's minimal `homelab.conf` has no cache paths or age-based
blob cleanup rules.

```sh
sudo zfs list -H -o name,mountpoint,canmount tank/cache
sudo findmnt /var/lib/cache
```

Expected: `tank/cache /var/lib/cache on`; the cache lifecycle dataset and
`init-zpool` remain the boot contract, while per-application cache directories
are created and bounded by their consumers.

The storage helpers (`storage-layout`, `init-zpool`, `zfs-ready` and
`init-data-luks`) are `homelab.boot_helper.cli` commands; the image installs
only the tiny `homelab-boot-helper` package in `/usr/libexec/homelab/venv` and
keeps each stable `/usr/libexec/<command>` path as a tiny shim that runs
`exec /usr/libexec/homelab/venv/bin/python -m homelab.boot_helper.cli <command> "$@"`
so existing systemd units and host-jobs scripts keep their contracts. The
image carries no `check*.py` module, no `/usr/lib/homelab/tooling-src`, and no
full `homelab-tooling` CLI.

### 5.30 Deploy the Warpgate component on smortress

Warpgate is the permanent host-access broker. Its image is pinned by immutable
OCI index digest,
`ghcr.io/warp-tech/warpgate@sha256:0105e9c3ff9ed2d65a064973410db578eeeead7fb756e3a38f9dbb01e5f6ef5b`,
resolved from the reviewed upstream release tag `v0.32.0` (the GHCR tag is
`0.32.0`, upstream commit `6e9188430b8f71f48b7e0d5183a8c7f594236a91`) on
2026-12-20. The same immutable digest is recorded in the catalog comment,
`warpgate.container`, `warpgate-bootstrap.service`, `warpgate-gitops.service`
and their tests; changing any copy alone is a failed review. The catalog row lives in
`units/tooling/src/homelab/tooling/_catalog.py`; the server policy accepts only
the exact `ghcr.io/warp-tech/warpgate` repository, and `state/warpgate` maps to
`/var/lib/state/warpgate` owned `1000:1000` at `0750`. The digest is a
deliberate hold — there is no `AutoUpdate=registry` — because database
migrations and access-control behavior make automatic updates inappropriate.

First roll out the server bootc image carrying the catalog row, policy entry and
storage row, and prove it before applying any Warpgate component state:

```sh
gh workflow run publish.yml
gh run watch --repo smores56/homelab
read -r ref     # the `pin: ` line from the run summary
printf '%s\n' "$ref" > units/hosts/server/state/ignition/operator/derived-image
```

On smortress, stage and boot the deployment, then prove the booted image and
layout:

```sh
sudo systemctl start image-update.service
sudo bootc upgrade --apply
sudo systemctl reboot
# after reboot
sudo bootc status --json
jq -e '."transports"."docker"["ghcr.io/warp-tech/warpgate"][0].type == "insecureAcceptAnything"' /etc/containers/policy.json
uv run --locked --all-packages homelab-tooling quadlet-images app-image-ref warpgate
sudo /usr/libexec/init-zpool
sudo stat -c '%u:%g %a %n' /var/lib/state/warpgate
sudo zfs list tank/state
```

Expected: `bootc status` reports the booted image from the published
`server:latest` digest, the policy entry prints `true`, `app-image-ref warpgate`
prints `ghcr.io/warp-tech/warpgate@sha256:0105e9c3ff9ed2d65a064973410db578eeeead7fb756e3a38f9dbb01e5f6ef5b`,
`stat` prints `1000:1000 750 /var/lib/state/warpgate`, and `zfs list tank/state`
shows no separate `tank/state/warpgate` dataset.

Warpgate's SQLite database, generated TLS pair, SSH keys and recordings live
under `/var/lib/state/warpgate`; the committed
`/var/lib/materia/components/warpgate/warpgate.yaml` is mounted read-only at
`/etc/warpgate/warpgate.yaml`. The component declares the three runtime-vault
secrets `components.warpgate.warpgate-encryption-key` (base64 32-byte
`openssl rand -base64 32`), `warpgate-admin-password` and
`warpgate-admin-token` (`openssl rand -hex 32`). Edit the vault as the operator
and apply component state:

```sh
sops --config .sops.yaml units/materia/state/secrets/vault.yml
git add units/materia/state/secrets/vault.yml
git commit -m 'chore(secrets): add Warpgate runtime secrets'
sudo systemctl restart materia-update.service
```

`warpgate-bootstrap.service` is a root oneshot gated by the marker
`/var/lib/state/warpgate/.bootstrap-complete`, never by database existence. It
removes any stale throwaway `bootstrap.yaml`, runs the pinned image as uid 1000
with `--pull=always --network none --read-only`, the state mount labelled `:z`,
and the admin-password and encryption-key Podman environment secrets, then
runs `unattended-setup` with session recording on and target host-key
verification `auto-reject`. After setup it verifies `db/db.sqlite3`,
`tls.certificate.pem` and `tls.key.pem` are nonempty and owned by uid 1000,
atomically writes the marker owned `1000:1000` mode `0600`, and removes the
throwaway config. Any failure leaves the marker absent so the next start
retries; retrying is safe because `create_user` logs an existing admin without
replacing its credentials, existing SSH keys are preserved, and `install_tls`
rewrites the TLS pair. The admin password is read from the Podman secret
`WARPGATE_ADMIN_PASSWORD`, never from argv. The steady container then runs the
same pinned digest with `--skip-securing-files --config
/etc/warpgate/warpgate.yaml run --enable-admin-token`, the encryption-key and
admin-token environment secrets, read-only rootfs, host network, no published
ports, and loopback-only HTTP/SSH listeners (`127.0.0.1:18020`/`18021`).
`--pull=always` lets a cold or restored host pull the digest without a local
copy.

Prove the bootstrap, container boundary and loopback listener:

```sh
systemctl is-active warpgate.service
journalctl -u warpgate-bootstrap.service -b --no-pager
sudo stat -c '%u:%g %a %n' /var/lib/state/warpgate/.bootstrap-complete \
  /var/lib/state/warpgate/db/db.sqlite3 /var/lib/state/warpgate/tls.certificate.pem \
  /var/lib/state/warpgate/tls.key.pem
sudo podman inspect warpgate --format '{{.Config.Image}} {{.Config.User}} {{.HostConfig.NetworkMode}} {{.HostConfig.ReadonlyRootfs}} {{json .HostConfig.PortBindings}}'
curl --cacert /var/lib/state/warpgate/tls.certificate.pem \
  https://localhost:18020/@warpgate/api/info
ss -ltnH | grep -E ':(18020|18021)\b'
```

Expected: `warpgate.service` is `active`; the bootstrap journal shows one
unattended setup and the marker exists owned `1000:1000` mode `0600` with
nonempty DB/TLS artifacts; the inspect line shows the pinned image, uid
`1000:1000`, `host` network, `true` read-only rootfs, and no port bindings;
the loopback `/api/info` probe answers and `ss` shows HTTP/SSH bound only on
`127.0.0.1`. A later start skips the bootstrap once the marker exists. To
prove the marker gate and interrupted-run retry, keep a copy of the state
aside, remove only `.bootstrap-complete`, start the bootstrap again and confirm
it succeeds while the admin user row remains; on a cold state directory remove
the local image with `sudo podman rmi <digest>` and confirm the next bootstrap
pulls the digest with `--pull=always`. The SQLite parameters seeded by
bootstrap are readable with `sudo python3 -m sqlite3
/var/lib/state/warpgate/db/db.sqlite3 'select * from parameters;'`; they show
recording enabled and `auto_reject` host-key verification.

**The static admin token is full admin-API authority independent of any user
session.** `--enable-admin-token` reads `WARPGATE_ADMIN_TOKEN` from the
`materia-warpgate-admin-token` Podman environment secret; every admin API
permission is granted without a session or TOTP. It stays inside smortress
root's accepted blast radius, is never placed in git, argv, logs or the agent
context, and is rotated by editing `components.warpgate.warpgate-admin-token`
ciphertext in `units/materia/state/secrets/vault.yml`, committing, running
`sudo systemctl restart materia-update.service` to restage the
`materia-warpgate-admin-token` Podman secret, and restarting
`warpgate.service`; the old token stops working after the restart.

Read Warpgate's generated SSH client keys from the admin UI or the pinned
image (the private halves stay encrypted in Warpgate's database; only public
lines leave). The bootstrap initially marks `client-ed25519`, `client-rsa` and
`client-mldsa44-ed25519` default; §5.34 selects `client-ed25519` as the single
default before targets are applied:

```sh
sudo podman run --rm --pull=always --network none --read-only --user 1000:1000 \
  --cap-drop=all --security-opt no-new-privileges --tmpfs /tmp:rw,size=1g \
  --volume /var/lib/state/warpgate:/var/lib/state/warpgate:z \
  --volume /var/lib/materia/components/warpgate/warpgate.yaml:/etc/warpgate/warpgate.yaml:ro,z \
  --secret materia-warpgate-encryption-key,type=env,target=WARPGATE_ENCRYPTION_KEY \
  ghcr.io/warp-tech/warpgate@sha256:0105e9c3ff9ed2d65a064973410db578eeeead7fb756e3a38f9dbb01e5f6ef5b \
  --skip-securing-files --config /etc/warpgate/warpgate.yaml client-keys
```

**Recovery from empty state.** Stop `warpgate.service`, `warpgate-bootstrap.service`
and `warpgate-gitops.service`, move `/var/lib/state/warpgate` aside, and let
the component recreate the empty state with the three vault secrets in place:

```sh
sudo systemctl stop warpgate-gitops.service warpgate.service warpgate-bootstrap.service
sudo mv /var/lib/state/warpgate "/var/lib/state/warpgate.unrecoverable-$(date -u +%Y%m%dT%H%M%SZ)"
sudo systemctl start warpgate-bootstrap.service warpgate.service warpgate-gitops.service
```

A fresh bootstrap regenerates Warpgate's SSH host and client keys. Complete the
empty-state rebuild in this order after the supervisor and marker are up:
rotate the bootstrap admin password and enroll TOTP with the Password+Totp
policy (§5.31); let `warpgate-agent-key.service` register
the `agent` SSH public-key user and replace the broker `known_hosts` entry
(§5.32); clear the RSA and ML-DSA client-key defaults so
`client-ed25519` is the only default; recommit the newly generated
`client-ed25519` public line as
`units/platform/state/ssh/authorized-keys.d/warpgate` and redeploy the
smortress image, edge Ignition/live keys and laptop image before any grants
(§5.34–§5.36); re-seed every target host key through `known-host` or the admin
UI; and verify the committed GitOps state is applied
(`warpgate-gitops.service` journal). The committed public-key line is a valid placeholder until the first
live bootstrap and its private half was discarded, so compare it with the live
`client-keys` output and replace it before grants; never publish a non-live
placeholder as the target key. The `WARPGATE_ENCRYPTION_KEY` in SOPS must
accompany a restored database or stored target credentials are undecryptable;
the key and state backups share custody and are never stored in plaintext in
git. Restoring the state requires the matching encryption key, and a new key
means re-entering target credentials. The full cold-restore and rebuild
command sequence is in §5.33; the pinned release upgrade procedure is §5.37; the
accepted residuals are §5.38 and the live acceptance matrix is §5.39.

### 5.31 Expose the Warpgate admin UI and require password plus TOTP

Warpgate's admin UI is reachable only at
`https://access.stonecat-jazz.ts.net/@warpgate/admin` from an owner device or
the phone on the tailnet. The Service `svc:access` is advertised only on
`svc:access:443` and forwards to `https+insecure://127.0.0.1:18020`; the
`group:owner` grant is the only grant, there is no Funnel, no public exposure
and no host port. Never add another tag's grant to `svc:access`, and never
publish the loopback admin listener directly.

Apply the Tailscale policy and Serve component, then prove the route from an
owner device and observe the absence of broader access:

```sh
# On smortress after the Tailscale policy and host-jobs Serve component apply:
sudo tailscale serve status --json | jq '.Services["svc:access:443"]'
# From an owner device on the tailnet:
curl -fsS -o /dev/null -w '%{http_code}\n' https://access.stonecat-jazz.ts.net/@warpgate/admin
```

The status row shows `svc:access:443` forwarding to
`https+insecure://127.0.0.1:18020`, and the owner request reaches the UI over
the tailnet certificate. From a non-owner tagged device, `svc:access` is not
reachable; there is no Funnel or public listener.

On first login use the bootstrap `admin` account and the current
`warpgate-admin-password` value from the vault (read it as the operator, never
paste it into a ticket, shell history or log), then immediately rotate it in the
admin UI. Update `components.warpgate.warpgate-admin-password` in
`units/materia/state/secrets/vault.yml` to the same new value and commit the
ciphertext, so a future recovery uses the current password rather than the
bootstrap one. Enroll the admin account's TOTP credential from the account
settings and store no TOTP secret in git or logs.

Set the `admin` user's HTTP credential policy in the admin user settings to
require both `Password` and `Totp`. Leave the global MFA switch off: enabling
global MFA would block Warpgate's key-only SSH agent path, while the per-user
HTTP policy is what gates the admin UI. Prove the policy by logging out and
attempting an admin login with the password alone: it is refused/stopped at the
TOTP challenge and grants no session; logging in with password and the enrolled
TOTP reaches the admin UI. The phone's tailnet browser is the owner's emergency
admin path and receives the same owner-only Service, password and TOTP gates.
The initial bootstrap password works only until rotated; changing the vault
afterward does not change the database password until this rotation or recovery
step is applied.

**Recover admin access if the password or TOTP is lost.** Stop
`warpgate.service`, run Warpgate's own interactive `recover-access admin` on the
pinned digest with the state and committed config mounted, then start the
service again. The command adds a new password credential and temporarily sets
the admin HTTP policy to password-only; it does not silently weaken the agent
user or global MFA. Keep the owner-only Service limit in place and repair the
policy immediately after logging in:

```sh
sudo systemctl stop warpgate.service
sudo podman run -it --rm --pull=always --network none --read-only \
  --user 1000:1000 --cap-drop=all --security-opt no-new-privileges \
  --tmpfs /tmp:rw,size=1g \
  --volume /var/lib/state/warpgate:/var/lib/state/warpgate:z \
  --volume /var/lib/materia/components/warpgate/warpgate.yaml:/etc/warpgate/warpgate.yaml:ro,z \
  --secret materia-warpgate-encryption-key,type=env,target=WARPGATE_ENCRYPTION_KEY \
  ghcr.io/warp-tech/warpgate@sha256:0105e9c3ff9ed2d65a064973410db578eeeead7fb756e3a38f9dbb01e5f6ef5b \
  --skip-securing-files --config /etc/warpgate/warpgate.yaml recover-access admin
sudo systemctl start warpgate.service
```

Immediately log in over the owner-only Service, remove any stale TOTP
credential and enroll a fresh TOTP credential if the old one is unavailable,
reset the admin HTTP credential policy to require both `Password` and `Totp`,
repeat the password-only refusal proof, and update
`components.warpgate.warpgate-admin-password` in the vault to the new password
ciphertext. Never paste the password, TOTP secret or recovery transcript into a
ticket, shell history or log.

### 5.32 Give the coding sandbox the broker path and operator grant control

Warpgate's access Service carries both owner-only admin HTTPS on 443 and the
coding sandbox's static SSH broker path on raw TCP 2222. The tailnet policy has
exactly two grants on `svc:access`: `group:owner -> svc:access:443` (the admin
UI) and `tag:smortress -> svc:access:2222` (the broker). No other tag reaches
either port, there is no Funnel, and no public or host port is opened. The
sandbox shares `tag:smortress` with smortress and therefore has direct TCP
reach to edge/laptop port 22 once those future target grants exist; that tag
is the shared host/sandbox identity, not a network boundary against future
target grants. Targets accept only Warpgate's single client public key, the
agent holds no target key, and the agent never receives a target key or the
Warpgate admin token.

The Serve reconciler declares both Service routes on smortress: the admin
route `https+insecure://127.0.0.1:18020` on HTTPS 443 and the SSH broker route
`tcp://127.0.0.1:18021` on TCP 2222:

```sh
tailscale serve --bg --service=svc:access --https=443 https+insecure://127.0.0.1:18020
tailscale serve --bg --service=svc:access --tcp=2222 tcp://127.0.0.1:18021
```

The Serve script's
`declared_services` list includes `svc:access`; stale Services it does not name
are cleared, and neither declared route is Funnel. After applying the
Tailscale policy and host-jobs component, verify on smortress:

```sh
sudo tailscale serve status --json | jq '.Services | with_entries(select(.key | startswith("svc:access")))'
```

The output shows `svc:access:443` forwarding to
`https+insecure://127.0.0.1:18020` and `svc:access:2222` forwarding to
`tcp://127.0.0.1:18021`. The policy's admitted set keeps `tag:vps`,
`tag:probe` and `tag:untrusted` off both ports and gives `tag:smortress` only
the 2222 broker port.

The grant wrapper's Python module is baked into the server bootc image, not
delivered by Materia component state. Publish the updated server image and
upgrade/reboot smortress before the live wrapper proof:

```sh
gh workflow run publish.yml
gh run watch --repo smores56/homelab
# update units/hosts/server/state/ignition/operator/derived-image from the run summary
sudo systemctl start image-update.service
sudo bootc upgrade --apply
sudo systemctl reboot
```

The Materia `agent` component owns the smortress broker keypair and
server-only SSH host-alias config. There is no OS agent account: the operator
stages the keypair in the coding agent's state tree at
`/var/lib/state/agent/coding/.ssh/id_ed25519_warpgate` (owned by `1000:1000`,
directory `0700`, private key `0600`, public half derived from the private key
and installed `0644`). The shared `agent-config` entrypoint links the `agent`
component's managed `templates/coding/ssh-config.txt` (mounted read-only at
`/opt/agent-ssh-config`) at `$HOME/.ssh/config` inside the rootful numeric
`1000:1000` container. The private key never enters git, logs or
the Warpgate admin token context. The managed config maps each Warpgate target
hostname to the broker URL:

```sh
ssh smortress
ssh smoresnet
ssh smorespro
```

Each alias resolves to `HostName access.stonecat-jazz.ts.net`, `Port 2222`,
`User agent:%n`, `IdentityFile ~/.ssh/id_ed25519_warpgate`,
`IdentitiesOnly yes`, `UserKnownHostsFile ~/.ssh/known_hosts` and
`StrictHostKeyChecking yes`; `%n` substitutes the target name. The container's
`HOME` is `/var/lib/state/agent/coding`, so `ssh -G smortress` inside
`agent-coding` resolves the managed config, state-tree broker key and
`known_hosts` without any host bind of the owner home. Check the resolved config with
`ssh -G smortress` (and confirm `IdentityFile` and `UserKnownHostsFile` resolve
under the per-agent state tree); the underlying full connection shape remains
equivalent to:

```sh
ssh -i ~/.ssh/id_ed25519_warpgate -p 2222 agent:<target>@access.stonecat-jazz.ts.net
```

On smortress the Warpgate component's root `warpgate-agent-key.service` registers
the public key automatically after `warpgate-bootstrap.service`,
`warpgate.service` and `warpgate-gitops.service` at boot, and
`warpgate-agent-key.service` starts after key creation or rotation. Its manifest row sets
`Type = "unit"` and `Oneshot = true` to match the unit's non-`RemainAfterExit`
handling; omitting `Oneshot = true` makes Materia treat the successful exit as
a failed apply and roll back. It calls
`warpgate-access.sh sync-agent-key`, which ensures Warpgate user `agent` exists
with only that matching SSH public-key credential, SSH credential policy
`PublicKey` only, and no password or TOTP fallback, no admin role and no access
role, while leaving operator-managed role assignments untouched and ensuring no
default role grants a target. Run or inspect the sync explicitly with:

```sh
sudo systemctl start warpgate-agent-key.service
sudo journalctl -u warpgate-agent-key.service --no-pager
sudo /var/lib/materia/scripts/warpgate-access.sh sync-agent-key /var/lib/state/agent/coding/.ssh/id_ed25519_warpgate.pub
```

The Warpgate admin UI may still be used to inspect the `agent` user and manage
grants; no manual public-key copy-paste is required. To rotate the broker key,
remove `/var/lib/state/agent/coding/.ssh/id_ed25519_warpgate` and its `.pub`,
stage a replacement keypair owned by `1000:1000` (directory `0700`, private key
`0600`), then start `warpgate-agent-key.service`, which replaces the stale
Warpgate credential.

The sandbox's only broker path is that `svc:access:2222` Service path. Seed its
`~/.ssh/known_hosts` line for `[access.stonecat-jazz.ts.net]:2222` only after
comparing smortress's loopback `ssh-keyscan -p 18021 127.0.0.1` output with the
Service-path scan from the sandbox; both must carry the same Warpgate host key:

```sh
ssh-keyscan -T 5 -p 18021 127.0.0.1
ssh-keyscan -T 5 -p 2222 access.stonecat-jazz.ts.net
ssh-keyscan -T 5 -p 2222 access.stonecat-jazz.ts.net | grep -v '^#' |
  sudo install -o 1000 -g 1000 -m 0600 /dev/stdin \
    /var/lib/state/agent/coding/.ssh/known_hosts
```

The seeded entry must have the `[access.stonecat-jazz.ts.net]:2222` host
pattern. On a broker rebuild, its generated host key changes: re-compare the
loopback and Service scans, replace the agent's `known_hosts` line, and expect
a mismatch to fail closed. Never disable `StrictHostKeyChecking` or
`known_hosts`; an unknown broker key must fail rather than prompt.

The root-only wrapper lives at `/var/lib/materia/scripts/warpgate-access.sh`.
It refuses non-root callers, reads `materia-warpgate-admin-token` from the
Podman secret `--showsecret` into a pipe (never argv, a file, an environment
variable or a log), and runs the explicit image venv command
`/usr/libexec/homelab/venv/bin/python -m homelab.boot_helper.cli warpgate-access`
with the token on stdin. The CLI validates inputs, fails closed on non-2xx or
malformed API responses, and talks HTTPS to `https://localhost:18020` using
`/var/lib/state/warpgate/tls.certificate.pem` as the trust anchor with
hostname verification enabled. Use it as root:

```sh
sudo /var/lib/materia/scripts/warpgate-access.sh grant agent smortress-root --ttl 30m
sudo /var/lib/materia/scripts/warpgate-access.sh grant agent smortress-root --ttl 2h
sudo /var/lib/materia/scripts/warpgate-access.sh grant agent smortress-root --permanent
sudo /var/lib/materia/scripts/warpgate-access.sh revoke agent smortress-root
sudo /var/lib/materia/scripts/warpgate-access.sh status agent
sudo /var/lib/materia/scripts/warpgate-access.sh known-host HOST PORT KEY_TYPE KEY_BASE64
```

`grant` defaults to `--ttl 30m`, accepts any positive simple duration such as
`30m` or `2h` with no hard maximum, and rejects zero, negative, invalid and
mutually exclusive `--ttl`/`--permanent` combinations. An active assignment's
re-grant updates its `expires_at` through the admin API; an absent, expired or
revoked assignment is created/re-activated. `revoke` deletes the assignment
(soft revocation) and closes the sessions admitted by that role synchronously.
`status [USER]` resolves names to IDs and prints one line per assignment with
user, role, expiry and `active`/`expired`/`inactive` state. For a user with no
assignments, `status agent` prints an empty assignment list and no token.

**One grant is a time window, not a per-session approval.** Warpgate's
role-assignment `expires_at` lets the user open multiple sessions and reconnect
while the window is open; there is no per-session approval. The TTL is soft
discipline, not a hard maximum: keep it short for routine work and use
`revoke` immediately when finished. Warpgate's sweep closes live proxied SSH
sessions once `expires_at` passes and denies new logins; root persistence or
target-side processes are not undone or killed by expiry or revocation.

**Operator quick reference.** Both paths operate the same runtime role
assignments, SSH known hosts and audit/recordings; GitOps never contains a
user-role assignment.

| Action | Password+TOTP admin UI (`https://access.stonecat-jazz.ts.net/@warpgate/admin`) | Root wrapper on smortress (from the operator laptop: `ssh -A smortress` then `sudo`) |
| --- | --- | --- |
| Grant a role for a window | Users page: assign `smortress-root`, `smoresnet-root` or `smorespro-root` to `agent` with an expiry | `sudo /var/lib/materia/scripts/warpgate-access.sh grant agent smortress-root --ttl 30m` (or `--ttl 2h` / `--permanent`; no hard maximum) |
| Extend/change an active expiry (PUT) | Edit the active assignment's expiry so it moves forward | Re-run `grant agent <role> --ttl ...`; an active assignment is updated through PUT |
| Revoke immediately (DELETE) | Delete/revoke the assignment | `sudo /var/lib/materia/scripts/warpgate-access.sh revoke agent <role>` |
| Check assignments | Users page or `status` wrapper | `sudo /var/lib/materia/scripts/warpgate-access.sh status agent` |
| Add or replace a target host key | SSH known-hosts page: delete old, add verified `ssh-ed25519` line | `sudo /var/lib/materia/scripts/warpgate-access.sh known-host HOST PORT KEY_TYPE KEY_BASE64` |
| Observe sessions/recordings | Sessions, audit and recordings pages | Admin UI audit/recording views; `journalctl -u warpgate-bootstrap.service warpgate-gitops.service` on smortress |

**Approval paths and touch.** The admin UI at
`https://access.stonecat-jazz.ts.net/@warpgate/admin` is always available from
the owner device or phone after password and TOTP, and can grant, revoke,
change expiry and pre-seed known hosts directly. The sudo wrapper is the
hardware-touch path: forward the SSH agent (`ssh -A`) so the existing
`pam_rssh` sudo rule can ask for a YubiKey touch. Sudo PAM also falls back to a
password and caches a sudo ticket for 30 minutes per TTY, so touch is the
preferred factor, not a strict requirement; the admin UI password+TOTP path
remains the fallback and can perform every operation itself. The static admin
token used by the wrapper holds every admin API permission independent of any
user session and is inside smortress root's accepted blast radius. A smortress
root grant can read the token, encryption key, SQLite DB, recordings and stored
target client keys, including keys that reach the edge/laptop outside Warpgate's
TTL (the accepted smortress collapse).

Pre-seed target host keys before granting, because the bootstrap sets target
host-key verification to `AutoReject`: an unknown or wrong target key is
rejected rather than prompting the agent. Obtain the target's public host key
from the target's own `/etc/ssh/ssh_host_ed25519_key.pub` (preferred) or a
verified `ssh-keyscan -p 22 HOST` line, verify it out-of-band, and add the
public line with `known-host HOST PORT ssh-ed25519 KEY_BASE64` (for the local
smortress target, `HOST=127.0.0.1 PORT=22`; edge and laptop use their tailnet
names and port 22). To replace a changed or rebuilt target key, delete the old
known-host entry in the admin UI SSH known-hosts page (or admin API), add the
verified new line with `known-host`, and retry the connection; never switch
verification to `prompt` or `ignore`.

Live wrapper proof after the image rollout and component apply: run the
wrapper as a non-root login user and confirm it refuses and cannot read the
Podman secret; as root via sudo (preferred touch, with password/cached-ticket
fallback documented) run `status agent` and confirm an empty assignment list
with no token in output; check that no token appears in shell history, process
argv or logs. A test/unknown target host key must be rejected under
`AutoReject`, never turned into an agent prompt; `known-host` itself posts
public key material only.

### 5.33 Warpgate state is outside backups

The Warpgate component's state is not on the restic backup plane: the grouped
`backups` component contains no Warpgate service, profile, backup unit or timer instance,
and `/var/lib/state/warpgate` is not backed up. The tree holds the encrypted
SQLite database, TLS material, generated SSH keys, bootstrap marker and session
recordings; protect the host storage and the SOPS
`components.warpgate.warpgate-encryption-key` as sensitive material.

**The SOPS `WARPGATE_ENCRYPTION_KEY` must accompany any copied database.**
Opening a copied `db/db.sqlite3` without the matching runtime-vault key leaves
stored target credentials undecryptable and target logins fail closed; use a
different key only with a fresh bootstrap. Never store the key in plaintext in
git or beside a state copy. Decrypt and confirm the matching key is staged in
the `materia-warpgate-encryption-key` Podman secret before starting
`warpgate.service`.

**Fresh bootstrap.** Stop Warpgate and its writers, move
`/var/lib/state/warpgate` aside, put or restore all three runtime-vault secrets
(especially a new `WARPGATE_ENCRYPTION_KEY`, `warpgate-admin-password` and
`warpgate-admin-token`), commit the vault ciphertext, and let
`materia-update.service` stage the Podman secrets. Then start
`warpgate-bootstrap.service`, `warpgate.service` and `warpgate-gitops.service`
so the existing component and pinned image recreate empty state:

```sh
sudo systemctl stop warpgate-gitops.service warpgate.service warpgate-bootstrap.service
sudo mv /var/lib/state/warpgate "/var/lib/state/warpgate.unrecoverable-$(date -u +%Y%m%dT%H%M%SZ)"
sudo systemctl restart materia-update.service
sudo systemctl start warpgate-bootstrap.service warpgate.service warpgate-gitops.service
```

A fresh bootstrap generates new SSH host and client keys: clear the RSA and
ML-DSA client-key defaults so `client-ed25519` is the only default, recommit
the newly generated `client-ed25519` public line as
`units/platform/state/ssh/authorized-keys.d/warpgate` and redeploy the
smortress image, edge Ignition/live keys and laptop image before any grants;
re-seed every target host key through `known-host` or the admin UI, update the
agent's broker `known_hosts` line for the new Warpgate host key, recreate the
admin password/TOTP policy, let `warpgate-agent-key.service` register
the `agent` SSH public-key user, and re-apply Warpgate GitOps
roles/targets. Recordings from before the rebuild are gone if
the state backup is unavailable.

### 5.34 Make smortress the first Warpgate root target and prove the grant window

After the bootstrap runs, Warpgate has three default SSH client keys:
`client-ed25519`, `client-rsa` and `client-mldsa44-ed25519`. A target with
`auth: {kind: publickey}` and no `key_id` is offered every default key, so trim
the set first: in the admin UI SSH Keys page (or the admin API) clear
`is_default` on or delete `client-rsa` and `client-mldsa44-ed25519`, leaving
`client-ed25519` as the sole default. Read the `client-ed25519` public line with
the pinned `warpgate client-keys` command in §5.30 (or copy it from the admin
UI) and commit that single OpenSSH Ed25519 public-key line as
`units/platform/state/ssh/authorized-keys.d/warpgate`. The private half stays
only in Warpgate's encrypted database: no private key, admin token, password or
operator key enters git or this file. The committed line must be the live
bootstrap's `client-ed25519` key; compare it with the live output and replace
any pre-bootstrap line before publishing the server image. A fresh bootstrap
regenerates host and client keys, so a rebuilt state requires recommitting the
new `client-ed25519` public line and redeploying the smortress image plus the
edge Ignition/live keys and laptop image before any grants.

The smortress image now uses per-user authorized keys:
`/etc/ssh/authorized_keys.d/root` is the shared Warpgate public key file
(`units/platform/state/ssh/authorized-keys.d/warpgate`) and
`/etc/ssh/authorized_keys.d/smores` is the existing operator key file. The
drop-in sets `AuthorizedKeysFile /etc/ssh/authorized_keys.d/%u`,
`PermitRootLogin prohibit-password` and `AllowUsers smores root`, keeps
passwords and keyboard-interactive off everywhere, and keeps the loopback Match
block last re-denying passwords. The build fails if either key file is missing,
empty, wrong type, FIDO, or contains private material, and if root's file does
not match the shared Warpgate public file. Publish the updated server image,
upgrade and reboot smortress, then prove the booted image before any target
proof:

```sh
ssh smortress 'sudo sshd -T -C user=root,host=localhost,addr=127.0.0.1' \
  | tr '[:upper:]' '[:lower:]' \
  | grep -E '^(permitrootlogin|allowusers|authorizedkeysfile) '
sudo ss -ltnp | grep -E ':(18020|18021)\b'
sudo sha256sum /etc/ssh/authorized_keys.d/root
sha256sum units/platform/state/ssh/authorized-keys.d/warpgate
sudo grep -c . /etc/ssh/authorized_keys.d/smores
ssh -i "$HOME/.ssh/id_ed25519" -o IdentitiesOnly=yes -o BatchMode=yes \
  root@smortress true   # expected: Permission denied (publickey)
```

The expected policy lines are `permitrootlogin prohibit-password` (or the
equivalent normalized `permitrootlogin without-password`), `allowusers smores`
and `allowusers root` (sshd prints one line per allowed user), and
`authorizedkeysfile /etc/ssh/authorized_keys.d/%u`; the root file checksum matches the committed
Warpgate public line and the smores file is unchanged. The negative check
proves the smores login key cannot authenticate root. Never weaken the loopback
password denial or point root at the smores file.

The committed GitOps files under
`units/materia/state/components/warpgate/gitops/` define the non-default
`smortress-root` role and the `smortress` target (`roles: [smortress-root]`,
`host: 127.0.0.1`, `port: 22`, `username: root`, `auth: {kind: publickey}`,
with no `ignore`/prompt host-key setting). `warpgate-gitops.service` is a
manifest `Type = "unit"` host oneshot enabled at multi-user, requiring and
ordered after `zfs-ready@state.service`, `warpgate-bootstrap.service` and
`warpgate.service`; it has the bounded healthcheck readiness gate (30 attempts
at 2-second intervals), retries apply at most 3 attempts 5 seconds apart,
pulls the pinned image on every invocation, and mounts state read-write and
config/GitOps read-only with SELinux labels and the encryption-key environment
secret. Validate and inspect it on smortress; `config apply` writes roles and
targets into the database and changes take effect without restarting the
broker:

```sh
sudo systemctl status warpgate-gitops.service --no-pager
sudo journalctl -u warpgate-gitops.service -b --no-pager
sudo podman run --rm --pull=always --network host --read-only --user 1000:1000 \
  --cap-drop=all --security-opt no-new-privileges --tmpfs /tmp:rw,size=1g \
  --volume /var/lib/state/warpgate:/var/lib/state/warpgate:z \
  --volume /var/lib/materia/components/warpgate/warpgate.yaml:/etc/warpgate/warpgate.yaml:ro,z \
  --volume /var/lib/materia/components/warpgate/gitops:/etc/warpgate/gitops:ro,z \
  --secret materia-warpgate-encryption-key,type=env,target=WARPGATE_ENCRYPTION_KEY \
  ghcr.io/warp-tech/warpgate@sha256:0105e9c3ff9ed2d65a064973410db578eeeead7fb756e3a38f9dbb01e5f6ef5b \
  --skip-securing-files --config /etc/warpgate/warpgate.yaml \
  config validate /etc/warpgate/gitops
```

The bootstrap sets target host-key verification to `AutoReject`, never
`ignore`, `auto_accept` or `prompt`. Pre-seed the smortress target host key
before granting by reading the target's
`/etc/ssh/ssh_host_ed25519_key.pub` (second field is the base64 key) or a
verified `ssh-keyscan -p 22 127.0.0.1`, and posting that public line through the
root-only wrapper or the admin UI SSH known-hosts page:

```sh
sudo /var/lib/materia/scripts/warpgate-access.sh known-host 127.0.0.1 22 ssh-ed25519 BASE64_KEY
```

An unknown target host key is refused under `AutoReject` and never becomes an
agent prompt. If the smortress host key changes after a rebuild or reinstall,
delete the old known-host entry in the admin UI (or admin API), add the
verified new public line with `known-host`, and retry; never switch verification
to prompt or ignore.

Run the full smortress grant-window proof from the agent sandbox as the
operator (using the password+TOTP admin UI or the sudo wrapper with the
YubiKey touch; the documented password/30-minute cached-sudo-ticket fallback is
acceptable). Record observed UTC timestamps and screenshots/audit references
without secrets. Confirm `client-ed25519` is the only default client key, the
target host key is pre-seeded, and `/etc/ssh/authorized_keys.d/root` matches the
committed public key. Then:

1. With no role assignment (`warpgate-access.sh status agent` shows an empty
   list), `ssh -i ~/.ssh/id_ed25519_warpgate -p 2222
   agent:smortress@access.stonecat-jazz.ts.net` from `agent-coding` is denied /
   has no authorized target.
2. Grant `smortress-root` for 30 minutes (`warpgate-access.sh grant agent
   smortress-root --ttl 30m` or the admin UI). From `agent-coding` the same
   command opens a root shell on smortress (`id -u` prints `0`); open a second
   session and reconnect while the window remains open, proving one grant allows
   multiple/reconnected sessions and is not a per-session approval.
3. While the assignment is active, update its expiry with `grant ... --ttl 2h`
   (or the admin UI); the active assignment is updated through PUT and `status
   agent` shows the new `expires_at`.
4. Wait for `expires_at`; Warpgate's sweep closes the live proxied SSH sessions
   within the sweep window and new logins fail. Record the expiry and close
   times. Target-side processes are not killed and root persistence is not
   undone by expiry.
5. Grant freshly, open a session, then run `warpgate-access.sh revoke agent
   smortress-root`; the live session closes immediately and new logins fail.
6. Inspect Warpgate's audit log and session recordings for the grant, update,
   expiry close, revoke and session events. Recordings are sensitive and share
   state backup custody.
7. Confirm the agent holds no target key: a direct unbrokered SSH attempt from
   `agent-coding` to smortress root (and the smores-key-as-root negative check
   above) fails or has no usable key. Never move Warpgate's private client key,
   admin token or encryption key into the agent context.

### 5.35 Add the smoresnet edge as a Warpgate root target

The edge's root sshd accepts two public keys through Ignition's
`ssh_authorized_keys_local`: the existing operator login key and the shared
Warpgate public key `units/platform/state/ssh/authorized-keys.d/warpgate`.
The rendered public `units/hosts/edge/state/ignition/edge.json` carries both in
root's authorized keys and no secret or private key; a fresh install consumes
it from first boot. An existing edge does not re-read Ignition, so install the
same shared Warpgate public key into both paths its sshd reads
(`/root/.ssh/authorized_keys` and `/root/.ssh/authorized_keys.d/ignition`) over
the tailnet in the same reviewed change that lands the public key file,
preserving the existing operator key and following
`units/hosts/edge/runbook.md` ("Rotate keys on a running edge"). Verify a new
root session before closing the old one. Never put an operator or Warpgate
private key in Ignition or git.

The edge sshd policy (`05-edge-hardening.conf`) keeps `PermitRootLogin
prohibit-password`, `PasswordAuthentication no`, `PermitEmptyPasswords no`,
`KbdInteractiveAuthentication no` and no agent forwarding, so root logs in by
key only; the public firewalld zone still carries no `ssh` service and the
edge remains public TLS with tailnet-only sshd. The tailnet policy adds exactly
one edge grant for Warpgate: `src = ["tag:smortress"]`, `dst = ["tag:vps:22"]`;
the owner grant and the edge's admitted Services stay unchanged, and
`tag:vps`, `tag:probe` and `tag:untrusted` gain nothing. Because the coding
sandbox shares `tag:smortress`, it can TCP-connect to the edge's port 22
directly; the edge accepts only Warpgate's single `client-ed25519` key and the
sandbox holds no target key, so the direct authentication proof below fails.
That shared host-tag direct reach is an accepted residual.

GitOps now has the non-default `smoresnet-root` role and the `smoresnet` target
(`roles: [smoresnet-root]`, `host: smoresnet.stonecat-jazz.ts.net`, `port: 22`,
`username: root`, `auth: {kind: publickey}`, no host-key `ignore`/prompt
setting); the smortress target and role are unchanged. Apply the component
update, restart `warpgate-gitops.service` (or let Materia's `RestartedBy` do
it), confirm `client-ed25519` is still the only default client key, and check
the service's journal for a clean apply. Pre-seed the edge target host key
through `known-host` or the admin UI after verifying it against the edge's
`/etc/ssh/ssh_host_ed25519_key.pub` (preferred) or a verified `ssh-keyscan -p
22 smoresnet.stonecat-jazz.ts.net`, and record the entry:

```sh
sudo /var/lib/materia/scripts/warpgate-access.sh known-host \
  smoresnet.stonecat-jazz.ts.net 22 ssh-ed25519 BASE64_KEY
```

An unknown edge target host key is refused under `AutoReject`, never turned
into an agent prompt. If the edge is reinstalled or its host key changes,
delete the old known-host entry in the admin UI (or admin API), add the
verified new public line with `known-host`, and retry; never switch
verification to prompt or ignore.

Run the edge grant-window proof from `agent-coding` after `warpgate-access.sh
status agent` shows no standing assignment. Confirm no grant denies the agent
session / reports no authorized target. Grant `smoresnet-root` for a short
window (for example `--ttl 2m`) through the admin UI or the sudo wrapper and
open a root shell on smoresnet; open a second session and reconnect before
expiry to prove the window permits multiple sessions. While active, update the
expiry with a PUT via re-grant (or the admin UI) and observe the new
`expires_at`; wait for expiry and confirm live sessions close within Warpgate's
sweep window and new logins fail; then grant freshly, open a session and
`revoke` it to confirm immediate live-session close. Inspect audit and
recordings for the grant/update/expiry/revoke/session events without committing
contents, and record UTC timestamps and the known-host entry.

Prove the negative direct path from `agent-coding`: TCP 22 to
`smoresnet.stonecat-jazz.ts.net` is reachable because the sandbox shares
`tag:smortress`, but `ssh -o BatchMode=yes -o ConnectTimeout=5 root@smoresnet.stonecat-jazz.ts.net true`
fails authentication because the sandbox has no target key. Confirm the agent
never receives edge private keys, Warpgate's private client key, the admin
token or the encryption key. Expiry and revoke close only the proxied session;
target-side root persistence is not undone.

### 5.36 Add the smorespro laptop as a Warpgate root target

The laptop image now installs `openssh-server` always and enables
`sshd.service` at multi-user. Its shipped drop-in
`units/hosts/laptop/state/rootfs/etc/ssh/sshd_config.d/05-tailnet-ssh.conf`
sets `PermitRootLogin prohibit-password`, `PasswordAuthentication no`,
`KbdInteractiveAuthentication no`, `PermitEmptyPasswords no`,
`PubkeyAuthentication yes`, `AllowUsers root`, `X11Forwarding no`,
`AllowAgentForwarding no`, `AllowTcpForwarding no`,
`AllowStreamLocalForwarding no`, `PermitUserRC no`, `MaxAuthTries 10`,
`LoginGraceTime 60` and
`AuthorizedKeysFile /etc/ssh/authorized_keys.d/warpgate`, with the loopback
`Match Address 127.0.0.1,::1` re-denial of password and keyboard-interactive
auth last. The drop-in keeps the `05-` name because sshd's second parse
re-reads only matching Match blocks with first-obtained-value semantics, so a
later base drop-in such as `90-enable-localhost-passwords.conf` cannot re-enable
password login. The image copies only the shared Warpgate public key
`units/platform/state/ssh/authorized-keys.d/warpgate` to
`/etc/ssh/authorized_keys.d/warpgate`, root-owned 0644, with no operator key
and no private material; its build runs `sshd -t`, asserts the installed key is
the same single Ed25519 line, and checks `sshd -T -C` from a public
`203.0.113.7` address and loopback `127.0.0.1` for every effective directive
above. The build also proves the effective listeners are the default wildcard
pair (`listenaddress [::]:22` and `listenaddress 0.0.0.0:22`) with no
`ListenAddress` in any drop-in: sshd itself listens wildcard, and firewalld
plus the tailnet ACL own the network gate.

The laptop's public firewalld zone
(`units/hosts/laptop/state/rootfs/usr/share/homelab/firewalld/zones/public.xml`)
removes the base's `ssh` service, so while firewalld is healthy the wired and
wireless LAN and public interfaces admit no port 22; the zone keeps
`mdns`, `dhcpv6-client` and Syncthing's `22000/tcp` and `22000/udp`.
`tailscale0` remains in no firewalld zone: firewalld classifies source zones
before interface/default zones and applies the default public zone to unzoned
interfaces, so the shipped source-bound `tailnet.xml` zone admits only `ssh`
from Tailscale's IPv4 range `100.64.0.0/10` without binding `tailscale0`, while
the tailnet ACL limits port 22 to `tag:smortress` and sshd accepts only
Warpgate's root key. Rebuild, publish, stage and reboot the laptop bootc image
before any live proof, following the laptop runbook §11 and §12; do not leave
unrecorded hand edits on the running laptop:

```sh
gh workflow run publish.yml --ref main
# on smorespro:
sudo bootc upgrade --check
sudo systemctl start image-update.service
rpm-ostree status
sudo systemctl reboot
```

After the reboot, prove the effective policy and firewall on the laptop:

```sh
systemctl is-active sshd.service
sudo sshd -T -C user=root,host=localhost,addr=127.0.0.1 \
  | tr '[:upper:]' '[:lower:]' \
  | grep -E '^(permitrootlogin|passwordauthentication|kbdinteractiveauthentication|permitemptypasswords|pubkeyauthentication|allowusers|authorizedkeysfile|allowtcpforwarding|allowstreamlocalforwarding|allowagentforwarding|x11forwarding|permituserrc|maxauthtries|logingracetime) '
sudo sshd -T | tr '[:upper:]' '[:lower:]' | grep -E '^listenaddress '
stat -c '%U:%G %a' /etc/ssh/authorized_keys.d/warpgate
sudo sha256sum /etc/ssh/authorized_keys.d/warpgate
sha256sum units/platform/state/ssh/authorized-keys.d/warpgate
sudo firewall-cmd --state
sudo firewall-cmd --zone=public --list-services   # omits ssh; keeps mdns dhcpv6-client
sudo firewall-cmd --zone=public --list-ports      # 22000/tcp 22000/udp
sudo firewall-cmd --zone=tailnet --list-all       # sources 100.64.0.0/10, only ssh, no interfaces
sudo firewall-cmd --get-active-zones              # public owns wlp0s20f3/etc; tailnet has sources, no interface
sudo nft list chain inet firewalld filter_INPUT_dispatch
```

The effective policy must report `permitrootlogin prohibit-password` (or
`without-password`), `passwordauthentication no`,
`kbdinteractiveauthentication no`,
`permitemptypasswords no`, `pubkeyauthentication yes`, `allowusers root`,
`authorizedkeysfile /etc/ssh/authorized_keys.d/warpgate`, and the forwarding,
X11, user-rc, MaxAuthTries and LoginGraceTime values above; the listener lines
are the two wildcard addresses; the key file is root-owned 0644, one line, and
its checksum matches the committed Warpgate public key (and the live
`client-ed25519` line from §5.34 — replace the committed placeholder with the
live bootstrap key and redeploy the target key material before grants if a
fresh Warpgate bootstrap regenerated it). Never add an operator key to that
path. With firewalld healthy, a direct LAN or public connection to the
laptop's port 22 is refused (`nc -vz <laptop-lan-ip> 22` from another LAN host
fails, as does a public probe); if firewalld is stopped or its public zone is
changed, stop `sshd` or restore the zone immediately and record the exposure.

The tailnet policy adds a `hosts` alias `smorespro = "100.66.148.78"` (the
laptop's current tailnet IPv4) and exactly one grant `src = ["tag:smortress"]`,
`dst = ["smorespro:22"]` in `units/tofu/state/tailscale.tf`. The laptop stays
in `group:owner` and gains no Tailscale tag, so existing owner grants are
unchanged; `tag:vps`, `tag:probe` and `tag:untrusted` cannot reach the laptop
alias port 22, and no other laptop port is granted. Apply the reviewed
tailnet-policy change before grants. On a laptop reinstall or any address
change, read the new address with `tailscale ip -4` on the laptop, update the
`hosts.smorespro` value in `units/tofu/state/tailscale.tf`, the matching
assertion in `units/tofu/tests/test_tailnet_policy.py` and this runbook, and
re-apply the policy immediately; audit for stale aliases so a reused old
address cannot inherit the `tag:smortress` port-22 grant. That old-IP reuse is
an accepted residual: a stale alias grants only TCP 22 to whatever later uses
the address, and authentication still requires Warpgate's key.

GitOps now adds the non-default `smorespro-root` role and the `smorespro`
target (`roles: [smorespro-root]`,
`host: smorespro.stonecat-jazz.ts.net`, `port: 22`, `username: root`,
`auth: {kind: publickey}`, with no `key_id` and no host-key `ignore`/prompt
setting); the smortress and smoresnet roles/targets are unchanged. Apply the
component update, restart `warpgate-gitops.service` (or let Materia's
`RestartedBy` do it), confirm `client-ed25519` is still the only default
client key, and check the service journal for a clean apply. Pre-seed the
laptop target host key through `known-host` or the admin UI after verifying it
against the laptop's `/etc/ssh/ssh_host_ed25519_key.pub` (preferred) or a
verified `ssh-keyscan -p 22 smorespro.stonecat-jazz.ts.net`, and record the
entry:

```sh
sudo /var/lib/materia/scripts/warpgate-access.sh known-host \
  smorespro.stonecat-jazz.ts.net 22 ssh-ed25519 BASE64_KEY
```

An unknown laptop target host key is refused under `AutoReject`, never turned
into an agent prompt. If the laptop is reinstalled or its host key changes,
delete the old known-host entry in the admin UI (or admin API), add the
verified new public line with `known-host`, and retry; never switch
verification to prompt or ignore.

Run the laptop grant-window proof from `agent-coding` after
`warpgate-access.sh status agent` shows no standing assignment. With no grant,
the agent session reports no authorized target / is denied. Grant
`smorespro-root` for a short window (for example `--ttl 2m`) through the admin
UI or the sudo wrapper and open a root shell when the laptop is awake; open a
second session and reconnect before expiry to prove the window permits
multiple sessions and reconnects. While active, update the expiry with a PUT
via re-grant (or the admin UI) and observe the new `expires_at`; wait for
expiry and confirm live sessions close within Warpgate's sweep window and new
logins fail; then grant freshly, open a session and `revoke` it to confirm
immediate live-session close. Inspect Warpgate's audit log and recordings for
the grant/update/expiry/revoke/session events without committing contents, and
record UTC timestamps and the known-host entry. The laptop sleeps and can be
unreachable: a grant works only while it is awake, and expiry still closes
proxied sessions within the sweep once Warpgate runs.

Prove the negative direct path from `agent-coding`: TCP 22 to the laptop is
reachable because the sandbox shares `tag:smortress`, but
`ssh -o BatchMode=yes -o ConnectTimeout=5 root@smorespro.stonecat-jazz.ts.net true`
fails authentication because the sandbox has no target key. Confirm the agent
never receives laptop private keys, Warpgate's private client key, the admin
token or the encryption key. Expiry and revoke close only the proxied session;
target-side root persistence is not undone, and root on smortress can still
reach Warpgate's DB, encryption key, admin token and stored target keys.

The accepted laptop residuals and responses are: the always-on sshd is
additional surface, accepted for remote access; the laptop must be awake for a
grant and may be unreachable while asleep; personal data is reachable during a
root grant; a laptop root grant can compromise the owner's admin device and
pivot to Warpgate admin or other owner assets (response: revoke the grant,
rotate the Warpgate admin password/TOTP/static token as indicated, and
rebuild or reimage the laptop if compromise is suspected); a stopped or changed
firewalld would expose the key-only sshd on LAN/public interfaces (response:
stop `sshd` or restore the firewall zone, check `firewall-cmd` and unit health
after laptop updates and on suspicion; this is not prevented and not a tested
network boundary); a stale hosts alias can follow a reused old address
(response: update the alias on reinstall/address change and audit stale
aliases); and the smortress-root/Warpgate-admin collapse reaches the laptop
target. The phone (`smoresphone`) is not a root target.

### 5.37 Upgrade the pinned Warpgate release

The image is a deliberate digest hold with no `AutoUpdate`. Every release bump
is a reviewed commit, a restore-based migration dry-run and only then a
maintenance rollout; never replace the digest with a moving tag. The current
reviewed release is upstream tag `v0.32.0` (GHCR tag `0.32.0`, commit
`6e9188430b8f71f48b7e0d5183a8c7f594236a91`) resolved to OCI index digest
`sha256:0105e9c3ff9ed2d65a064973410db578eeeead7fb756e3a38f9dbb01e5f6ef5b` on
2026-12-20.

Prepare the bump in a branch by resolving the new release’s immutable OCI
index digest from its reviewed upstream tag and updating every copy together:

- `units/tooling/src/homelab/tooling/_catalog.py` — the `warpgate|...` row and
  its release/date/commit provenance comment;
- `units/materia/state/components/warpgate/warpgate.container`,
  `warpgate-bootstrap.service` and `warpgate-gitops.service` — the pinned
  image in every podman command;
- `units/hosts/server/tests/test_warpgate.py`,
  `units/hosts/server/tests/test_quadlets.py` and
  `units/materia/tests/test_components.py` — the exact digest assertions;
- this runbook — the digest shown in the §5.30–§5.39 commands and provenance.

Run the focused component checks and `mise run check` on a clean tree before
asking for merge. On smortress, stop Warpgate and test the new image against a
copy of the live state before it ever touches the live database:

```sh
sudo systemctl stop warpgate-gitops.service warpgate.service warpgate-bootstrap.service
drill=/var/lib/restic/ssd/drill/warpgate-upgrade
sudo rm -rf "$drill"
sudo mkdir -p "$drill/state"
sudo cp -a /var/lib/state/warpgate "$drill/state/warpgate"
sudo chown -R 1000:1000 "$drill/state/warpgate"
sudo chmod 0750 "$drill/state/warpgate"
sudo chcon -R -t container_file_t "$drill/state/warpgate"
new=ghcr.io/warp-tech/warpgate@sha256:<new-oci-index-digest>
sudo podman run --rm --pull=always --network none --read-only --user 1000:1000 \
  --cap-drop=all --security-opt no-new-privileges --tmpfs /tmp:rw,size=1g \
  --volume "$drill/state/warpgate":/var/lib/state/warpgate:z \
  --volume /var/lib/materia/components/warpgate/warpgate.yaml:/etc/warpgate/warpgate.yaml:ro,z \
  --secret materia-warpgate-encryption-key,type=env,target=WARPGATE_ENCRYPTION_KEY \
  "$new" --skip-securing-files --config /etc/warpgate/warpgate.yaml \
  migrate-database 1000
sudo podman run --rm --pull=always --network none --read-only --user 1000:1000 \
  --cap-drop=all --security-opt no-new-privileges --tmpfs /tmp:rw,size=1g \
  --volume "$drill/state/warpgate":/var/lib/state/warpgate:z \
  --volume /var/lib/materia/components/warpgate/warpgate.yaml:/etc/warpgate/warpgate.yaml:ro,z \
  --volume /var/lib/materia/components/warpgate/gitops:/etc/warpgate/gitops:ro,z \
  --secret materia-warpgate-encryption-key,type=env,target=WARPGATE_ENCRYPTION_KEY \
  "$new" --skip-securing-files --config /etc/warpgate/warpgate.yaml \
  config plan /etc/warpgate/gitops
sudo podman run --rm --pull=always --network none --read-only --user 1000:1000 \
  --cap-drop=all --security-opt no-new-privileges --tmpfs /tmp:rw,size=1g \
  --volume "$drill/state/warpgate":/var/lib/state/warpgate:z \
  --volume /var/lib/materia/components/warpgate/warpgate.yaml:/etc/warpgate/warpgate.yaml:ro,z \
  --secret materia-warpgate-encryption-key,type=env,target=WARPGATE_ENCRYPTION_KEY \
  "$new" --skip-securing-files --config /etc/warpgate/warpgate.yaml client-keys
```

`migrate-database 1000` applies all pending migrations to the scratch copy
(the positive step count bounds how many pending migrations may run); `config
plan` proves the new schema, committed GitOps and encryption key agree, and
`client-keys` proves the restored database opens with the SOPS key. A scratch
failure stops the upgrade. Do not run a destructive down migration as a test or
routine rollback: `migrate-database -1` requires `--destructive`; the rollback
is restoring the operator's pre-upgrade state copy with the matching
`WARPGATE_ENCRYPTION_KEY` and reverting the release commit, or running the fresh
bootstrap in §5.33 if the copy cannot be opened.

After the scratch dry-run passes, merge the reviewed digest change. Publish the
server bootc image carrying the updated catalog/tooling, stage it and reboot
smortress as in §5.30, then let `materia-update.service` apply the updated
component state. Startup runs the pending migrations on the live DB; verify the
new digest in `podman inspect warpgate`, `systemctl is-active warpgate.service
warpgate-gitops.service`, the bounded `warpgate-gitops.service` journal and
loopback `/api/info`, then log in through the owner-only Service, confirm the
existing targets and recordings are present, and run a short grant/revoke check
through §5.39. If startup or GitOps apply fails, stop the services and restore
the operator's pre-upgrade state copy rather than improvising schema rollback.

### 5.38 Accepted Warpgate residuals and responses

These are design boundaries, not claims that the estate prevents them. Each
must stay documented in the runbook and feature; do not weaken checks or
safeguards to make a proof pass.

- **Smortress co-location collapse (accepted).** Root on smortress can read
  Warpgate’s SQLite database, encryption key, static admin token, recordings
  and stored target client keys, including edge/laptop keys usable outside
  Warpgate’s TTL. Response: the trusted-but-fallible model; revoke/rotate and
  rebuild if compromise is suspected, or move the broker to a non-grantable
  host if the threat model changes.
- **Host-tag direct reach (accepted).** The `agent-coding` sandbox shares
  `tag:smortress`, so edge/laptop port 22 is directly TCP-reachable once those
  grants exist. Targets accept only Warpgate’s single `client-ed25519` key and
  the agent holds no target key. Response: keep the single-default key policy,
  run the negative direct-auth proofs for both targets, and add a dedicated
  broker identity if the trust model changes.
- **Root persistence and target-side daemons (accepted).** Expiry and revoke
  close Warpgate’s proxied SSH sessions and deny new logins; they do not kill
  target daemons or undo files, units, users or key changes written during the
  window. Response: short TTLs, prompt revoke, and explicit target review after
  unusual grants.
- **Prompt injection is out of scope (accepted).** Repositories, issues, mail
  or web content that steer the agent into destructive root commands are
  outside the trusted-but-fallible model. Response: change the trust model
  before relying on host-root-with-TTL against hostile instructions.
- **Admin UI or static admin token compromise (accepted).** The password+TOTP
  admin login and the static admin token hold broad admin API authority; the
  static token has every admin API permission independent of a user session and
  can grant durable access. Response: revoke role assignments, rotate the
  admin password/TOTP/static token through the vault and admin UI, restart
  Warpgate, and review audit/recordings; never expose `svc:access` beyond
  owner-only 443 / `tag:smortress` 2222 or publish Funnel/public access.
- **Sudo touch fallback (accepted).** YubiKey touch via `pam_rssh` is preferred
  for the wrapper, but sudo PAM can fall back to a password and caches a ticket
  for 30 minutes per TTY; the TOTP admin UI can always grant as well. Response:
  treat the wrapper as a convenience/approval preference, keep the admin UI
  owner-only and password+TOTP protected, and clear cached sudo tickets when
  finishing sensitive work.
- **Edge public TLS with tailnet-only sshd (accepted).** The edge serves
  public TLS web routes from its public image, while sshd is tailnet-only with
  no public firewalld `ssh` service and root key login allows only Warpgate’s
  key. Response: keep the public zone without `ssh`, verify the key-only sshd
  policy and negative public/host/direct-sandbox auth proofs after every edge
  change, and treat edge restart/reinstall as a target host-key replacement.
- **Always-on laptop sshd, sleep and public-zone policy (accepted).** The
  laptop ships an always-on root-key-only sshd; it is reachable only over the
  tailnet from smortress while awake, and sleep/reboot can make grants
  temporarily unusable. Its public firewalld zone removes `ssh` and keeps
  `mdns`, `dhcpv6-client` and Syncthing ports; `tailscale0` stays
  interface-unbound while the source-bound `tailnet` zone admits only `ssh` from
  Tailscale's IPv4 range. Response: check `sshd.service`, `firewall-cmd --state`,
  `--zone=public --list-services`/`--list-ports` and `--zone=tailnet --list-all`
  after updates; stop `sshd` or restore the zones if firewalld fails; record the
  wake proof separately when a proof run catches the laptop asleep.
- **Laptop root grant can pivot to Warpgate admin (accepted).** Root on the
  owner’s laptop can read browser sessions, Tailscale material and admin
  credentials and can forge approval actions. Response: revoke the grant,
  rotate the Warpgate admin password/TOTP/static token as indicated, and
  rebuild or reimage the laptop if compromise is suspected.
- **Laptop firewalld failure exposes key-only sshd (accepted).** If firewalld
  stops, fails or its public zone changes, port 22 is reachable on LAN/public
  interfaces without the tailnet gate, still key-only and requiring Warpgate’s
  key. This is not a tested network boundary. Response: stop `sshd` or restore
  the zone immediately, check `firewall-cmd` and unit health, and record the
  exposure.
- **Hosts-alias old-IP reuse (accepted).** `smorespro = "100.66.148.78"` is a
  static tailnet `hosts` alias; if the laptop is reinstalled or changes address
  without updating the alias and policy tests, an old address keeps the
  `tag:smortress` port-22 grant and could be reused by another device (still
  requiring authentication). Response: read `tailscale ip -4` on reinstall or
  any address change, update `units/tofu/state/tailscale.tf`,
  `units/tofu/tests/test_tailnet_policy.py` and this runbook immediately, and
  audit stale aliases.
- **Backup, upgrade and key-change caveats (accepted).** Backups contain
  recordings and stored target credentials; without the matching SOPS
  `WARPGATE_ENCRYPTION_KEY` restored credentials are unusable. A pinned release
  bump runs future SQLite migrations and needs the §5.37 scratch restore test.
  A target rebuild/reinstall changes its SSH host key: delete the old
  `known-host` entry and add the verified new one; never change verification to
  `prompt` or `ignore`. A fresh Warpgate bootstrap regenerates `client-ed25519`,
  requiring recommit and target redeploy per §5.34–§5.36; the boot
  `warpgate-agent-key.service` re-registers the agent public key automatically,
  while the agent broker `known_hosts` replacement remains manual per §5.32.

### 5.39 Three-target live acceptance matrix and proof status

Warpgate, its `svc:access` Service and the laptop's Warpgate root target are
the live access path. This checkout contains only static checks and the
operator commands below; live results are timestamped by the operator from an
owner device and the sandbox and recorded with redacted command output and
audit references — never passwords, tokens, private keys, TOTP seeds or
recording contents.

| Acceptance row | smortress | edge (`smoresnet`) | laptop (`smorespro`) |
| --- | --- | --- | --- |
| Admin rotated, TOTP enrolled, HTTP policy Password+Totp; password-only login refused; owner-only `svc:access` 443, no Funnel | pending live proof | pending (shared Service) | pending (shared Service) |
| `svc:access` ACL: owner-only 443, `tag:smortress`-only 2222, no public/Funnel; `tag:vps`/`tag:probe`/`tag:untrusted` gain nothing | pending | pending | pending |
| `status agent` empty; ungranted agent session denied/no authorized target | pending | pending | pending |
| TOTP admin UI or sudo wrapper grants `*-root`; root shell `uid=0` from `agent-coding` | pending | pending | pending |
| Second session and reconnect inside the grant window | pending | pending | pending |
| Active re-grant updates `expires_at` via PUT | pending | pending | pending |
| Expiry closes live sessions within the sweep window, new logins fail; target-side root persistence is not undone | pending | pending | pending |
| Fresh grant then revoke closes the live session immediately; new logins fail | pending | pending | pending |
| Audit and recording metadata show grant, update, expiry close, revoke and session events | pending | pending | pending |
| Broker has no target key material; `known_hosts` seeded via `known-host`; unknown host key AutoReject refused | pending | pending | pending |
| Negative direct path: smortress root only via per-user root key; edge public/host path closed; laptop LAN/public 22 closed while firewalld healthy; direct TCP 22 to edge/laptop fails auth without a target key | pending | pending | pending |
| GitOps service bounded readiness/retry, `Requires=` and pinned pull; clean `warpgate-gitops.service` apply journal | pending | n/a | n/a |

Run the matrix from the operator laptop with `ssh -A smortress` so the sudo
wrapper runs on smortress and `pam_rssh` can request the YubiKey touch, with the
documented password/30-minute cached-ticket fallback. Record a UTC timestamp
beside each step:

```sh
# On agent-coding: TARGET is smortress, smoresnet or smorespro; ROLE is
# smortress-root, smoresnet-root or smorespro-root.
date -u +%FT%TZ                         # no-grant probe
ssh -i ~/.ssh/id_ed25519_warpgate -p 2222 "agent:${TARGET}@access.stonecat-jazz.ts.net"
# Expect denial/no authorized target; on smortress via operator laptop `ssh -A smortress`:
#   sudo /var/lib/materia/scripts/warpgate-access.sh status agent
#   sudo /var/lib/materia/scripts/warpgate-access.sh grant agent "${ROLE}" --ttl 30m
# open a root shell; repeat for a second session and reconnect
#   sudo /var/lib/materia/scripts/warpgate-access.sh grant agent "${ROLE}" --ttl 2h
#   sudo /var/lib/materia/scripts/warpgate-access.sh status agent   # new expires_at (PUT)
# wait past expires_at; confirm close within sweep window and new login refusal
#   sudo /var/lib/materia/scripts/warpgate-access.sh grant agent "${ROLE}" --ttl 2m
# open a fresh root shell
#   sudo /var/lib/materia/scripts/warpgate-access.sh revoke agent "${ROLE}"
# confirm immediate session close and new login refusal
```

Negative and inspection commands to timestamp alongside the matrix:

```sh
# smortress as operator from a checkout: the smores key cannot authenticate root
ssh -i "$HOME/.ssh/id_ed25519" -o IdentitiesOnly=yes -o BatchMode=yes root@smortress true
sudo sshd -T -C user=root,host=localhost,addr=127.0.0.1 | tr '[:upper:]' '[:lower:]' | grep -E '^(permitrootlogin|allowusers|authorizedkeysfile) '
# Broker known_hosts and target host keys: compare loopback and Service scans,
# then inspect the seeded [access.stonecat-jazz.ts.net]:2222 and target entries;
# unknown target keys reject under AutoReject, never prompt.
ssh-keyscan -T 5 -p 18021 127.0.0.1
ssh-keyscan -T 5 -p 2222 access.stonecat-jazz.ts.net
# Edge/laptop direct sandbox probes: TCP reach may succeed via shared tag, auth must fail.
ssh -o BatchMode=yes -o ConnectTimeout=5 root@smoresnet.stonecat-jazz.ts.net true
ssh -o BatchMode=yes -o ConnectTimeout=5 root@smorespro.stonecat-jazz.ts.net true
# Laptop port 22 refusal from another LAN host and public probe while firewalld is healthy:
nc -vz <laptop-lan-ip> 22
# On the laptop:
sudo firewall-cmd --state
sudo firewall-cmd --zone=public --list-services
sudo firewall-cmd --zone=public --list-ports
sudo firewall-cmd --zone=tailnet --list-all
```

The Warpgate component, `svc:access` and the laptop target remain in place;
timestamp each row as the live proof is completed.

### 5.40 Owner agent-access web UI

The smortress-only `root-access` Materia component serves a focused owner page at
`https://root-access.stonecat-jazz.ts.net/` behind the tailnet-only Service
`svc:root-access` (`tcp:443`, owner-only grant, auto-approved for
`tag:smortress`). Serve terminates TLS and forwards to loopback
`http://127.0.0.1:8091`; there is no Funnel, no public Caddy name and no host
port. The page lists `smortress`, `smoresnet` and `smorespro`, maps them to the
Warpgate `agent` user's `smortress-root`, `smoresnet-root` and `smorespro-root`
role assignments, shows active/inactive/expired state and expiry, and toggles
each role On/Off with a session-length select (`15m`, `30m`, `1h` default,
`2h`, `4h`, `8h`, `24h`).

The unprivileged `root-access-web.service` (`User=65532`, loopback only)
requires the owner password plus a six-digit TOTP code, uses a signed HttpOnly
Secure SameSite=Lax session cookie whose signing key is generated in memory at
startup, enforces per-session CSRF tokens and failed-login throttling, and never
trusts Tailscale identity headers. It sends fixed status/grant/revoke commands
over `/run/root-access/control.sock` to the root
`root-access-broker.service`. The broker maps the allowlisted host to its
Warpgate role and invokes the existing root-only
`/var/lib/materia/scripts/warpgate-access.sh` wrapper:
`status agent`, `grant agent <role> --ttl <preset>`, or
`revoke agent <role>`. The wrapper reads the existing
`materia-warpgate-admin-token` Podman secret on stdin and talks HTTPS to
Warpgate's loopback admin listener. No new SSH keys, authorized-key files, host
pins or Warpgate roles are added, and Warpgate remains the access broker that
enforces role expiry and closes sessions on its sweep.

**Credentials and checkout state.** The two `components.root-access.*` leaves
are in the tracked vault and declared by
`components/root-access/MANIFEST.toml` `Secrets`
(`root-access-password-hash`, `root-access-totp-secret`); the three
`root-access-*` units are enabled. The password hash is one-line
`scrypt$16384$8$1$<salt>$<hash>` (generate with
`homelab.boot_helper.root_access.hash_password`) and the TOTP seed is base32
(RFC 6238 HMAC-SHA1, 6 digits, 30 s). Move the owner handoff credentials into
the password manager and authenticator, then remove the handoff file; never
paste them into shell history, a ticket or a log. Keep the vault, manifest,
`EXPECTED_SECRETS` in `units/materia/tests/test_secrets.py` and `docs/secrets.md`
aligned, then run:

```sh
uv run --locked --all-packages homelab-tooling materia-vault check
uv run --locked --all-packages pytest units/materia/tests units/boot-helper/tests -q
mise run check
```

**Apply and verify.** Merge the policy and Serve change so `tofu-apply.yml`
applies `tailscale_service.root_access`, its grant and auto-approver. On
smortress update the server image for the new boot-helper module
(`sudo systemctl start image-update.service`; a kernel or boot-contract change
keeps its usual reboot window), then let `materia-update.service` apply the
component and its Podman secrets. Ensure the units are active, prove the
listener is loopback only and the rendered files are root-only, then verify the
Serve service and browser login:

```sh
sudo systemctl start root-access-render.service root-access-broker.service root-access-web.service
sudo systemctl is-active root-access-render.service root-access-broker.service root-access-web.service
sudo stat -c '%a %U:%G %n' /run/root-access /run/root-access/*
sudo ss -ltnp | grep '127.0.0.1:8091'
sudo curl -fsS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8091/
sudo systemctl restart tailscale-serve.service
sudo tailscale serve status --json | jq '.Services["svc:root-access:443"]'
```

The listener line must bind only `127.0.0.1:8091`; `/run/root-access` is
root:65532 `0750`, each rendered file is root:root `0600`, the HTTP probe
answers `200` with the login page, and the Serve row forwards to
`http://127.0.0.1:8091`. From an owner device on the tailnet open
`https://root-access.stonecat-jazz.ts.net/`, sign in with the password and
TOTP, confirm the three hosts, their role names and the default `1h` select,
then toggle a role on and off and confirm the change with
`sudo /var/lib/materia/scripts/warpgate-access.sh status agent`. From a
non-owner tagged device the ACL denies the Service; confirm no Funnel listener
exists with `tailscale serve status`.

**Rotate the web credentials.** Password hash and TOTP secret rotate by editing
the vault leaf, letting the host apply, then restarting
`root-access-render.service` and `root-access-web.service`; restarting the web
service also invalidates existing browser sessions because the signing key is
process-local. The Warpgate admin token continues to rotate through its
existing `warpgate` component procedure; no root-access SSH key or host pin
exists to rotate. Warpgate and its `svc:access` Service stay unchanged.

## 6. Recover

### 6.1 Restore an application by hand

Stop every writer of the unit's datasets first, including `immich-dump.timer`,
and stop that service's three backup timer instances
(`backups-backup@<service>-backup-{ssd,hdd,r2}.timer`) so no snapshot runs
while restoring.

Each service has one resticprofile profile per repository (`<service>-ssd`,
`<service>-hdd`, `<service>-r2`), all reading
`/run/homelab/secrets/restic-password.yaml`. Restore a verified snapshot with
the host's restic binary; `ssd` and `hdd` differ only in repository path, and
`r2` loads the dotenv output (`set -a; . /run/homelab/secrets/r2-credentials.yaml; set +a`).

```sh
drill=/var/lib/restic/ssd/drill
for unit in files photos books beszel music wallpapers github feeds agent-local agent-coding zot; do
  sudo restic -r /var/lib/restic/ssd/restic \
    --password-file /run/homelab/secrets/restic-password.yaml \
    restore latest --host smortress --tag "unit:$unit,verified" \
    --exclude-xattr security.selinux --target "$drill/$unit"
done
sudo chown -R smores:smores "$drill"/{files,photos,books,music,wallpapers,github}
sudo chown -R 1000:1000 "$drill"/{feeds/state,agent-coding,zot}
sudo chown -R 967:967 "$drill/agent-local"
sudo chown -R root:root "$drill/beszel"
sudo chcon -R -t container_file_t "$drill"
```

For `hdd`, replace the repository with `/var/lib/restic/hdd/restic`; for `r2`,
export the dotenv output and use the repository URI in the profiles
(`s3:https://385f7d47e2e8438fbda5d6f76d760434.r2.cloudflarestorage.com/homelab-restic/smortress`).
Each recorded path lands under the target: `/raw/<group>` becomes
`$drill/<unit>/raw/<group>` and `/state/<path>` becomes
`$drill/<unit>/state/<path>`. Under `feeds`, raw trees are owned by
`smores:smores` and `state/collectors` by `1000:1000`.

**The collectors write raw datasets directly.** `feeds` covers `/raw/email`,
`/raw/calendar`, `/raw/finance`, `/raw/history`, `/raw/sdlc` and
`/state/collectors`; collector secrets are owner-migration gated. Restore a
pre-cutover snapshot only to a scratch `--target`, never in place over live
collector trees.

**A restored tree keeps snapshot ownership and has no label**; the `chcon` line
is required because restore excludes `security.selinux` and Podman refuses the
bind without it. Never restore over a live dataset while an application writes;
start restored units as §5.5 gives, then the dump timer. Never start a restored
Syncthing with folders live: pause every peer and designate a primary first. A
physically restored Immich cluster carries the password from snapshot time; set
it from the decrypted secret or rotate the ciphertext.

Every recorded path belongs to a live mountpoint named by the storage table:
for `books` the restored trees are `$drill/books/raw/books` and
`$drill/books/state/opdshelf`, so copy each tree over its live mountpoint;
never copy `$drill` itself.

### 6.1b Prove a restore of the collector datasets

`feeds` restores to `$drill/feeds/raw/email`
`$drill/feeds/raw/calendar`, `$drill/feeds/raw/finance`,
`$drill/feeds/raw/history`, `$drill/feeds/raw/sdlc` and
`$drill/feeds/state/collectors`:

```sh
drill=/var/lib/restic/ssd/drill
jq -e '.accounts | length > 0' "$drill/feeds/raw/finance/provider.json" >/dev/null
sudo test -s "$drill/feeds/raw/finance/finance.journal"
sudo test -d "$drill/feeds/raw/email/INBOX"
jq -e 'type == "array"' "$drill/feeds/raw/history/history.json" >/dev/null
sudo find "$drill/feeds/state/collectors" -maxdepth 2 -type d | sort
```

A restore missing any tree is not a collector restore. Verify to scratch first,
then stop collectors and copy each tree over its live mountpoint with ownership
`smores:smores` for raw and `1000:1000` for state, plus `container_file_t`.

### 6.2 The boot counter

`boot-counter.service` installs greenboot's snippet as
`/boot/grub2/custom.cfg`, sourced by `41_custom.cfg`:

```sh
sudo bootupctl status                              # No components are adoptable.
sudo grep -c 'boot_counter' /boot/grub2/custom.cfg # 1
systemctl is-enabled greenboot-set-rollback-trigger
sudo journalctl -b -u boot-counter.service --no-pager -n 5
sudo grub2-editenv /boot/grub2/grubenv list        # boot_success=1, boot_counter=3, no default
journalctl -b -u greenboot-healthcheck.service -u boot-counter-arm.service --no-pager -n 20
```

Do not enable `kernel.panic`; a panic loop is only survivable with the counter.
`/usr/share/homelab/greenboot-units.txt` defines "serving" and
`/usr/share/homelab/deploy-units.txt` defines deploy ordering. A host without
the counter has no rollback and needs a console recovery. The public recovery
reader runs on the edge (`units/recovery/README.md`,
`units/hosts/edge/runbook.md`); plain restic with the kit password is the
fallback when the edge is gone.

### 6.3 Capture and restore the GitHub archive

`github-capture.timer` starts the capture every Saturday at 21:00, three hours
before the R2 run, writing `smores56`'s repositories, issues, pull requests,
releases, discussions, wikis and gists into `/srv/github/github`. The dataset is
the `github` restore unit. The capture runs in the pinned `github-capture` image
as the dataset owner `smores`; the driver reads the PAT from
`materia-host-jobs-github-token` and mounts it at `/run/secrets/github-token`,
never in argv or `.git/config`.

```sh
sudo systemctl start github-capture.service
sudo journalctl -u github-capture.service --no-pager -n 40
sudo jq '{captured_at, tool, repo_count}' /srv/github/github/manifest.json
sudo ls /srv/github/github/repositories | head
```

`manifest.json` is written whole by rename after a capture passes checks, so
`captured_at` is the last accepted archive. A failed run leaves the manifest at
the previous capture. Failure messages: `the tool skipped a resource` (upstream
private/empty/unreachable), `is not a git repository` (incomplete clone; remove
that directory and rerun), `refusing to replace the previous manifest` (lost
head or falling count), `a git command failed during the capture`,
`is not a mountpoint`, `is not writable by its owner uid N`, `is owned by
root`, `the degraded mirror check`. The first capture is the largest; check the size with
`zfs list tank/raw/github`.

Restore to the drill target and prove with git:

```sh
drill=/var/lib/restic/ssd/drill
sudo restic -r /var/lib/restic/ssd/restic \
  --password-file /run/homelab/secrets/restic-password.yaml \
  restore latest --host smortress --tag unit:github,verified \
  --exclude-xattr security.selinux --target "$drill/github"
mirror=$drill/github/raw/github/github/repositories/dotfiles/repository
sudo git -C "$mirror" fsck --connectivity-only
sudo git -C "$mirror" log --oneline -1
sudo git -C "$mirror" for-each-ref | wc -l
```

If grep finds the PAT under `/srv/github`, report the fault; do not rotate in
place.

### 6.4 Inspect and clear a backup profile

Each backup service runs one resticprofile profile for one service and one
repository. `ExecStartPre` destroys a stale
`tank/raw@resticprofile-<service>-<target>` or
`tank/state@resticprofile-<service>-<target>` snapshot and creates fresh ones
over the lifecycle roots its paths live in. The container mounts those
`.zfs/snapshot/...` trees read-only at stable `/raw/...` and `/state/...` paths;
resticprofile runs init, backup, retention/prune and check; `ExecStopPost`
destroys the snapshots whether the run succeeds or fails. There is no recursive
run snapshot or `zfs hold`.

```sh
sudo systemctl status photos-backup-ssd.service --no-pager
sudo journalctl -u photos-backup-ssd.service -b --no-pager | tail -80
sudo zfs list -H -o name -t snapshot -r tank/raw tank/state | grep resticprofile-photos-ssd || true
sudo podman ps -a --filter 'name=resticprofile-photos-ssd' --format '{{.Names}} {{.Status}}'
```

If a killed service left its container or snapshot behind, remove exactly that
service-and-target name; never use a wildcard:

```sh
sudo podman rm -f resticprofile-photos-ssd
sudo zfs destroy tank/raw@resticprofile-photos-ssd
sudo zfs destroy tank/state@resticprofile-photos-ssd
```

The source is `units/tooling/src/homelab/tooling/backups.py`. Regenerate or
fail on drift:

```sh
uv run --locked --all-packages homelab-tooling backups render
uv run --locked --all-packages homelab-tooling backups check
```

`backups check` and `units/materia/tests/test_backups.py` fail on byte drift or
stale generated files; edit the spec, never generated files. The 33
`<service>-<target>` profiles and shared mixins live in
`/var/lib/materia/components/backups/profiles.toml`. Validate with
`resticprofile --config <profiles.toml> --name <profile> show` or
`--dry-run ... backup`.

### 6.5 Back up, verify and retain the services

The grouped `backups` component owns one daily timer template,
`backups-backup@.timer` (`Unit=%i.service`, `OnCalendar=daily`,
`Persistent=true`, `RandomizedDelaySec=900`). Each of 11 services and three
targets has a concrete oneshot `<service>-backup-<target>.service` and timer
instance `backups-backup@<service>-backup-<target>.timer` for `<target>` in
`ssd`, `hdd`, `r2`. Each service requires its `zfs-ready@` probes,
`sops-decrypt.service`, local target mounts where needed and
`immich-postgres.service` for `photos`; it runs the snapshot hook before
`ExecStart` (`immich-dump.sh` for `photos`), mounts the read-only snapshot tree
at stable paths, and pages `deploy-page@%n.service` on failure.

Run one profile now:

```sh
sudo systemctl start photos-backup-ssd.service
sudo journalctl -u photos-backup-ssd.service -n 80 --no-pager
sudo systemctl start photos-backup-r2.service
sudo journalctl -u photos-backup-r2.service -b --no-pager | tail -80
```

List verified snapshots:

```sh
sudo restic -r /var/lib/restic/ssd/restic \
  --password-file /run/homelab/secrets/restic-password.yaml \
  snapshots --json --no-lock --host smortress --tag unit:photos,verified \
  | jq -r '.[] | [.id, (.tags | join(",")), (.paths | join(","))] | @tsv'
```

Each profile composes init, backup, retention/prune after backup and a rotating
data check. The policy:

```toml
[profiles.photos-ssd.backup]
check-after = true

[profiles.photos-ssd.retention]
after-backup = true
prune = true
keep-daily = 14
keep-weekly = 8
keep-monthly = 12
host = "smortress"
tag = "unit:photos,verified"

[profiles.photos-ssd.check]
read-data-subset = "1/30"
```

A failed service pages through `OnFailure`; read its journal and failure body.
Each target is an independent job: `r2` never depends on `ssd`/`hdd`.

After Materia applies the source, prove the 33 timer instances are loaded and
enabled:

```sh
sudo systemctl restart materia-update.service
sudo journalctl -u materia-update.service -b --no-pager | tail -60
systemctl list-timers --all --no-pager --no-legend '*-backup@*.timer' |
  grep -c '@.*-backup-'                   # 33
systemctl list-timers --all --no-pager --no-legend '*-backup@*.timer' |
  grep -oE '[a-z0-9-]+backup@[a-z0-9-]+\.timer' | xargs -r systemctl is-enabled   # 33 enabled
```

`list-timers` shows 33 rows naming
`backups-backup@<service>-backup-<target>.timer` activating its matching
service. At the next daily window, prove a sample instance fired on time:

```sh
systemctl list-timers --all --no-pager 'backups-backup@photos-backup-ssd.timer'
sudo journalctl -u photos-backup-ssd.service -b --no-pager | tail -40
```

The LAST column must show the run inside the daily window plus randomized delay
and the service journal must show the resticprofile run. If the template
instance does not trigger its service, revert the timer-template change; do not
add a wrapper script.

## 7. Tailnet and access

### 7.1 Sudo: one touch on the forwarded agent

`ssh -A smortress` forwards the client's agent holding the touch-required
`sk-ssh-ed25519` credential; `/etc/pam.d/sudo` asks the client for one tap, and
the account password sits behind it. `Defaults env_keep += "SSH_AUTH_SOCK"`
(`units/platform/state/sudoers/11-agent-socket`) lets `pam_rssh` find the agent.

Agent forwarding also needs the server's local SELinux module. `homelab.cil`
carries upstream's `files_list_home(sshd_session_t)` rule so sshd can create
the agent socket directory under `/var/home`. When an SSH login still prompts
for the password, check the forwarding failure and AVC:

```sh
journalctl -u sshd -b --no-pager | grep -E 'mkdir_path|agent_listener_user'
sudo ausearch -m avc -ts recent
```

A credential minted with `-O no-touch-required` signs like one without it;
`IdentitiesOnly=yes` keeps the login credential from passing the refusal line.
An empty `sudo_authorized_keys` in the image is `PAM_AUTH_ERR`, so password is
the way in until the lines land.

### 7.2 OpenCode for the phone app

`https://agent.<tailnet>.ts.net/` is OpenCode's server paired with the phone
app. The coding server runs rootful as numeric `1000:1000` in
`agent-coding.container`: from `cgr.dev/chainguard/wolfi-base:latest`, all
capabilities dropped, no new privileges, read-only root, bounded `/tmp`, host
networking for the loopback-only `127.0.0.1:49374` listener. Its only mounts
are `/var/lib/state/agent/coding`, the owner's `Documents` read-write at
`/var/home/smores/Documents`, and the read-only entrypoint/config from Materia
at `/opt/agent-entrypoint.sh` and `/opt/agent-config`. `/srv`, `~/Sync` and
`~/Repos` stay outside it.

The shared `agent-config` component owns `agent-entrypoint.sh` and
`templates/coding/`: `opencode.json`, `AGENTS.md`, pinned mise profile,
one-coordinator plugin and shell wrapper; the server `agent` component keeps
only the server-only Warpgate `templates/coding/ssh-config.txt`. The entrypoint
symlinks them into per-agent state, installs pinned mise/OpenCode
`2.6.6`/agent-browser `0.45.0` through the egress proxy, and execs `opencode
serve --hostname 127.0.0.1 --port 49374`. The password arrives as the
`OPENCODE_SERVER_PASSWORD` environment Podman secret from
`agent-coding-password`; the container carries no provider key. Every container
has `AutoUpdate=registry`; `podman-auto-update.timer` runs every 15 minutes.
Tailscale Serve terminates TLS for `svc:agent` and forwards to
`127.0.0.1:49374`; the laptop coding server is loopback-only with no Service.

GitHub and web search arrive only through the local broker MCP endpoint:
`agentgateway` mounts `agent-coding-github-token`, `agent-immich-api-key` and
`agent-tinyfish-api-key` as root-only secrets and serves `/coding/mcp` (33
GitHub tools plus TinyFish `search`) at
`http://10.89.75.2:18011/coding/mcp`; the laptop's
`agent-laptop-agentgateway` broker serves the same surface on its sealed bridge
with the owner-migration-gated laptop credentials. The coding container has no
`gh`, no GitHub PAT in its environment and no direct provider key.

The owner's `~/Documents` is shared data; the rootful coding agent runs at
numeric UID `1000`, and the image's tmpfiles grants `1000` and the owner named
default-ACL access to that directory so either side can edit files the other
creates without an OS agent account or principal helper. The assistant is the
separate rootful numeric `967:967` Quadlet and never mounts `Documents`.
The owner's dotfiles client remains a `smores` process and reads its own
password from `~/.config/opencode/server-password` in `owner-secrets`.

Prove the coding server on the host:

```sh
sudo systemctl is-active agent-coding.service
sudo podman inspect -f '{{.HostConfig.Init}}' agent-coding
sudo podman exec agent-coding sh -c 'id -u; id -g; ls -ld /opt/agent-config /var/lib/state/agent/coding /var/home/smores/Documents'
cfg=$(umask 077; mktemp)
sudo podman secret inspect --showsecret --format '{{.SecretData}}' \
  materia-agent-coding-password |
  sed 's/^/user = "opencode:/; s/$/"/' >"$cfg"
curl -fsS -K "$cfg" -o /dev/null http://127.0.0.1:49374/api/info
rm -f "$cfg"
tailscale serve status --json | jq '.Services["svc:agent"]'
```

The inspect prints `true`; `id` prints `1000` twice; config mount is read-only.
`svc:agent` names `http://127.0.0.1:49374`. Never put provider keys in
container environment/config or run OpenCode from a rootless user store.

### 7.3 Boundary proof

The rootful numeric model replaces OS agent/assistant accounts, linger and
subuid/subgid ranges. The only ACL is the explicit tmpfiles `Documents` share
between the owner and coding uid `1000`. Assistant is `967:967` with state
`/var/lib/state/agent/local`; coding is `1000:1000` with state
`/var/lib/state/agent/coding`. Prove the boundary with normal Podman/systemd
inspection:

```sh
sudo podman inspect -f '{{.Name}} user={{.Config.User}} mounts={{range .Mounts}}{{.Destination}} {{end}}' \
  agent-local agent-coding browser
sudo stat -c '%u:%g %a %n' /var/lib/state/agent/local /var/lib/state/agent/coding /var/home/smores/Documents
sudo getfacl -p /var/home/smores/Documents
sudo podman exec agent-coding sh -c 'test -w /var/home/smores/Documents && echo documents-writable'
sudo podman exec agent-coding sh -c 'test ! -e /srv/files && echo no-srv-mount'
sudo podman exec agent-local sh -c 'test ! -e /var/home/smores/Documents && echo no-documents-mount'
sudo podman exec agent-coding sh -c 'test ! -e /run/secrets && echo no-secret-mounts'
systemctl cat agent-local.service agent-coding.service | grep -E '^(User|Group|Tmpfs)='
getent passwd agent assistant || echo 'no agent or assistant accounts'
```

Expected: user `967:967` for `agent-local` and `1000:1000` for `agent-coding`,
no owner-home mount in either, Documents ACL entries for `1000` and the owner
both in access and default ACLs, Documents writable only in coding, no `/srv`
in coding, no secret mounts in coding, per-workload `/tmp` tmpfs, and no OS
agent or assistant accounts.
