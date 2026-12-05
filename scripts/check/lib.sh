# shellcheck shell=bash
# The one ok/fail every counting checker prints through. A failing gate is read
# line by line by whoever has to fix it, so the report is a contract: `ok   <what>`
# when a rule holds, `FAIL <what>: <why>` when it does not, and one `N checks, N
# problems` at the end whose arithmetic is the exit status. Holding six scripts to
# that shape by hand is what let them drift apart; sourcing it is what keeps them
# from drifting again.
checks=0
problems=0
ok() {
  checks=$((checks + 1))
  printf 'ok   %s\n' "$1"
}
fail() {
  checks=$((checks + 1))
  problems=$((problems + 1))
  if [[ -n ${2:-} ]]; then
    printf 'FAIL %s: %s\n' "$1" "$2" >&2
  else
    printf 'FAIL %s\n' "$1" >&2
  fi
}
summary() {
  printf '\n%d checks, %d problems\n' "$checks" "$problems"
  ((problems == 0))
}

# tree_files: every file that is this tree, and nothing that is not. `.git` is
# history and `.worktrees/` holds other checkouts -- task worktrees live inside
# the repository -- so neither is content here. A second checkout carries a copy
# of this history, not a second copy of an artifact, and reading it fails every
# branch from the tree it was cut from.
tree_files() {
  find "${repo:?tree_files needs the caller to set repo}" \
    \( -path "$repo/.git" -o -path "$repo/.worktrees" \) -prune \
    -o -type f -print
}
