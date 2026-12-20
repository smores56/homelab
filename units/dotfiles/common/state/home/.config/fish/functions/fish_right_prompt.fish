function fish_right_prompt --description 'whether the dotfiles apply failed, a bootstrap is needed and how far the checkout is behind'
    # Fish 4.1 asks for a simplified prompt for scrollback; a check does not
    # belong in the line that is already history.
    contains -- --final-rendering $argv; and return
    # The hourly job's unattended apply leaves this file when it fails; a file
    # test, because the prompt redraws constantly.
    set -l state (set -q XDG_STATE_HOME; and echo $XDG_STATE_HOME; or echo ~/.local/state)
    set -l failed 0
    if test -e $state/dotfiles-apply.failed
        set failed 1
        set_color red
        echo -n "dotfiles apply failed"
        set_color normal
    end
    # The pull changed something only `mise bootstrap` delivers.
    if test -e $state/dotfiles-bootstrap.needed
        test $failed = 1; and echo -n ' '
        set failed 1
        set_color red
        echo -n "bootstrap needed"
        set_color normal
    end
    # The hourly fetch keeps the upstream ref fresh, so this needs no network.
    set -l checkout (path resolve ~/.config/mise/..)
    set -l behind (git -C $checkout rev-list --count 'HEAD..@{u}' 2>/dev/null)
    string match -rq '^\d+$' -- "$behind"; or return
    test "$behind" -gt 0; or return
    test $failed = 1; and echo -n ' '
    set_color yellow
    echo -n "dotfiles ↑$behind"
    set_color normal
end
