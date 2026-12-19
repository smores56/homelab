# shellcheck shell=bash
# shellcheck disable=SC2034
# What "this deployment works" means on smorespi, for greenboot.
#
# The check that runs this file is units/platform/state/greenboot/required.d/10-health.sh; the
# image installs it as /etc/greenboot/assertions.d/10-health.sh. Everything that
# differs between hosts is here -- the name the verdict carries, the budget, and
# what is probed -- so the shared check has no host in it.
#
# A fresh install has no key yet: tangd serves an empty advert, and that is the
# documented first state, so the check passes. Once an advertised signing key
# exists, the advert must answer and carry the thumbprint the runbook staged at
# /etc/homelab/expected-thumbprint. A bad copy, a SELinux label the daemon cannot
# read, or a socket that did not start would otherwise be marked good and rolled
# back only by luck.
check_name=10-tang-health
# greenboot's unit is a oneshot with systemd's 90 s default, so a budget past
# that would be killed mid-wait and read as a failure. 60 s is the edge's number
# for the same shape and leaves the unit room to report the verdict.
budget=${GREENBOOT_TANG_BUDGET:-60}
keys_dir=${GREENBOOT_TANG_KEYS_DIR:-/var/db/tang}
expected_file=${GREENBOOT_TANG_EXPECTED:-/etc/homelab/expected-thumbprint}

assertions() {
  # Tang advertises only the non-hidden *.jwk files; a directory that holds a
  # retired key (leading `.`) but no advertised signing key serves an empty
  # advert, which is the same first state.
  shopt -s nullglob
  local keys=("$keys_dir"/*.jwk)
  shopt -u nullglob
  if ((${#keys[@]} == 0)); then
    printf '%s: no keys staged yet\n' "$check_name" >&2
    return
  fi

  local wanted=''
  if [[ -s $expected_file ]]; then
    wanted=$(tr -d '[:space:]' <"$expected_file")
  fi

  # A keyed host with no staged thumbprint is not a working host: §5 stages the
  # file before the switch, and accepting any advert here would green-light a
  # host serving a key nobody can bind. Only the keyless first state is exempt.
  if [[ -z $wanted ]]; then
    report expected "keys exist but $expected_file is empty or missing"
    return
  fi

  local answered=''
  while :; do
    if curl -fsS --max-time 10 http://127.0.0.1:7654/adv >/dev/null 2>&1; then
      answered=1
      # tang-show-keys is the package's own reader of the advert; the jose CLI
      # is a separate package this host does not install.
      if tang-show-keys 7654 2>/dev/null | grep -qxF -- "$wanted"; then
        printf '%s: advert answers\n' "$check_name" >&2
        return
      fi
    else
      answered=''
    fi
    if expired; then
      break
    fi
    wait_step
  done

  if [[ -z $answered ]]; then
    report advert "did not answer on 7654"
  else
    report advert "does not carry the staged thumbprint $wanted"
  fi
}
