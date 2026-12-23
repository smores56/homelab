# work

`smoreswork`, the employer-managed macOS laptop. This non-bootc pseudo-host unit
exists for the host-specific dotfiles payloads only: `desktop-macos` and `work`
live under `state/dotfiles/` beside the shared `units/dotfiles/` profiles
(`common`, `personal`, and the engine). It owns no image, sysext, runtime
package, pyproject, or tests.

The shared preset table in `units/dotfiles/engine/state/global/presets.toml`
maps `smoreswork` to `desktop-macos,work`; mise's env-gated fragments include
the profile configs from this unit's `state/dotfiles/` tree. Apps are
admin-managed (no Homebrew or casks), and the Mac installs no personal vault
outputs.
