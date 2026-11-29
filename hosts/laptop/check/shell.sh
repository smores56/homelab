# shellcheck shell=bash
# shellcheck disable=SC2016,SC2034,SC2154  # the driver's globals, and the single-quoted literals these greps match
#
# shell: the image tree passes shellcheck. The build and refresh programs are
# the repository's now (scripts/*.sh), where the repo-wide lint group reads them.
if command -v shellcheck >/dev/null 2>&1 && shellcheck --version >/dev/null 2>&1; then
  if shellcheck -x check.sh check/*.sh rootfs/usr/libexec/smorespro/*; then
    ok "shellcheck"
  else
    bad "shellcheck"
  fi
else
  printf 'skip shellcheck (not installed)\n'
fi
