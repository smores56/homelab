# shellcheck shell=sh
# Go's defaults drop a $HOME/go tree outside XDG. The module cache is
# redownloadable, so it belongs in the cache dir, and installed binaries join
# the wrappers already first on PATH. GOCACHE is already under ~/.cache.
export GOPATH="${XDG_DATA_HOME:-$HOME/.local/share}/go"
export GOMODCACHE="${XDG_CACHE_HOME:-$HOME/.cache}/go/mod"
export GOBIN="$HOME/.local/bin"
