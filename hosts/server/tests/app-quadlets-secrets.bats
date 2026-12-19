#!/usr/bin/env bats
# bats file_tags=core
# Runtime Podman secrets come from each Materia component's SOPS/age vault
# slice, never from a decrypted boot file. Every one is prefixed `materia-` by
# the controller, declared in its own component manifest, and consumed only by
# a resource in that component.
#
# One file of the suite that was tests/core/app-quadlets.bats, split so bats can
# run the sections as parallel files (a file is one job).
#
#   bats hosts/server/tests/app-quadlets-secrets.bats
load ../../../tests/helpers
load ./app-quadlets-lib

load ./app-quadlets-list-lib
setup_file() { aq_setup_file; }
setup() { aq_setup; }

@test "every application Podman secret is a Materia vault secret" {
  local secret
  declared=$(grep -h '^Secret=' "${app_quadlets[@]}" | cut -d= -f2 | cut -d, -f1 | sort -u)
  [[ -n $declared ]]
  for secret in $declared; do
    case $secret in
      materia-*) ;;
      *)
        printf 'unprefixed Podman secret: %s\n' "$secret" >&2
        return 1
        ;;
    esac
  done
}

@test "every generated component secret is declared and consumed inside its component" {
  local manifest component secret file found
  for manifest in apps/materia/components/*/MANIFEST.toml; do
    component=$(basename "$(dirname "$manifest")")
    while IFS= read -r secret; do
      [[ -n $secret ]] || continue
      found=0
      for file in "apps/materia/components/$component"/*; do
        [[ -f $file && $(basename "$file") != MANIFEST.toml ]] || continue
        if grep -qF -- "materia-$secret" "$file"; then
          found=1
          break
        fi
      done
      if ((!found)); then
        printf '%s declares %s but no resource consumes materia-%s\n' \
          "$component" "$secret" "$secret" >&2
        return 1
      fi
      if grep -qE "^${secret//./\\.}\.yaml[[:space:]]" \
        hosts/server/rootfs/usr/share/homelab/secrets.manifest; then
        printf '%s is a runtime secret and must not be in the boot manifest\n' "$secret" >&2
        return 1
      fi
    done < <(sed -n 's/^Secrets = \[\(.*\)\]$/\1/p' "$manifest" |
      tr ',' '\n' | sed 's/[][ "]/ /g' | tr ' ' '\n')
  done
}

@test "no Secret= line anywhere in the generated components is unprefixed" {
  run bash -c "! grep -rh '^Secret=' apps/materia/components | grep -qv '^Secret=materia-'"
  assert_success
}

@test "the retired boot-side Podman secret plane is gone" {
  refute [ -e hosts/server/scripts/quadlet-secrets.sh ]
  refute [ -e hosts/server/units/systemd/quadlet-secrets.service ]
  refute [ -e units/secrets/state/apps.json ]
  refute [ -e units/secrets/state/agents.json ]
}
