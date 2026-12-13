# Abbreviations for every machine; the lane files later in conf.d add to them
# or replace one.
status is-interactive; or return

abbr -a e '$EDITOR'
abbr -a f yazi
abbr -a g lazygit
abbr -a o opencode
abbr -a l eza --icons --group-directories-first -lh
abbr -a m mkdir -p
abbr -a s 'sdlc list'
# `d` converges this machine: bootstrap runs the dotfile phase with its pre
# and post hooks (env check, host record, user dirs, stale-link prune, the
# failed-apply marker, sdlc skill links), so it also clears what the hourly
# unattended apply left behind. --prune drops links to files the checkout no
# longer has; --yes skips the removal prompt.
abbr -a d 'mise bootstrap --prune-dotfiles --yes'
# ~/.config/mise links into the checkout; path resolve follows the link, where a
# lexical ".." would stay inside the link.
abbr -a dc 'c (path resolve ~/.config/mise/..)'
abbr -a gw git worktree
# fish's own clipboard functions: copy also sends OSC 52, so it works over SSH
# and through zellij; paste reads pbpaste or wl-paste locally.
abbr -a copy fish_clipboard_copy
abbr -a paste fish_clipboard_paste

# Pickers. Cancelling fzf prints nothing, so read fails and nothing runs.
abbr -a ef 'fd -t f | fzf | read f; and $EDITOR $f'
abbr -a et 'rg -n . | fzf -d : --nth 3.. | string replace -r \'^([^:]+:\d+):.*\' \'$1\' | read f; and $EDITOR $f'
# Worktrees live under .worktrees; the current checkout is offered as "root".
abbr -a w 'printf "%s\n" root (path basename .worktrees/* 2>/dev/null) | fzf | read -l w; and c (test "$w" = root; and echo .; or echo .worktrees/$w)'
