#!/usr/bin/env bash
# Render the Restic password and R2 env credentials into root-only runtime
# files for backup containers from the existing central-vault leaves. The
# operators/extract output stays in root-only temporary files under umask 077
# and values are never printed, logged, or placed on a command line.
set -euo pipefail
umask 077

runtime_dir=${BACKUP_SECRETS_DIR:-/run/homelab/secrets}
default_vault=/var/lib/materia/source/secrets/vault.yml
# Transition fallback for the pre-state-branch source layout on main.
if [[ ! -s $default_vault && -s /var/lib/materia/source/units/materia/state/secrets/vault.yml ]]; then
  default_vault=/var/lib/materia/source/units/materia/state/secrets/vault.yml
fi
vault_file=${BACKUP_VAULT_FILE:-$default_vault}
age_key=${BACKUP_AGE_KEY_FILE:-/var/lib/homelab/age/keys.txt}
sops_bin=${SOPS_BIN:-sops}
python_bin=${BACKUP_PYTHON_BIN:-/usr/libexec/homelab/venv/bin/python}

die() {
  printf 'backup-secrets-render: %s\n' "$*" >&2
  exit 1
}

install_runtime_file() { # destination
  local destination=$1 tmp
  tmp=$(mktemp "$runtime_dir/.$(basename -- "$destination").XXXXXX")
  printf '%s' "$tmp"
}

[[ $EUID -eq 0 ]] || die "must run as root"
[[ -s $vault_file && ! -L $vault_file ]] || die "central vault is missing: $vault_file"
[[ -s $age_key && ! -L $age_key ]] || die "machine age identity is missing: $age_key"
if [[ -L $runtime_dir ]]; then
  die "refusing runtime directory: $runtime_dir"
fi
if [[ -e $runtime_dir ]]; then
  [[ -d $runtime_dir ]] || die "refusing runtime directory: $runtime_dir"
else
  mkdir -m 0700 -- "$runtime_dir"
fi

render_restic() {
  local tmp=$1
  if ! SOPS_AGE_KEY_FILE="$age_key" SOPS_AGE_KEY="" "$sops_bin" --decrypt \
    --extract '["hosts"]["server"]["restic"]["password"]' "$vault_file" >"$tmp" 2>/dev/null; then
    die "cannot extract hosts.server.restic.password from the central vault"
  fi
  [[ -s $tmp ]] || die "hosts.server.restic.password is empty"
  if [[ "$(tail -c 1 -- "$tmp" | wc -l)" -eq 0 ]]; then
    printf '\n' >>"$tmp"
  fi
}

render_r2() {
  local tmp=$1
  if ! SOPS_AGE_KEY_FILE="$age_key" SOPS_AGE_KEY="" "$sops_bin" --decrypt \
    --extract '["hosts"]["server"]["r2"]' --output-type json "$vault_file" |
    "$python_bin" -c '
import json
import sys

data = json.load(sys.stdin)
access = data.get("access_key_id")
secret = data.get("secret_access_key")
if not isinstance(access, str) or not access or not isinstance(secret, str) or not secret:
    raise SystemExit(1)
sys.stdout.write(
    "AWS_ACCESS_KEY_ID=" + access + "\n"
    "AWS_SECRET_ACCESS_KEY=" + secret + "\n"
    "AWS_DEFAULT_REGION=auto\n"
)
' >"$tmp"; then
    die "cannot extract hosts.server.r2 from the central vault"
  fi
  [[ -s $tmp ]] || die "hosts.server.r2 rendered no credentials"
}

restic_tmp=$(install_runtime_file "$runtime_dir/restic-password.yaml")
r2_tmp=$(install_runtime_file "$runtime_dir/r2-credentials.yaml")
trap 'rm -f -- "$restic_tmp" "$r2_tmp"' EXIT

render_restic "$restic_tmp"
render_r2 "$r2_tmp"

chmod 0600 -- "$restic_tmp" "$r2_tmp"
chown 0:0 -- "$restic_tmp" "$r2_tmp"
mv -f -- "$restic_tmp" "$runtime_dir/restic-password.yaml"
mv -f -- "$r2_tmp" "$runtime_dir/r2-credentials.yaml"

printf 'backup-secrets-render: rendered Restic and R2 runtime secrets under %s\n' "$runtime_dir"
