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

# machine_tracked: the tracked paths the machine domains own. `user/` is the
# human-interactive domain imported from dotfiles: it has its own gate and its
# own CI, and a machine checker that read it would judge machine rules over
# files that never reach a host.
machine_tracked() {
  git -C "${repo:?machine_tracked needs the caller to set repo}" \
    ls-files -- . ':(exclude)user/**' ':(exclude)tests/**' ':(exclude,glob)**/tests/**'
}

# tree_files: every file on disk in this tree, minus the two directories that are
# not this tree. `.git` is history, and `.worktrees/` holds other checkouts --
# task worktrees live inside the repository -- so a second checkout carries a
# copy of this history rather than a second copy of an artifact, and reading it
# fails every branch from the tree it was cut from. A caller that means committed
# content asks git (`git ls-files`); this one means what a stray render or an
# untracked backup left on disk.
tree_files() {
  find "${repo:?tree_files needs the caller to set repo}" \
    \( -path "$repo/.git" -o -path "$repo/.worktrees" \) -prune \
    -o -type f -print
}
