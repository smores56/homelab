#!/usr/bin/env bats
# Cross-file consistency: the checkout root, the plain clone, the shared
# agent rules, the SDLC registries, and the ssh agent forwarding.
load ../helpers

@test "the checkout root matches in repos_root, bootstrap, the user dirs, and the install script" {
    # repos_root is rendered into git and fish, which expand ~; the shell
    # scripts and the user dirs spell the same place $HOME.
    var_root=$(sed -n 's|^repos_root = "~\(/[^"]*\)"$|$HOME\1|p' "$dotfiles_root/global/mise.personal.toml" | head -1)
    boot_root=$(sed -n 's|^ROOT=${BOOTSTRAP_ROOT:-\([^}]*\)}$|\1|p' "$dotfiles_root/scripts/bootstrap.sh" | head -1)
    dirs_root=$(sed -n 's|^XDG_REPOS_DIR="\(.*\)"$|\1|p' "$dotfiles_root/common/.config/user-dirs.dirs")
    run test -n "$var_root" -a "$var_root" = "$boot_root" -a "$var_root" = "$dirs_root"
    assert_success
    # The Linux machines' checkout is the clone under that root.
    run grep -qF "$var_root/github.com/smores56/homelab" "$dotfiles_root/scripts/install-mise.sh"
    assert_success
}

# mise renders no template in a dotfile source, so a path there would name one
# machine's checkout; a group's relative source starts at its root instead, and
# reaches at most a sibling group's directory.
@test "no dotfile source names a checkout path" {
    run grep -nE 'source = "(/|~|\.\./\.\.)' "$dotfiles_root"/global/*.toml "$dotfiles_root"/global/conf.d/*.toml
    assert_failure
}

# A more local file's list replaces the others, so an environment that set one
# would silently take over the machine's own. That own file is the gitignored
# config.local.toml detect-envs writes into the checkout, which the ~/.config/mise
# link exposes; git grep keeps it out and still covers every tracked file.
@test "only the machine's own file selects dotfile groups" {
    run git -C "$dotfiles_root" grep -nE '^[[:space:]]*dotfile_groups[[:space:]]*=' -- global
    assert_failure
}

@test "bootstrap makes a plain clone and no git get alias remains" {
    run grep -qF 'git clone "$REMOTE" "$repo"' "$dotfiles_root/scripts/bootstrap.sh"
    assert_success
    run grep -q 'git clone --bare' "$dotfiles_root/scripts/bootstrap.sh"
    assert_failure
    run grep -q 'alias.get' "$dotfiles_root/personal/.config/git/machine.inc.tera"
    assert_failure
    run grep -q '{{ vars.repos_root }}' "$dotfiles_root/personal/.config/git/machine.inc.tera"
    assert_success
    # The work profile renders its own root and depth: its clones are flat in
    # ~/Blitzy, one level below, not <host>/<owner>/<repo>.
    run grep -qF 'reposRoot = "{{ vars.repos_root }}"' "$dotfiles_root/work/.config/git/machine.inc.tera"
    assert_success
    run grep -qF 'reposDepth = "{{ vars.repos_depth }}"' "$dotfiles_root/work/.config/git/machine.inc.tera"
    assert_success
    # The work root stays the laptop's own, never the personal ~/Repos.
    run grep -qx 'repos_root = "~/Blitzy"' "$dotfiles_root/global/mise.work.toml"
    assert_success
}

@test "CLAUDE.md imports the shared global rules instead of copying them" {
    run grep -qxF '@~/.config/opencode/AGENTS.md' "$dotfiles_root/work/.claude/CLAUDE.md"
    assert_success
}

@test "the personal SDLC registry is hardcoded" {
    run grep -q 'SDLC_REPO=smores56/ai-sdlc-state' "$dotfiles_root/common/.config/shell/env.sh"
    assert_success
}

@test "the work SDLC registry is hardcoded" {
    run grep -q 'SDLC_REPO=smohr-blitzy/ai-sdlc-state' "$dotfiles_root/work/.config/shell/env.d/30-work.sh"
    assert_success
}

@test "the OpenCode server URLs are the tailnet on personal machines" {
    run grep -qxF 'export OPENCODE_REMOTE_URL=https://agent.stonecat-jazz.ts.net' \
        "$dotfiles_root/personal/.config/shell/env.d/20-personal.sh"
    assert_success
    run grep -qxF 'export OPENCODE_ASSISTANT_REMOTE_URL=https://assistant.stonecat-jazz.ts.net' \
        "$dotfiles_root/personal/.config/shell/env.d/20-personal.sh"
    assert_success
    run grep -qE 'OPENCODE_(ASSISTANT_)?REMOTE_URL' "$dotfiles_root/work/.config/shell/env.d/30-work.sh"
    assert_failure
}

@test "each OpenCode client reads its own password file" {
    run grep -qxF 'password_file=$config/opencode/remote-password' \
        "$dotfiles_root/personal/.local/bin/opencode"
    assert_success
    run grep -qxF 'password_file=$config/opencode/assistant-password' \
        "$dotfiles_root/personal/.local/bin/opencode-assistant"
    assert_success
    # The assistant has no coding-server fallback.
    run grep -q 'remote-password' "$dotfiles_root/personal/.local/bin/opencode-assistant"
    assert_failure
    run grep -qxF 'opencode_assistant=$config/opencode/assistant-password' \
        "$dotfiles_root/scripts/decrypt-secrets.sh"
    assert_success
    run grep -q 'OPENCODE_ASSISTANT_PASSWORD' "$dotfiles_root/scripts/decrypt-secrets.sh"
    assert_success
}

# The owner may write the checkout; the installed client files must not change
# under the owner until an apply. Every source under the client config and every
# OpenCode launcher is a copy with a fixed mode, so a newly added client file
# cannot silently deploy as a live link.
@test "every OpenCode client source is a fixed-mode copy" {
    command -v python3 >/dev/null || skip "python3 is not installed"
    python3 -c 'import tomllib' >/dev/null 2>&1 || skip "python3 has no tomllib"
    run python3 -c '
import subprocess, sys, tomllib
root, config = sys.argv[1], sys.argv[2]
groups = tomllib.load(open(config, "rb"))["dotfile_groups"]
sources = [
    ("common", "common/.config/opencode", "0644", None),
    ("personal", "personal/.local/bin", "0755", "opencode"),
    ("desktop-linux", "desktop-linux/.local/bin", "0755", "opencode"),
    ("desktop-linux", "desktop-linux/.local/share/applications", "0644", "ai.opencode.desktop.dev.desktop"),
]
missing = []
for group, prefix, mode, pattern in sources:
    files = subprocess.check_output(
        ["git", "-C", root, "ls-files", "--", prefix + "/*"]
    ).decode().split()
    for source in files:
        name = source.rsplit("/", 1)[-1]
        if pattern and not name.startswith(pattern):
            continue
        target = "~/" + source.split("/", 1)[1]
        entry = groups[group]["entries"].get(target)
        if not entry or entry.get("mode") != "copy" or entry.get("permissions") != mode:
            missing.append((source, target, entry))
assert not missing, missing
' "$dotfiles_root" "$dotfiles_root/global/conf.d/dotfiles.toml"
    assert_success
}

# The agent's shell tool runs a non-interactive bash, which reads no rc file.
# The configured wrapper sources the shared env before each command; a config
# that named a plain bash would leave GH_TOKEN behind.
@test "OpenCode's configured shell sources the shared env" {
    run grep -qF '"shell": "{env:HOME}/.config/shell/opencode/bash"' \
        "$dotfiles_root/common/.config/opencode/opencode.json"
    assert_success
    run test -x "$dotfiles_root/common/.config/shell/opencode/bash"
    assert_success
}

@test "the work profile's a abbreviation runs claude agents" {
    run grep -qxF "abbr -a a 'claude agents'" "$dotfiles_root/work/.config/fish/conf.d/90-work.fish"
    assert_success
    run grep -qxF "abbr -a ag 'claude-grid agents'" "$dotfiles_root/work/.config/fish/conf.d/90-work.fish"
    assert_success
}

# The terminal URL is a personal-machine route; the work Mac has no remote
# terminal at all.
@test "the terminal URL is the tailnet on personal machines" {
    run grep -qxF 'export ZELLIJ_REMOTE_URL=https://terminal.stonecat-jazz.ts.net/smortress' \
        "$dotfiles_root/personal/.config/shell/env.d/20-personal.sh"
    assert_success
    run grep -q ZELLIJ_REMOTE_URL "$dotfiles_root/work/.config/shell/env.d/30-work.sh"
    assert_failure
}

# sudo's touch factor is a signature from the client's agent, so the agent has to
# travel with the session (design #767). Scoped to the smortress host and never a
# global default: the forwarded socket is a signature oracle that any process
# running as the login user on the far end can drive.
@test "ForwardAgent is scoped to the smortress route" {
    run sh -c "[ \"\$(grep -cx '    ForwardAgent yes' '$dotfiles_root/personal/.ssh/smortress.conf')\" = 1 ] \
     && [ ! -e '$dotfiles_root/work/.ssh/config' ]"
    assert_success
}

# `ssh -A` forwards the IdentityAgent socket, not SSH_AUTH_SOCK, so a global
# IdentityAgent (1Password's) silently ships an agent with no sk credentials:
# pam_rssh sees no usable key and sudo asks for the password. The route has to
# name the dedicated agent that holds the sudo handles.
@test "smortress forwards the sudo agent, not 1Password's" {
    run grep -qxF '    IdentityAgent ~/.ssh/agent.sock' \
        "$dotfiles_root/personal/.ssh/smortress.conf"
    assert_success
}

# A session that joins an existing ControlMaster cannot add agent forwarding, and
# the forwarded socket is what pam_rssh authenticates against, so multiplexing
# here fails as a silent password prompt.
@test "smortress never multiplexes, so the agent is really forwarded" {
    run sh -c "[ \"\$(grep -cx '    ControlMaster no' '$dotfiles_root/personal/.ssh/smortress.conf')\" = 1 ]"
    assert_success
}

@test "zellij uses its built-in ansi theme with the standalone palette" {
    run grep -qxF 'theme "ansi"' "$dotfiles_root/common/.config/zellij/config.kdl.tera"
    assert_success
    # A copy under themes/ would shadow the binary's own theme.
    run test -e "$dotfiles_root/common/.config/zellij/themes"
    assert_failure
    # Built-in ansi carries no terminal_colors, so the window needs this table.
    run grep -qF 'black "{{ vars.base00 }}"' "$dotfiles_root/common/.config/zellij/config.kdl.tera"
    assert_success
    run grep -qF 'bright_white "{{ vars.base06 }}"' "$dotfiles_root/common/.config/zellij/config.kdl.tera"
    assert_success
}

# zellij resurrecting a stale tab would leave panes whose owner is gone.
@test "zellij does not serialize sessions" {
    run grep -qxF 'session_serialization false' "$dotfiles_root/common/.config/zellij/config.kdl.tera"
    assert_success
}

# A bare `zellij` has to land in the one session the launchers use.
@test "the zellij session is main" {
    run grep -qxF 'session_name "main"' \
        "$dotfiles_root/common/.config/zellij/config.kdl.tera"
    assert_success
    # A bare zellij must attach the existing session, not fail on the name.
    run grep -qxF 'attach_to_session true' \
        "$dotfiles_root/common/.config/zellij/config.kdl.tera"
    assert_success
}

# AeroSpace reads its config only at start or on reload-config, so a deployed
# change would wait for the next login without this.
@test "an apply reloads AeroSpace where it is installed" {
    run grep -qxF 'if command -v aerospace >/dev/null 2>&1; then aerospace reload-config || printf '"'"'aerospace reload-config failed\n'"'"' >&2; fi' \
        "$dotfiles_root/global/conf.d/bootstrap.toml"
    assert_success
}
