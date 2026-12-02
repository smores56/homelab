#!/usr/bin/env bash
# The git this capture's tool finds first on PATH.
#
# python-github-backup builds every clone URL as
# https://<token>:x-oauth-basic@github.com/<owner>/<repo>.git and passes it to
# `git clone` / `git remote set-url`. Git treats a URL carrying both a user and a
# password as complete, so no credential helper is consulted and the token is
# written verbatim into <repo>/.git/config -- inside the dataset the Restic plane
# ships offsite. This wrapper removes the userinfo before git parses it; the
# credentials come back through GIT_ASKPASS, which is the unit's other helper, so
# nothing about the token ever reaches a file.
#
# Parameter expansion, not sed or python: the token must not appear in any
# subprocess's argv, where the process table and a failure log would both see it.
set -euo pipefail

git_bin=${GIT_REAL:-/usr/bin/git}
token_file=${CREDENTIALS_DIRECTORY:-}/github-token

token=''
if [[ -r $token_file ]]; then
  IFS= read -r token <"$token_file" || true
fi

args=()
for arg in "$@"; do
  if [[ -n $token && $arg == *"//$token:x-oauth-basic@"* ]]; then
    args+=("${arg//"//$token:x-oauth-basic@"/"//"}")
  else
    args+=("$arg")
  fi
done
exec "$git_bin" "${args[@]}"
