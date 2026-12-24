# Host SSH authorized keys

The host images carry standing SSH public keys from `authorized-keys.d/`:

- `warpgate` is the shared Warpgate client Ed25519 public key. The server image
  installs it as `/etc/ssh/authorized_keys.d/root`; the laptop image installs it
  as `/etc/ssh/authorized_keys.d/warpgate`; the edge ignites the same line into
  `/root/.ssh/authorized_keys` and `/root/.ssh/authorized_keys.d/ignition`.
- `smores` is the operator login key installed as
  `/etc/ssh/authorized_keys.d/smores` on the server.

Warpgate is the access broker. There is no timed root SSH grant helper, grant
directory or extra sshd `AuthorizedKeysFile` path.
