#!/usr/bin/env bash
# Create the Podman secrets the application Quadlets mount, from the files
# sops-decrypt wrote into /run. A secret is re-created on every boot, so a
# rotated ciphertext reaches the next container creation with no manual step.
#
# The value never appears in argv or in the environment of this process: podman
# reads it from the decrypted file.
set -euo pipefail

secrets_dir=${HOMELAB_SECRETS_DIR:-/run/homelab/secrets}
podman_bin=${PODMAN_BIN:-podman}

# Secret name == ciphertext name without the .yaml suffix. Only secrets that a
# Quadlet declares are listed here; an unlisted file is a manifest mistake, not
# something to publish.
# One line on purpose: the application Quadlet suite (tests/core/app-quadlets-*.bats)
# reads the names from the `readonly names=(` line to prove every declared secret has
# a decrypted source.
readonly names=(immich-db-password opdshelf-admin-password agent-immich-api-key agent-thundermail-app-password agent-hosted-key tinyfish-api-key simplefin-access-url agent-machine-github-token agent-ui-general-password agent-1password-service-account)

for name in "${names[@]}"; do
  src=$secrets_dir/$name.yaml
  if [[ ! -s $src ]]; then
    echo "quadlet-secrets: $src is missing; sops-decrypt did not produce it" >&2
    exit 1
  fi
  # --replace keeps a stale secret from a previous boot from shadowing the
  # current ciphertext. Existing containers keep the value they were created
  # with, and this unit is ordered before every container that declares one.
  if ! "$podman_bin" secret create --replace "$name" "$src" >/dev/null 2>&1; then
    echo "quadlet-secrets: could not create the $name secret" >&2
    exit 1
  fi
  echo "quadlet-secrets: secret $name is current"
done
