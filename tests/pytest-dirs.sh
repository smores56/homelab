#!/bin/sh
# tests/pytest-dirs.sh maps changed paths to the pytest directories that cover
# them: one directory per line, or nothing. It is the pytest half of the
# selector, shared by tests/gate.sh and CI so both run the same set.
#
# usage: tests/pytest-dirs.sh --all
#        ... | tests/pytest-dirs.sh
#
# A change under apps/<pkg>/ or infra/lib/python/<pkg>/ selects that package's tests
# directories. pyproject.toml, a pytest config, or a Python file outside those
# roots selects every directory: pytest may import it from anywhere, so the
# narrowing is only safe when the owning package is known.
set -u

root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
cd "$root" || exit 1

all=false
case ${1-} in
  --all) all=true ;;
  -*)
    printf 'usage: %s [--all]\n' "$0" >&2
    exit 2
    ;;
esac

all_dirs() {
  find infra/lib/python apps -type d -name tests \
    -not -path '*/.venv/*' -not -path '*/__pycache__/*' 2>/dev/null | sort
}

if $all; then
  all_dirs
  exit 0
fi

out=$(mktemp "${TMPDIR:-/tmp}/pytest-dirs.XXXXXX") || exit 1
trap 'rm -f "$out"' EXIT HUP INT TERM
: >"$out" || exit 1
every=false

while IFS= read -r path; do
  [ -n "$path" ] || continue
  case $path in
    user/*)
      # The human-interactive domain has its own gate; machine pytest reads
      # nothing there, not even a Python file it would otherwise collect.
      ;;
    pyproject.toml | pytest.ini | tox.ini | setup.cfg | conftest.py)
      every=true
      break
      ;;
    apps/_shared/*)
      printf '%s\n' apps/_shared/tests apps/tinyfish_proxy/tests >>"$out"
      ;;
    apps/*)
      rest=${path#apps/}
      pkg=${rest%%/*}
      if [ -d "apps/$pkg" ] && [ "$pkg" != "$rest" ]; then
        [ -d "apps/$pkg/tests" ] && printf '%s\n' "apps/$pkg/tests" >>"$out"
      else
        every=true
        break
      fi
      ;;
    infra/lib/python/*)
      rest=${path#infra/lib/python/}
      pkg=${rest%%/*}
      if [ -d "infra/lib/python/$pkg" ] && [ "$pkg" != "$rest" ]; then
        find "infra/lib/python/$pkg" -type d -name tests -print >>"$out"
      else
        every=true
        break
      fi
      ;;
    tests/fixtures/imap/*)
      printf '%s\n' "apps/agent_media/tests" "infra/lib/python/data_plane/tests" >>"$out"
      ;;
    *.py)
      every=true
      break
      ;;
  esac
done

if $every; then
  all_dirs
else
  sort -u "$out"
fi
