#!/usr/bin/env bash
# The tailscale CLI, from the pinned signed mirror (SDLC #1241, T7).
#
# `tailscale` used to be a binary the uCore base shipped, so a CLI upgrade was an
# OS rebuild and a reboot, and the version shipped was whatever the stream had.
# It is now the image scripts/quadlet-images.sh pins, mirrored into this
# repository's namespace and signed with our key, exactly like the Restic plane's
# engine: the bytes are upstream's, the signature is ours, and the version is this
# table's decision.
#
# tailscaled itself stays on the host and this program does not touch it except
# through the socket: `/var/run/tailscale/tailscaled.sock`, which nothing in this
# repository sets TS_SOCKET away from. So the CLI is a client in a container and
# the daemon is the stream's -- which is why the pin has to match the host's
# tailscaled version (see scripts/quadlet-images.sh).
#
# The reconciler (tailscale-serve.sh) stays on the host: it needs jq and the
# shipped plan verifier, and neither is in the upstream image. It runs this
# wrapper for every declaration -- both ride the extension (SDLC #1241), so
# hosts/server/sysext/payload.tsv installs this one as
# /usr/libexec/tailscale-cli, the name it already has without the `.sh` -- so
# the wrapper has to be a transparent stand-in for the binary: arguments
# verbatim, stdout and stderr inherited, exit status unchanged, and no
# assumption that a terminal is attached. `exec` is what makes all of that true
# at once.
#
# `--network host` is not optional. The Serve targets are host loopback ports
# (`http://127.0.0.1:2283` and friends), and the CLI refuses a Serve path whose
# directory it cannot stat, so /srv/wallpapers has to exist at the same path
# inside the container.
#
# `--security-opt label=disable` is deliberate: the socket and the wallpaper
# tree are host paths this container could not read under a label of its own
# without relabelling both, and the boundary that matters here is the two mounts
# plus --cap-drop=all, no-new-privileges and a read-only root.
set -euo pipefail

podman_bin=${PODMAN_BIN:-podman}
image=${TAILSCALE_IMAGE:-}

# A host with no image is a host that would otherwise pull a tag or run a binary
# that is no longer installed: fail instead, with the variable named.
if [[ -z $image ]]; then
  echo "tailscale: TAILSCALE_IMAGE is not set; refusing to run the CLI" >&2
  exit 1
fi

# No --name: podman already gives each run a name of its own, and the reconciler
# makes dozens of calls that may overlap with another unit's. A fixed name would
# be a collision between them.
#
# No --tty either: the reconciler is a oneshot with no terminal on stdin, and
# podman refuses -t without one.
exec "$podman_bin" run --rm \
  --read-only \
  --security-opt label=disable \
  --cap-drop=all \
  --security-opt no-new-privileges \
  --network host \
  --volume /var/run/tailscale:/var/run/tailscale \
  --volume /srv/wallpapers:/srv/wallpapers:ro \
  --entrypoint /usr/local/bin/tailscale \
  "$image" "$@"
