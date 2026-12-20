# secrets

All tracked SOPS+age ciphertext lives in the one central vault
`units/materia/state/secrets/vault.yml`; this unit owns the plaintext
boot-output index and metadata under `state/`:

- `units/materia/state/secrets/vault.yml`: the single SOPS YAML vault. Its
  top-level roots are the unit-owner namespaces (`components`, `dotfiles`,
  `hosts`, `recovery`, `tofu`) plus the `sops` metadata block. Server boot
  outputs live under `hosts.server` (`restic-password.yaml`,
  `r2-credentials.yaml`, `tailscale.yaml`, `smores-password-hash.yaml`,
  `notifications.yaml`); the server image copies the encrypted vault as
  `/etc/homelab/secrets/vault.yml` as its sole seed.
- `state/index.json`: plaintext owner and consumer registry for every boot
  output. It names each output's bundle token (`vault.yml`), dotted key, owner,
  group, mode, shape and consumer.
  `units/hosts/server/state/rootfs/usr/share/homelab/secrets.manifest` is
  rendered from it, never hand-edited, and the table in `docs/secrets.md` is
  rendered from the same index.

**Cutover note.** Before an image cutover that seeds `vault.yml`, the operator
reconciles any uncommitted host-staged boot rotation
(`/var/lib/homelab/secrets/boot.json` on a pre-cutover host, or a staged
`/var/lib/homelab/secrets/vault.yml`) into
`units/materia/state/secrets/vault.yml` and stages it. `secrets-seed` copies a
missing `vault.yml` once, never overwrites a staged rotation, and retires an
unlisted old `boot.json` into `/var/lib/homelab/secrets.retired`.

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
uv run --locked --all-packages homelab-tooling secrets-check --shadow
uv run --locked --all-packages homelab-tooling secrets-index table --check
```

`sops --config .sops.yaml units/materia/state/secrets/vault.yml` opens the
central vault only with an operator age identity. `secrets-operator edit`,
`stage` and `rotate` operate on the central vault and install
`/var/lib/homelab/secrets/vault.yml`. `secrets-index table` regenerates the
table in `docs/secrets.md`; edit `state/index.json` and then the rendering,
never a row by hand.

The policy and drift checks are keyless and never decrypt:

```sh
uv run --locked --all-packages homelab-tooling sops-policy check --repo .
uv run --locked --all-packages homelab-tooling check-sops-drift
uv run pytest units/secrets/tests
```

The keyed boot-decrypt test in `tests/` runs only when `SOPS_AGE_KEY_FILE`
names a readable operator identity; without one it reports a skip. Never print
a decrypted value while operating these files.
