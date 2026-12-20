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

# pure's fish_title prepends the full path and repeats the command; the one
# below replaces it, reusing pure's window-title directory shortening.
set -g pure_shorten_window_title_current_directory_length 1

# The pane title: the running command while one runs, otherwise the
# abbreviated directory. Inside Zellij it is also the window title and the
# status bar's title, which follow whatever the focused program sets.
function fish_title
    if set -q argv[1]
        string shorten -m 30 -- $argv[1]
        return
    end
    fish_prompt_pwd_dir_length=$pure_shorten_window_title_current_directory_length prompt_pwd
end

command -q zoxide; and zoxide init fish --cmd c | source

function fish_greeting
    command -q pfetch; and pfetch
end
