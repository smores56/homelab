#!/usr/bin/env bash
# The credential helper git calls once the shim has stripped the token from the
# clone URL. It reads the token systemd handed the unit as a credential, so the
# PAT exists only in /run/credentials/<unit>/ and never in a .git/config.
#
# git invokes this with one prompt argument and expects the answer on stdout.
set -euo pipefail

prompt=${1:-}
token_file=${CREDENTIALS_DIRECTORY:-}/github-token

# A PAT goes in the password field; the username GitHub wants alongside it is a
# fixed string, and git only asks because the URL no longer carries one.
if [[ $prompt == *[Uu]sername* ]]; then
  printf '%s\n' x-access-token
  exit 0
fi

if [[ ! -r $token_file ]]; then
  echo "askpass: $token_file is unreadable; the unit's LoadCredential did not run" >&2
  exit 1
fi
IFS= read -r token <"$token_file" || true
if [[ -z ${token:-} ]]; then
  echo "askpass: $token_file is empty" >&2
  exit 1
fi
printf '%s\n' "$token"
