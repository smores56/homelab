# zellij-bar-controller

A Zellij bar plugin that gives the compact bar back to the pane unless it has
something to say: the input mode differs from the base mode, or the session
has more than one tab.

It is a shared background plugin loaded from the local plugin directory with
`load_plugins { "file:bar-controller" }`. The local location keeps Zellij's
permission-cache key (`bar-controller`) stable across releases. One instance
serves every client in the session, so two attached clients cannot fight over
the session-wide bar.

Zellij 0.46.1 never shows the permission dialog for a plugin without a pane
(upstream issue #4982), so the installer pre-grants `ReadApplicationState` and
`ChangeApplicationState` in `~/.cache/zellij/permissions.kdl`. To revoke them,
delete the `bar-controller` node there and restart Zellij. Until the grant
exists the controller stays inert and the bar stays visible, so a missing
plugin or permission fails open.

The bar itself is still Zellij's built-in compact bar: this plugin only calls
`show_bars` and `hide_bars`, so clicks, tab reordering and the tooltip keep
working. Because the controller is not a pane, closing the last terminal pane
still closes its tab.

`VERSION` is the release number, not the crate version. Pushing a change under
`user/zellij-bar-controller/` makes the root
`.github/workflows/bar-controller.yml` test and build the wasm and publish it as
`bar-controller.wasm` under `bar-controller-v<VERSION>`. Bump `VERSION` when the
built inputs change: the workflow refuses to overwrite an existing tag. The
installer `user/scripts/install-zellij-bar-controller.sh` pins the release URL
and the asset's sha256 and installs it into the Zellij plugin directory.
