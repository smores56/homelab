# dotfiles

The human-interactive user-scope tree: interactive tooling, desktop payloads
and mise environments. Nothing here is a prerequisite for a host.

- `engine/` is the code-bearing package (`homelab-dotfiles`) with CLIs, mise
  config/state, tests and `state/scripts/` shims.
- `profiles/{common,personal,work}/` hold shared and cross-platform profile
  payloads: `home/**` and `mise.<profile>.toml`.
- `targets/{desktop-linux,desktop-macos}/` hold host/desktop-specific payloads:
  `home/**` and `mise.<target>.toml`.

The shared preset table in `dotfiles/engine/state/global/presets.toml` maps
`smoreswork` to `desktop-macos,work`; mise's env-gated fragments include the
profile configs from `dotfiles/profiles/` and target configs from
`dotfiles/targets/`. Apps are admin-managed (no Homebrew or casks), and the Mac
installs no personal vault outputs.
