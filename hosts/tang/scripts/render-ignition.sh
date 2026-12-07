#!/usr/bin/env bash
# Render hosts/tang/ignition/tang.bu from the operator's inputs.
#
#   hosts/tang/scripts/render-ignition.sh --check
#   hosts/tang/scripts/render-ignition.sh --output /tmp/tang.ign
#
# The three operator inputs live under hosts/tang/ignition/operator/ (gitignored):
#
#   piv-9a-key     one `ssh-ed25519 ...` public key per line
#   wifi-psk       the SmoresNet WPA pre-shared key
#   password-hash  the smores account's sha512crypt hash
#
# The rendered document carries the WiFi key and the account hash, so it is
# written mode 0600 and the operator removes it after first boot. No value is
# passed on a command line: the renderer reads files and writes a 0600 temp.
set -euo pipefail

host=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
# The tree is read from here for the template, and the repo path is what the
# error messages name.
repo=$(cd -- "$host/../.." && pwd)
butane=${BUTANE:-butane}
operator_dir=$host/ignition/operator
output=$host/ignition/tang.ign
check=false

usage() {
  cat <<'EOF' >&2
usage: render-ignition.sh [--check] [--operator-dir DIR] [--output FILE]
  --check         validate the rendered document with butane; write nothing
  --operator-dir  where piv-9a-key, wifi-psk and password-hash live
                  (default: hosts/tang/ignition/operator)
  --output        rendered document path (default: hosts/tang/ignition/tang.ign)
EOF
  exit 2
}

while (($#)); do
  case "$1" in
    --check) check=true ;;
    --operator-dir)
      operator_dir=${2:?--operator-dir needs a value}
      shift
      ;;
    --output)
      output=${2:?--output needs a value}
      shift
      ;;
    -h | --help) usage ;;
    *) usage ;;
  esac
  shift
done

for f in piv-9a-key wifi-psk password-hash; do
  [[ -s $operator_dir/$f ]] ||
    {
      echo "missing or empty operator input: ${operator_dir#"$repo"/}/$f" >&2
      exit 1
    }
done

command -v "$butane" >/dev/null 2>&1 ||
  {
    echo "butane is not installed; install butane or set BUTANE" >&2
    exit 1
  }

command -v python3 >/dev/null 2>&1 ||
  {
    echo "python3 is not installed; it renders the operator values into the template" >&2
    exit 1
  }

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

# The values never enter the shell: python reads the operator files and writes
# the substituted template. The paths are the only argv.
python3 - "$host/ignition/tang.bu" "$operator_dir/piv-9a-key" \
  "$operator_dir/wifi-psk" "$operator_dir/password-hash" "$tmp/tang.bu" <<'PY'
import re
import sys

template, piv_path, psk_path, hash_path, out_path = sys.argv[1:6]


def fail(message):
    print(f"render-ignition: {message}", file=sys.stderr)
    raise SystemExit(1)


text = open(template, encoding="utf-8").read()

keys = [line.strip() for line in open(piv_path, encoding="utf-8") if line.strip()]
if not keys:
    fail("piv-9a-key holds no public key")
key_pattern = re.compile(r"ssh-ed25519 [A-Za-z0-9+/]+={0,2}(?: [^\n]*)?")
for key in keys:
    if not key_pattern.fullmatch(key):
        fail(f"not an ssh-ed25519 public key: {key}")
    if "'" in key:
        fail("an ssh public key comment may not carry a single quote")

psk = open(psk_path, encoding="utf-8").read().rstrip("\n")
if "\n" in psk or "\r" in psk:
    fail("wifi-psk must be one line")
if not (8 <= len(psk) <= 63 or re.fullmatch(r"[0-9a-fA-F]{64}", psk)):
    fail("wifi-psk must be 8-63 characters or 64 hex digits")

password_hash = open(hash_path, encoding="utf-8").read().strip()
if not re.fullmatch(r"\$6\$[^$]{1,16}\$[./A-Za-z0-9]{86}", password_hash):
    fail("password-hash must be sha512crypt (openssl passwd -6)")

key_line = "        - __SMORES_PIV_9A_KEY__"
if text.count(key_line) != 1:
    fail("the template no longer carries one PIV key placeholder line")
text = text.replace(
    key_line, "\n".join(f"        - '{key}'" for key in keys)
)

for placeholder, value in (
    ("__SMORESNET_PSK__", psk),
    ("__SMORES_PASSWORD_HASH__", password_hash),
):
    if text.count(placeholder) != 1:
        fail(f"the template no longer carries one {placeholder} placeholder")
    text = text.replace(placeholder, value)

if re.search(r"__[A-Z0-9_]+__", text):
    fail("an operator placeholder is still in the rendered document")

open(out_path, "w", encoding="utf-8").write(text)
PY

if $check; then
  "$butane" --check --strict "$tmp/tang.bu"
  echo "render-ignition: butane accepted hosts/tang/ignition/tang.bu" >&2
  exit 0
fi

umask 077
"$butane" --pretty --strict "$tmp/tang.bu" >"$tmp/tang.ign"
mkdir -p "$(dirname -- "$output")"
mv "$tmp/tang.ign" "$output"
chmod 0600 "$output"
echo "wrote $output" >&2
