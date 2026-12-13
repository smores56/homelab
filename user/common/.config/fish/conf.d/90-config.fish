# async-prompt runs each prompt function in a non-interactive fish, so the
# plugins' functions must autoload there too; only their conf.d is interactive.
for plugin in ~/.local/share/fish-plugins/{pure,async-prompt,done}
    test -d $plugin/functions
    and set fish_function_path $fish_function_path[1] $plugin/functions $fish_function_path[2..]
end

# Interactive fish. The environment came from conf.d/00-env.fish and the
# abbreviations from the other conf.d files; mise owns config.fish and activates
# there, after this file.
status is-interactive; or return

# Settings the plugins read when they load.
set -g async_prompt_functions _pure_prompt_git fish_right_prompt
# pure probes /proc/1/cgroup for containers, which hidepid hides on smortress.
set -g pure_enable_container_detection false
set -g __done_min_cmd_duration 10000
set -g __done_exclude '^(hx|lazygit|yazi|zellij|claude|bat)\b' '^git (?!push|pull|fetch)'

# Pinned clones from mise.toml [bootstrap.repos], in load order: async-prompt
# wraps pure's prompt functions, so pure comes first. No plugin manager.
for plugin in ~/.local/share/fish-plugins/{pure,async-prompt,done}
    for f in $plugin/conf.d/*.fish
        source $f
    end
end

# pure's fish_title prepends the full path and repeats the command. Zellij shows
# this as the tab name: the command alone at 30 columns while one runs, and the
# abbreviated path (pure's window-title shortening) whenever the pane is idle.
set -g pure_shorten_window_title_current_directory_length 1

function fish_title
    if set -q argv[1]
        echo -- (string shorten -m 30 -- $argv[1])
        return
    end
    fish_prompt_pwd_dir_length=$pure_shorten_window_title_current_directory_length prompt_pwd
end

# Zellij borrows a tab's name from the title of its lone tiled pane, then falls
# back to "Tab #2" as soon as the tab holds a second one. Name the tab after this
# pane's folder at its first prompt, so splitting a tab keeps a name worth
# reading.
function __zellij_name_tab --on-event fish_prompt
    set -q ZELLIJ; or return
    set -q __zellij_tab_named; and return
    command -q zellij-tab-name; or return
    set -g __zellij_tab_named 1
    zellij-tab-name (fish_title)
end

command -q zoxide; and zoxide init fish --cmd c | source

function fish_greeting
    command -q pfetch; and pfetch
end
