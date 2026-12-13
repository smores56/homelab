# zsh and bash source this file and fish imports what it exports. POSIX sh, and
# nothing here forks or touches the network: every shell pays for it.

# A ZDOTDIR inherited from a session older than this file would make every
# later zsh skip ~/.zshenv, and with it this environment.
unset ZDOTDIR

# Move an entry to the front of PATH. Login zsh on macOS reorders PATH with
# path_helper after ~/.zshenv, so ~/.zprofile sources this file again and the
# entries must move, not merely be present.
_env_front() {
    _env_rest=
    _env_ifs=$IFS
    IFS=:
    for _env_p in $PATH; do
        [ "$_env_p" = "$1" ] || _env_rest=${_env_rest:+$_env_rest:}$_env_p
    done
    IFS=$_env_ifs
    PATH=$1${_env_rest:+:$_env_rest}
}

# The opencode installer writes its binary to ~/.opencode/bin and adds nothing
# to PATH itself; it follows the wrappers and shims fronted below.
[ -d "$HOME/.opencode/bin" ] && _env_front "$HOME/.opencode/bin"

# ~/.local/bin first so a wrapper (opencode, sdlc) wins over a tool of the same
# name; mise shims next, which is how every shell resolves the pinned tools.
_env_front "${XDG_DATA_HOME:-$HOME/.local/share}/mise/shims"
_env_front "$HOME/.local/bin"
export PATH

export EDITOR=ms
export VISUAL=ms
export PAGER=bat
export BAT_THEME=ansi
export MANPAGER="sh -c 'col -bx | bat -l man -p'"

export SDLC_REPO=smores56/ai-sdlc-state
# The ai-sdlc checkout: the CLI and the agent skills. The registry
# issues live in is the state tree, named by SDLC_REPO above. A machine that
# made no clone names no path -- flow and the skills link step would read a
# checkout that is not there -- so the export follows the directory.
[ -d "$HOME/Repos/github.com/smores56/ai-sdlc" ] &&
    export SDLC_CHECKOUT=$HOME/Repos/github.com/smores56/ai-sdlc
# The file-state ledger sdlc writes and reads.
[ -d "$HOME/Repos/github.com/smores56/ai-sdlc-state" ] &&
    export AI_SDLC_STATE=$HOME/Repos/github.com/smores56/ai-sdlc-state

# The employer's flat checkout root, when it exists (see ~/.claude/work.md).
[ -d "$HOME/Blitzy" ] && export BLITZY_REPOS_DIR="$HOME/Blitzy"

# sops unwraps the passphrase-protected age identity through this wrapper, so
# no plaintext identity is ever on disk. Pin the reader: a project mise config
# can put a hostile age first on PATH, and this exec gets the passphrase.
if command -v mise >/dev/null 2>&1; then
    SOPS_AGE_BIN=$(mise -C "$HOME" which age 2>/dev/null) || SOPS_AGE_BIN=
    [ -x "$SOPS_AGE_BIN" ] && export SOPS_AGE_BIN
fi
[ -x "$HOME/.local/bin/sops-age-key" ] && export SOPS_AGE_KEY_CMD="$HOME/.local/bin/sops-age-key"

# One canonical reader set for every checkout: a repo's own .sops.yaml is only
# a fallback for a shell that does not source this file.
_sops_config=${XDG_CONFIG_HOME:-$HOME/.config}/sops/sops.yaml
[ -r "$_sops_config" ] && export SOPS_CONFIG="$_sops_config"
unset _sops_config

_env_f=${XDG_CONFIG_HOME:-$HOME/.config}/gh/token
# read fails at a missing final newline, but the token is still read.
[ -r "$_env_f" ] && { read -r GH_TOKEN <"$_env_f" || [ -n "$GH_TOKEN" ]; } && export GH_TOKEN

# OpenCode's provider keys, decrypted to one mode-600 file. A shell gets them
# for --standalone and one-off runs; the shared service is a separate process
# and is given the same pair by `opencode service set env`.
_env_f=${XDG_CONFIG_HOME:-$HOME/.config}/opencode/.env
if [ -r "$_env_f" ]; then
    while IFS='=' read -r _env_k _env_v; do
        case $_env_k in
            NEURALWATT_API_KEY|TINYFISH_API_KEY) export "$_env_k=$_env_v" ;;
        esac
    done <"$_env_f"
fi

for _env_f in "${XDG_CONFIG_HOME:-$HOME/.config}"/shell/env.d/*.sh; do
    # shellcheck source=/dev/null
    [ -r "$_env_f" ] && . "$_env_f"
done

unset _env_f _env_p _env_rest _env_ifs _env_k _env_v
unset -f _env_front
