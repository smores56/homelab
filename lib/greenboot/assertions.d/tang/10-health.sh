#!/bin/sh
# greenboot's required check for this host, in two parts.
#
# A box with no keys yet (a fresh install, before runbook.md copies them in) is
# healthy: tangd serves an empty advert, and that is the documented first state.
# Once keys exist, the advert must answer and its first thumbprint must equal the
# value staged at /etc/homelab/expected-thumbprint, when the runbook put one there:
# a bad copy, a SELinux label the daemon cannot read, or a socket that did not
# start would otherwise be marked good and rolled back only by luck.
set -eu
if ! ls /var/db/tang/*.jwk >/dev/null 2>&1; then
  echo "tang: no keys staged yet"
  exit 0
fi
adv=$(curl -fsS --max-time 10 http://127.0.0.1:7654/adv) || {
  echo "tang: the advert did not answer on 7654" >&2
  exit 1
}
if [ -s /etc/homelab/expected-thumbprint ]; then
  # tang-show-keys is the package's own reader of the advert; the jose CLI is a
  # separate package this host does not install.
  want=$(tr -d '[:space:]' </etc/homelab/expected-thumbprint)
  tang-show-keys 7654 | grep -qxF "$want" || {
    echo "tang: the advert does not carry the staged thumbprint $want" >&2
    exit 1
  }
fi
echo "tang: advert answers"
