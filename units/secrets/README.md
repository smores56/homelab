# secrets

Machine-scoped SOPS+age ciphertext and its boot-output index live under
`state/`:

- `state/boot.json`: boot and operator outputs decrypted on the host
  (`restic-password`, `r2-credentials`, `tailscale`, `smores-password-hash`,
  `notifications`). The server image copies it as a seed only.
- `state/cloudflare.json`: operator-side Cloudflare and R2 credentials; never
  shipped in a host image.
- `state/index.json`: plaintext owner and consumer registry for every boot
  output. It names each output's bundle, dotted key, owner, group, mode, shape
  and consumer. `units/hosts/server/state/rootfs/usr/share/homelab/secrets.manifest` is
  rendered from it, never hand-edited.

The repository-root `.sops.yaml` is the canonical platform policy render. It
covers `units/secrets/state/*.json` and the Materia vault
`units/materia/state/secrets/vault.yml`; regenerate it with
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
uv run --locked --all-packages homelab-tooling cloudflare-derive
uv run --locked --all-packages homelab-tooling secrets-check --shadow
uv run --locked --all-packages homelab-tooling secrets-index table --check
```

`sops --config .sops.yaml units/secrets/state/<bundle>` opens a bundle only
with an operator age identity. `cloudflare-derive` rewrites `r2` in
`state/boot.json` from the Cloudflare bundle. `secrets-index table`
regenerates the table in `docs/secrets.md`; edit `state/index.json` and then
the rendering, never a row by hand.

The policy and drift checks are keyless and never decrypt:

```sh
uv run --locked --all-packages homelab-tooling sops-policy check --repo .
uv run --locked --all-packages homelab-tooling check-sops-drift
uv run pytest units/secrets/tests
```

The keyed boot-decrypt test in `tests/` runs only when `SOPS_AGE_KEY_FILE`
names a readable operator identity; without one it reports a skip. Never print
a decrypted value while operating these files.
