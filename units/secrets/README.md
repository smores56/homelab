# secrets

All tracked SOPS+age ciphertext lives in the one central vault
`units/materia/state/secrets/vault.yml`; this unit owns the plaintext
boot-output index and metadata under `state/`:

- `units/materia/state/secrets/vault.yml`: the single SOPS YAML vault. Its
  top-level roots are the unit-owner namespaces (`components`, `dotfiles`,
  `hosts`, `recovery`, `tofu`) plus the `sops` metadata block. The two server
  boot outputs live under `hosts.server` (`notifications.yaml`,
  `smores-password-hash.yaml`); the same file also keeps the existing
  `hosts.server.restic.password` and `hosts.server.r2` leaves for the runtime
  `backups` renderer, the legacy `dotfiles` leaves and the retired component
  leaves pending the owner SOPS migration. The runtime vault stays for Materia
  consumers and operator tooling, never baked into a server image.
- `state/index.json`: plaintext owner and consumer registry for every boot
  output. It names each output's bundle token (`boot-secrets`), dotted key,
  owner, group, mode, shape and consumer.
  `units/hosts/server/state/rootfs/usr/share/homelab/secrets.manifest` is
  rendered from it, never hand-edited, and the table in `docs/secrets.md` is
  rendered from the same index.

`homelab-tooling boot-secrets render` projects the indexed `hosts.server`
leaves from the central vault (or `--input` operator JSON) into an
age-encrypted boot-only bundle; the tracked index has exactly two outputs,
`notifications.yaml` and `smores-password-hash.yaml`. It decrypts only those
leaves in memory, encrypts to the canonical machine age recipient (or explicit
`--recipient`), refuses to overwrite an existing bundle without `--force`,
refuses symlinks, and never prints or persists a decrypted value. The default
operator output path is `units/hosts/server/state/ignition/operator/boot-secrets`
(gitignored); `render-ignition` embeds that ciphertext at
`/var/lib/homelab/boot-secrets` for a fresh install, and `secrets-operator
stage` installs a fresh bundle root-only on a running host. Restic/R2 runtime
credentials are extracted by the `backups` Materia component from the existing
`hosts.server` leaves and are not boot outputs.

Pending owner/operator SOPS migration gates (no manifest may declare a leaf
absent from the tracked vault): the three `components.collectors.*` leaves, the
five `components.owner-secrets.*` leaves, the two
`components.agent-laptop.agent-laptop-{github-token,tinyfish-api-key}` leaves;
the three retired `components.agent.*` Fastmail/SimpleFIN leaves and retired
`components.build-cache.*` leaves await cleanup. `docs/secrets.md` owns the
exact rows and procedure.

The repository-root `.sops.yaml` is the canonical platform policy render. Its
one creation rule covers only `units/materia/state/secrets/vault.yml` with the
canonical five age recipients. Regenerate it with
`uv run --locked --all-packages homelab-tooling sops-policy render --profile platform >.sops.yaml`
rather than editing recipients or rules by hand. Ciphertext files stay
encrypted in Git; no plaintext value belongs in the repository, tests,
manifests, logs or command arguments. `state/index.json` carries no secret
value.

## Operator commands

Run from the repository root as the operator (never as root, which holds the
machine key):

```sh
uv run --locked --all-packages homelab-tooling secrets-operator list
uv run --locked --all-packages homelab-tooling secrets-operator edit <output>
uv run --locked --all-packages homelab-tooling secrets-operator stage <output-or-bundle>
uv run --locked --all-packages homelab-tooling secrets-operator rotate <output>
uv run --locked --all-packages homelab-tooling secrets-operator rekey [--rotate]
uv run --locked --all-packages homelab-tooling secrets-operator verify
uv run --locked --all-packages homelab-tooling boot-secrets render
uv run --locked --all-packages homelab-tooling boot-secrets check
uv run --locked --all-packages homelab-tooling secrets-check --shadow
uv run --locked --all-packages homelab-tooling secrets-index table --check
```

`sops --config .sops.yaml units/materia/state/secrets/vault.yml` opens the
central vault only with an operator age identity. `secrets-operator edit`,
`stage` and `rotate` operate on the central vault; `stage` projects the boot
bundle and installs `/var/lib/homelab/boot-secrets` root-only. The host's
`sops-decrypt` decrypts that staged bundle with
`/var/lib/homelab/age/keys.txt` into `/run/homelab/secrets` using the image's
`/usr/share/homelab/secrets.manifest`. Rotating a boot value requires only the
operator edit and stage, then restarting the bundle consumers; no `bootc`
rebuild is needed. `secrets-index table` regenerates the table in
`docs/secrets.md`; edit `state/index.json` and then the rendering, never a row
by hand.

The policy and drift checks are keyless and never decrypt:

```sh
uv run --locked --all-packages homelab-tooling sops-policy check --repo .
uv run --locked --all-packages homelab-tooling check-sops-drift
uv run --locked --all-packages homelab-tooling boot-secrets check
uv run --locked --all-packages pytest units/secrets/tests
```

The keyed boot-decrypt test in `tests/` runs only when `SOPS_AGE_KEY_FILE`
names a readable operator identity and `sops`, `age` and `age-keygen` are
available; without them it reports a skip. Never print a decrypted value while
operating these files.
