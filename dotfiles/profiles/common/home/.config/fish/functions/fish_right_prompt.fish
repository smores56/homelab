function fish_right_prompt --description 'whether the dotfiles bootstrap failed and how far the checkout is behind'
    # Fish 4.1 asks for a simplified prompt for scrollback; a check does not
    # belong in the line that is already history.
    contains -- --final-rendering $argv; and return
    # The 15-minute job leaves this file when the unattended bootstrap fails;
    # the next tick retries until it succeeds. A file test, because the prompt
    # redraws constantly.
    set -l state (set -q XDG_STATE_HOME; and echo $XDG_STATE_HOME; or echo ~/.local/state)
    set -l failed 0
    if test -e $state/dotfiles-apply.failed
        set failed 1
        set_color red
        echo -n "dotfiles apply failed"
        set_color normal
    end
    # The fetch keeps the upstream ref fresh, so this needs no network.
    set -l checkout (path resolve ~/.config/mise/..)
    set -l behind (git -C $checkout rev-list --count 'HEAD..@{u}' 2>/dev/null)
    string match -rq '^\d+$' -- "$behind"; or return
    test "$behind" -gt 0; or return
    test $failed = 1; and echo -n ' '
    set_color yellow
    echo -n "dotfiles ↑$behind"
    set_color normal
end
