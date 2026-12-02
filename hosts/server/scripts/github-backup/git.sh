#!/usr/bin/env bash
# The git this capture's tool finds first on PATH.
#
# python-github-backup builds every clone URL with the credential inside it --
# https://<token>:x-oauth-basic@github.com/... for a classic token,
# https://oauth2:<token>@... for a fine-grained one -- and hands it to
# `git clone` / `git remote set-url`. Git treats a URL carrying userinfo as
# authenticated, so no helper is consulted and the URL is written verbatim into
# <repo>/.git/config: inside the dataset the Restic plane ships offsite, where a
# later scrub cannot un-reference a blob an existing snapshot holds. Removing the
# userinfo before git parses the URL is what keeps the token out; the credential
# comes back through GIT_ASKPASS, which is the unit's other helper.
#
# Parameter expansion, not sed or python: the argument must not leave this
# process as another argv, where the process table would see it.
set -euo pipefail

git_bin=${GIT_REAL:-/usr/bin/git}

args=()
for arg in "$@"; do
  if [[ $arg == *://*@* ]]; then
    args+=("${arg%%://*}://${arg#*://*@}")
  else
    args+=("$arg")
  fi
done
exec "$git_bin" "${args[@]}"
