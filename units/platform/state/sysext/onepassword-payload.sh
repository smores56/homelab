#!/usr/bin/env bash
# Stage the pinned 1Password vendor RPM into a host's sysext payload.
#
#   units/platform/state/sysext/onepassword-payload.sh --config units/hosts/laptop/state/sysext/layers/laptop-credential-apps/1password.env \
#     --payload <dir> [--rpm <file>] [--key <file>] [--check]
#
# A sysext carries /usr and /opt only, and a package's %post does not run in a
# sysext build. This recipe reproduces the parts that matter: extract the signed
# RPM with rpm-payload.sh (which drops /etc, /var and /run and keeps modes and
# symlinks), add the two /usr/bin symlinks and the MCP backwards-compat alias,
# apply chrome-sandbox 4755 and the setgid helper groups, and keep the desktop
# file and icons the RPM carries under /usr. The image owns PAM, the polkit
# action, sysusers and the browser allowlist; the auto-update repo file the
# %post would write is never shipped, so the pin is the update path.
#
# `--check` validates the config without fetching; `--rpm` and `--key` are test
# seams for a local fixture RPM and key.
set -euo pipefail

self_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)

usage() {
  printf 'usage: %s --config <file> (--payload <dir> | --check) [--rpm <file>] [--key <file>]\n' \
    "${0##*/}" >&2
}

die() {
  printf 'onepassword-payload: %s\n' "$*" >&2
  exit 2
}

config='' payload='' rpm='' key='' check_only=0
while (($#)); do
  case $1 in
    --config)
      config=${2:-}
      shift 2
      ;;
    --payload)
      payload=${2:-}
      shift 2
      ;;
    --rpm)
      rpm=${2:-}
      shift 2
      ;;
    --key)
      key=${2:-}
      shift 2
      ;;
    --check)
      check_only=1
      shift
      ;;
    -h | --help)
      usage
      exit 0
      ;;
    *)
      die "unknown argument: $1"
      ;;
  esac
done
[[ -n $config ]] || {
  usage
  exit 2
}
if ((! check_only)); then
  [[ -n $payload ]] || {
    usage
    exit 2
  }
fi
[[ -r $config ]] || die "no pin config: $config"

# shellcheck source=/dev/null
source "$config"
: "${ONEPASSWORD_VERSION:?$config must name ONEPASSWORD_VERSION}"
: "${ONEPASSWORD_RPM_URL:?$config must name ONEPASSWORD_RPM_URL}"
: "${ONEPASSWORD_SHA256_AMD64:?$config must name ONEPASSWORD_SHA256_AMD64}"
: "${ONEPASSWORD_KEY_URL:?$config must name ONEPASSWORD_KEY_URL}"

[[ $ONEPASSWORD_VERSION =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] ||
  die "not a 1Password version: $ONEPASSWORD_VERSION"
expected_url="https://downloads.1password.com/linux/rpm/stable/x86_64/1password-${ONEPASSWORD_VERSION}.x86_64.rpm"
[[ $ONEPASSWORD_RPM_URL == "$expected_url" ]] ||
  die "the pinned URL is not the stable x86_64 RPM for ${ONEPASSWORD_VERSION}: $ONEPASSWORD_RPM_URL"
[[ $ONEPASSWORD_KEY_URL == 'https://downloads.1password.com/linux/keys/1password.asc' ]] ||
  die "not the 1Password release key: $ONEPASSWORD_KEY_URL"
[[ $ONEPASSWORD_SHA256_AMD64 =~ ^[0-9a-f]{64}$ ]] ||
  die "not a sha256: $ONEPASSWORD_SHA256_AMD64"

((check_only)) && exit 0

[[ -d $payload ]] || die "no payload tree: $payload"
if [[ -n $rpm ]]; then
  [[ -r $rpm ]] || die "cannot read RPM: $rpm"
fi
if [[ -n $key ]]; then
  [[ -r $key ]] || die "cannot read key: $key"
fi

work=$(mktemp -d "${TMPDIR:-/tmp}/onepassword-payload.XXXXXX")
trap 'find "$work" -mindepth 1 -delete; rmdir "$work"' EXIT

if [[ -z $key ]]; then
  key=$work/key
  curl -fsSL --proto '=https' --retry 3 --connect-timeout 10 --max-time 60 \
    -o "$key" "$ONEPASSWORD_KEY_URL" || die "cannot fetch the 1Password release key"
fi

extract=$work/extract
if [[ -n $rpm ]]; then
  "$self_dir/rpm-payload.sh" --rpm "$rpm" --key "$key" \
    --sha256 "$ONEPASSWORD_SHA256_AMD64" --out "$extract"
else
  "$self_dir/rpm-payload.sh" --url "$ONEPASSWORD_RPM_URL" --key "$key" \
    --sha256 "$ONEPASSWORD_SHA256_AMD64" --out "$extract"
fi

[[ ! -e $extract/etc ]] || die "the payload carries /etc"
app=$extract/opt/1Password
for file in 1password 1Password-BrowserSupport 1password-mcp chrome-sandbox; do
  [[ -f $app/$file ]] || die "the RPM does not carry /opt/1Password/$file"
done
[[ -s $extract/usr/share/applications/com.onepassword.OnePassword.desktop ]] ||
  die "the RPM does not carry the 1Password desktop file"
[[ -s $extract/usr/share/icons/hicolor/512x512/apps/1password.png ]] ||
  die "the RPM does not carry the 1Password icons"

# The MCP backwards-compat alias and the two PATH symlinks the %post creates.
ln -sfn /opt/1Password/1password-mcp "$app/onepassword-mcp"
install -d "$extract/usr/bin"
ln -sfn /opt/1Password/1password "$extract/usr/bin/1password"
ln -sfn /opt/1Password/1password-mcp "$extract/usr/bin/1password-mcp"

# The publisher runs this inside a root container over a payload directory owned
# by the runner; normalize ownership before setting groups and modes, because a
# chown clears setuid/setgid bits. A non-root run leaves the extract owned by
# the caller, who must be a member of the two helper groups.
if [[ $(id -u) -eq 0 ]]; then
  owner_uid=$(stat -c %u -- "$payload")
  owner_gid=$(stat -c %g -- "$payload")
  chown -R -- "$owner_uid:$owner_gid" "$extract"
fi

# The RPM's %post applies these after its file copy; without it the app rejects
# the browser helper with PipeAuthError(NoCreds) and chrome-sandbox cannot start.
chmod 4755 "$app/chrome-sandbox"
chgrp onepassword "$app/1Password-BrowserSupport"
chmod g+s "$app/1Password-BrowserSupport"
chgrp onepassword-mcp "$app/1password-mcp"
chmod g+s "$app/1password-mcp"

# Layer the extracted /usr and /opt over whatever earlier payload layers staged
# (Terra's package set, the Zellij release): the rows stage.sh layers later
# still win over the RPM's /usr copy, and /opt keeps these modes and symlinks.
for tree in usr opt; do
  [[ -d $extract/$tree ]] || continue
  if [[ -e $payload/$tree ]]; then
    [[ -d $payload/$tree ]] || die "the payload carries a non-directory /$tree: $payload/$tree"
    cp -a -- "$extract/$tree/." "$payload/$tree/"
  else
    cp -a -- "$extract/$tree" "$payload/$tree"
  fi
done

[[ ! -e $payload/etc ]] || die "the payload carries /etc"
[[ ! -e $payload/etc/yum.repos.d/1password.repo ]] ||
  die "the payload carries the 1Password auto-update repo"
assert_symlink() {
  local link=$1 target=$2
  [[ -L $link && $(readlink -- "$link") == "$target" ]] ||
    die "$link does not resolve to $target"
}
assert_symlink "$payload/usr/bin/1password" /opt/1Password/1password
assert_symlink "$payload/usr/bin/1password-mcp" /opt/1Password/1password-mcp
assert_symlink "$payload/opt/1Password/onepassword-mcp" /opt/1Password/1password-mcp
[[ $(stat -c %a -- "$payload/opt/1Password/chrome-sandbox") == 4755 ]] ||
  die "chrome-sandbox is not 4755"
[[ $(stat -c %a -- "$payload/opt/1Password/1Password-BrowserSupport") == 2755 ]] ||
  die "1Password-BrowserSupport is not setgid"
[[ $(stat -c %a -- "$payload/opt/1Password/1password-mcp") == 2755 ]] ||
  die "1password-mcp is not setgid"

printf 'onepassword-payload: %s -> %s\n' "$ONEPASSWORD_VERSION" "$payload"
