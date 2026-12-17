#!/usr/bin/env bats
# Applies each environment into a throwaway HOME; no real $HOME is touched and
# no network is used.
load helpers

mise_bin=${MISE_BIN:-$(command -v mise || true)}
git_bin=$(command -v git)
os=$(uname -s)

# A mise shim whose version is unset is on PATH but fails at exec. Treating it
# as installed turns one environment gap into a pile of misleading failures.
usable_shell() { # usable_shell <shell>: print its path when it runs
    local bin
    bin=$(command -v "$1" 2>/dev/null) || return 1
    "$bin" -c ':' >/dev/null 2>&1 || return 1
    printf '%s\n' "$bin"
}

# The zsh each platform logs in with: macOS's own /bin/zsh reads /etc/zprofile
# (path_helper), which a Nix- or Homebrew-built zsh on PATH does not.
if [ "$os" = Darwin ] && [ -x /bin/zsh ]; then
    zsh_bin=/bin/zsh
else
    zsh_bin=$(usable_shell zsh || true)
fi

links_into_repo() { [ -L "$1" ] && case $(readlink -- "$1") in "$checkouts"/*) true ;; *) false ;; esac }

# run_mise <home> <env> <args...>: mise with a clean environment, run from the
# home and reaching the checkout only through ~/.config/mise as a machine does,
# so no user config leaks into the case and no project config is needed. The
# output is appended to $mise_log -- the fixture log inside setup_file, the
# test's own file everywhere else -- and the subshell keeps mise's status past tee.
run_mise() {
    local home=$1 env=$2 log=${mise_log:-$BATS_TEST_TMPDIR/mise.log}
    shift 2
    link_checkout "$home" "$checkout"
    (
        set -o pipefail
        env -i HOME="$home" PATH=/usr/bin:/bin:/usr/sbin:/sbin TERM=dumb \
            SDLC_CHECKOUT="${SDLC_CHECKOUT:-}" \
            MISE_ENV="$env" MISE_YES=1 "$mise_bin" -C "$home" "$@" 2>&1 | tee -a "$log"
    )
}

# run_mise_unsaved <home> <args...>: mise with neither MISE_ENV nor a saved set
# or group list in the checkout. DOTFILES_ENVS keeps the inference off the host's
# display and Flatpak. MISE_AUTO_ENV=false models a mise without the platform
# environments, so the case still tests the missing selection and not the layer
# the checkout's miserc.toml adds under it.
run_mise_unsaved() {
    local home=$1
    shift
    link_checkout "$home" "$checkout"
    env -i HOME="$home" PATH=/usr/bin:/bin:/usr/sbin:/sbin TERM=dumb \
        SDLC_CHECKOUT="${SDLC_CHECKOUT:-}" \
        DOTFILES_ENVS=personal MISE_AUTO_ENV=false MISE_YES=1 "$mise_bin" -C "$home" "$@"
}

# own_checkout [<envs>]: this test's own copy of the checkout. A saved machine set
# and its groups land in the copy's global/, so a test that saves or reads one
# must not share the file's copy: tests run in parallel.
own_checkout() {
    mkdir -p "$BATS_TEST_TMPDIR/checkout"
    checkout=$(cd -P "$BATS_TEST_TMPDIR/checkout" && pwd -P)
    checkout_copy "$checkout" "$@"
}

# use_home <fixture>: a private copy of a prepared HOME. The links into the
# checkout are absolute, so a copy stays valid; mise's dotfile state is dropped
# because it names the fixture's own paths, and a test that pruned or unapplied
# through it would delete the shared fixture's links.
use_home() {
    h=$BATS_TEST_TMPDIR/home
    cp -a "$BATS_FILE_TMPDIR/$1" "$h"
    rm -rf "$h/.local/state/mise/dotfiles"
}

in_h() { env -i HOME="$h" PATH=/usr/bin:/bin "$@"; }
# What git resolves per checkout is the contract, not the file text.
gitcfg() { in_h git -C "$1" config --get "$2"; }
url_of() { in_h git -C "$1" ls-remote --get-url origin; }
mkrepo() { mkdir -p "$1" && git init -q "$1" && { [ -z "${2:-}" ] || git -C "$1" remote add origin "$2"; }; }
proxy_of() { in_h ssh -F "$h/.ssh/config" -G "$1" 2>/dev/null | sed -n 's/^proxycommand //p'; }
hostname_of() { in_h ssh -F "$h/.ssh/config" -G "$1" 2>/dev/null | sed -n 's/^hostname //p'; }
current_tools() {
    (cd / && in_h MISE_ENV="$1" "$mise_bin" ls --current 2>/dev/null | awk '{print $1}')
}

# mise reports an entry whose source is missing, or one it cannot apply, as a
# warning and exits 0.
assert_no_mise_warnings() {
    run grep -E 'matched no files|ignoring entry' "$BATS_TEST_TMPDIR/mise.log"
    assert_failure
}

# build_fixture <fixture> <env>: applies once into $BATS_FILE_TMPDIR/<fixture>
# from a checkout that saved that set, and records the status the "apply exits 0"
# tests assert. Applying each environment is the bulk of this suite's runtime, so
# the four that many tests read are built here instead of per test.
build_fixture() {
    local status=0
    checkout=$checkouts/$1
    checkout_copy "$checkout" "${2:-base}"
    # ssh refuses a group-writable config include, and the checkout's mode is
    # whatever git and the umask left plus whatever a bootstrap touched: the
    # fixture is its own checkout, so give it the mode a machine's bootstrap
    # guarantees (scripts/bootstrap-task.sh) instead of the live tree's.
    chmod 600 "$checkout/personal/.ssh/config" "$checkout/personal/.ssh/smortress.conf"
    mkdir -p "$BATS_FILE_TMPDIR/$1"
    run_mise "$BATS_FILE_TMPDIR/$1" "$2" dot apply >/dev/null || status=$?
    # The skills live with the sdlc checkout, not this tree; link them for the
    # fixture. The post-dotfiles hook does the same on a full bootstrap.
    env -i HOME="$BATS_FILE_TMPDIR/$1" PATH=/usr/bin:/bin \
        SDLC_CHECKOUT="$SDLC_CHECKOUT" MISE_ENV="$2" \
        sh "$checkout/scripts/link-sdlc-skills.sh" || status=$?
    printf '%s\n' "$status" >"$BATS_FILE_TMPDIR/$1.status"
}

apply_status() { cat "$BATS_FILE_TMPDIR/$1.status"; }

setup_file() {
    [ -n "$mise_bin" ] || skip "mise not installed"
    # The tree as a machine's checkout, one per fixture because each saves its
    # own groups; the applies read them through the link. The base copy is what
    # the other tests apply from, and nothing writes to it.
    mkdir -p "$BATS_FILE_TMPDIR/checkouts"
    checkouts=$(cd -P "$BATS_FILE_TMPDIR/checkouts" && pwd -P)
    # The sdlc CLI and skills live in smores56/ai-sdlc; this is the checkout the
    # launcher and the skills linker point at in the fixtures.
    sdlc_checkout=$BATS_FILE_TMPDIR/ai-sdlc
    mkdir -p "$sdlc_checkout/skills/sdlc"
    printf '%s\n' '---' 'name: sdlc' '---' >"$sdlc_checkout/skills/sdlc/SKILL.md"
    printf '%s\n' 'import sys' 'print("ok")' >"$sdlc_checkout/sdlc_commands.py"
    SDLC_CHECKOUT=$sdlc_checkout
    checkout=$checkouts/base
    checkout_copy "$checkout" base
    export checkouts checkout sdlc_checkout SDLC_CHECKOUT
    # A plain assignment on purpose: these fixture applies log here, while a
    # test's own applies fall back to its own log.
    mise_log=$BATS_FILE_TMPDIR/mise.log
    : >"$mise_log"

    # Claude's own settings arrive first: base must leave them alone.
    h=$BATS_FILE_TMPDIR/base-home
    mkdir -p "$h/.claude"
    printf '{\n  "theme": "dark",\n  "autoMemoryEnabled": false\n}\n' >"$h/.claude/settings.json"
    build_fixture base-home ""
    checkout=$checkouts/base

    h=$BATS_FILE_TMPDIR/personal-home
    build_fixture personal-home personal

    # Each desktop OS has its own profile; the checks below branch on the OS.
    if [ "$(uname -s)" = Darwin ]; then
        build_fixture desktop-home desktop-macos
    else
        build_fixture desktop-home desktop-linux
    fi

    # The employer's rc file exists before the work apply, which must leave it
    # alone. The work identity applies the same environments to the same kind of
    # home, so one fixture serves both.
    h=$BATS_FILE_TMPDIR/work-home
    mkdir -p "$h/.claude"
    printf 'export EMPLOYER_RC_TEST=1\n' >"$h/.zshrc"
    # Claude's own settings arrive first, so the merge has something to keep.
    printf '{\n  "theme": "dark",\n  "autoMemoryEnabled": false\n}\n' >"$h/.claude/settings.json"
    build_fixture work-home desktop-macos,work
    checkout=$checkouts/base
}

# --- base environment --------------------------------------------------------

# The apply is the base-home fixture; this reads it. The list covers every entry
# shape in mise.toml: a file, a symlink-each tree, a target outside ~/.config. A
# symlink-each entry exits 0 when only part of its source matched, so a missing
# or renamed file inside one of those trees links less silently -- asserting a
# few members of every tree is what catches it. The log check only catches an
# entry whose whole source went missing: those warn and still exit 0.
@test "the base apply links the checkout, leaves Claude's settings alone, and serves gh over https" {
    use_home base-home
    run python3 -c 'import json,sys; print(json.load(open(sys.argv[1])))' "$h/.claude/settings.json"
    assert_output "{'theme': 'dark', 'autoMemoryEnabled': False}"
    for target in .zshenv .config/shell/env.sh .config/fish/conf.d/90-config.fish \
        .config/fish/conf.d/20-abbreviations.fish .config/helix/config.toml \
        .config/helix/languages.toml \
        .config/yazi/yazi.toml \
        .config/gh/config.yml; do
        run links_into_repo "$h/$target"
        assert_success
    done
    run test -f "$h/.agents/skills/sdlc/SKILL.md"
    assert_success
    if [ "$os" = Darwin ]; then
        run links_into_repo "$h/Library/Application Support/lazygit/config.yml"
        assert_success
        run test -e "$h/.config/sops/sops.yaml"
        assert_failure
    else
        run links_into_repo "$h/.config/lazygit/config.yml"
        assert_success
        # The hourly fetch is a bootstrap unit now, not a linked file.
        run test -e "$h/.config/systemd/user/git-fetch.timer"
        assert_failure
    fi
    # zellij's config is rendered so one environment can size the window's
    # font; without that var the terminal block keeps zellij's own size.
    run sh -c "awk '/^terminal \\{/,/^\\}/' '$h/.config/zellij/config.kdl' | grep -q font_size"
    assert_failure
    run grep -qx 'default_shell "fish"' "$h/.config/zellij/config.kdl"
    assert_success
    # default_cwd is the applying machine's home: an absolute path rendered
    # from env.HOME, because zellij does not expand ~.
    run grep -qx "default_cwd \"$BATS_FILE_TMPDIR/base-home\"" "$h/.config/zellij/config.kdl"
    assert_success
    run grep -qx 'git_protocol: https' "$h/.config/gh/config.yml"
    assert_success
    run grep -E 'matched no files|ignoring entry' "$BATS_FILE_TMPDIR/mise.log"
    assert_failure
}

@test "Claude Code reaches only the work machine, with its rules and every skill" {
    for home in base-home personal-home; do
        use_home "$home"
        for target in .claude/CLAUDE.md .claude/work.md .claude/agents .claude/commands .claude/skills \
            .claude/ccline .local/bin/claude-grid .config/claude-grid; do
            run test -e "$h/$target"
            assert_failure
        done
        rm -rf "$h"
    done
    use_home work-home
    run grep -qx '@~/.claude/work.md' "$h/.claude/CLAUDE.md"
    assert_success
    for target in .claude/CLAUDE.md .claude/commands/standup.md .claude/ccline/config.toml; do
        run links_into_repo "$h/$target"
        assert_success
    done
    # ccline's palette renders from the scheme like the terminal's; with none
    # saved yet it carries no colors.
    run grep -q 'crit' "$h/.claude/ccline/palettes/active.toml"
    assert_failure
    for skill in "$sdlc_checkout"/skills/*/; do
        name=$(basename "$skill")
        run test -f "$h/.claude/skills/$name/SKILL.md"
        assert_success
    done
}

# A first bootstrap renders before the schemes are cloned: no scheme is saved,
# so every themed file renders its app's own look until the final hook sets one.
@test "with no scheme saved the base apply leaves the themed files unthemed" {
    use_home base-home
    run grep -q 'palette' "$h/.config/ghostty/theme"
    assert_failure
    run sh -c "awk '/^terminal \\{/,/^\\}/' '$h/.config/zellij/config.kdl' | grep -q 'theme {'"
    assert_failure
    for editor in helix mitos; do
        run grep -qx 'inherits = "base16_default_dark"' "$h/.config/$editor/themes/active.toml"
        assert_success
        run grep -qx 'theme = "active"' "$h/.config/$editor/config.toml"
        assert_success
    done
    run python3 -c 'import json,sys; t=json.load(open(sys.argv[1])); print(t["base"], len(t["overrides"]))' \
        "$h/.claude/themes/active.json"
    assert_output 'dark 0'
    run grep -q 'plus-style' "$h/.config/git/delta.inc"
    assert_failure
}

@test "a saved scheme renders into every themed file" {
    use_home work-home
    mkdir -p "$h/.local/state/theme"
    {
        printf 'editor: tokyonight\nname: "Tokyo Night Dark"\nslug: "tokyo-night-dark"\nvariant: "dark"\n'
        for slot in 00 01 02 03 04 05 06 07 08 09 0A 0B 0C 0D 0E 0F; do
            printf 'base%s: "#0000%s"\n' "$slot" "$slot"
        done
        printf 'diff_add: "#00aa00"\ndiff_add_emph: "#00bb00"\n'
        printf 'diff_del: "#aa0000"\ndiff_del_emph: "#bb0000"\n'
    } >"$h/.local/state/theme/scheme.yaml"
    run run_mise "$h" desktop-macos,work dot apply
    assert_success
    run grep -qxF 'palette = 1=#000008' "$h/.config/ghostty/theme"
    assert_success
    run grep -qF 'red "#000008"' "$h/.config/zellij/config.kdl"
    assert_success
    for editor in helix mitos; do
        run grep -qx 'inherits = "tokyonight"' "$h/.config/$editor/themes/active.toml"
        assert_success
    done
    run python3 -c 'import json,sys; o=json.load(open(sys.argv[1]))["overrides"]; print(o["error"], o["diffAdded"])' \
        "$h/.claude/themes/active.json"
    assert_output '#000008 #00aa00'
    run grep -qxF '    plus-style = syntax "#00aa00"' "$h/.config/git/delta.inc"
    assert_success
    run grep -qxF 'crit = "#000008"' "$h/.claude/ccline/palettes/active.toml"
    assert_success
}

@test "base leaves the files other environments own alone" {
    use_home base-home
    for target in .ssh/config .config/git/work.inc \
        .claude/work.md .config/aerospace/aerospace.toml .local/bin/wallpapers \
        .config/systemd/user/wallpapers.timer .local/bin/zellij-remote \
        .config/shell/env.d/10-ssh-agent.sh; do
        run test -e "$h/$target"
        assert_failure
    done
}

@test "zsh puts the repo's paths first, login or not" {
    [ -n "$zsh_bin" ] || skip "zsh not installed"
    use_home base-home
    run --separate-stderr in_h "$zsh_bin" -c 'print -rl -- $path'
    assert_equal "${lines[0]}" "$h/.local/bin"
    assert_equal "${lines[1]}" "$h/.local/share/mise/shims"
    run grep -qx /usr/bin <<<"$output"
    assert_success
    run --separate-stderr in_h "$zsh_bin" -lc 'print -rl -- $path'
    assert_equal "${lines[0]}" "$h/.local/bin"
    assert_equal "${lines[1]}" "$h/.local/share/mise/shims"
    # The login zsh reaches the env through the block mise owns in ~/.zprofile.
    run grep -q 'shell/env.sh' "$h/.zprofile"
    assert_success
}

# Bash is on every machine and zsh is not, so the bash half of the env has to
# hold with no zsh anywhere.
@test "bash reads the shared env in both login modes" {
    use_home base-home
    run --separate-stderr in_h TERM=dumb bash -lc 'printf %s "${PATH%%:*}:$PAGER"'
    assert_output "$h/.local/bin:bat"
    run --separate-stderr in_h TERM=dumb bash -ic 'printf %s "${PATH%%:*}:$PAGER"'
    assert_output "$h/.local/bin:bat"
}

# Sourcing the shared file again (a login after ~/.zshenv, a nested shell)
# moves its entries to the front instead of adding them twice.
# The middle PATH is what macOS path_helper leaves: system paths moved first.
@test "re-sourcing the env keeps one copy of each entry, in order" {
    use_home base-home
    run in_h sh -c \
        '. "$HOME/.config/shell/env.sh"; PATH=/usr/bin:/bin:$HOME/.local/share/mise/shims:$HOME/.local/bin; . "$HOME/.config/shell/env.sh"; printf %s "$PATH"'
    assert_output "$h/.local/bin:$h/.local/share/mise/shims:/usr/bin:/bin"
}

# The opencode installer keeps its binary in ~/.opencode/bin and touches no rc
# file; it queues behind the wrappers and mise shims.
@test "opencode's installer directory joins PATH when it exists" {
    use_home base-home
    run in_h sh -c '. "$HOME/.config/shell/env.sh"; printf %s "$PATH"'
    assert_output "$h/.local/bin:$h/.local/share/mise/shims:/usr/bin:/bin"
    refute_output --partial "$h/.opencode/bin"
    mkdir -p "$h/.opencode/bin"
    run in_h sh -c '. "$HOME/.config/shell/env.sh"; printf %s "$PATH"'
    assert_output "$h/.local/bin:$h/.local/share/mise/shims:$h/.opencode/bin:/usr/bin:/bin"
}

@test "every shell exports GH_TOKEN, the pager and its own ZDOTDIR" {
    [ -n "$zsh_bin" ] || skip "zsh not installed"
    use_home base-home
    run in_h "$zsh_bin" -c 'print -r -- ${GH_TOKEN-unset}'
    assert_output "unset"
    printf 'tok-test\n' >"$h/.config/gh/token"
    run in_h "$zsh_bin" -c 'print -r -- $GH_TOKEN'
    assert_output "tok-test"
    # The last line of a file without a trailing newline is still a token.
    printf 'tok-nonl' >"$h/.config/gh/token"
    run in_h "$zsh_bin" -c 'print -r -- ${GH_TOKEN-unset}'
    assert_output "tok-nonl"
    run in_h "$zsh_bin" -c 'print -r -- $PAGER:$BAT_THEME'
    assert_output "bat:ansi"
    run in_h "$zsh_bin" -c 'print -r -- $MANPAGER'
    assert_output "sh -c 'col -bx | bat -l man -p'"
    run --separate-stderr in_h "$zsh_bin" -c 'print -r -- ${ZDOTDIR-unset}'
    assert_output "unset"
    run in_h ZDOTDIR=/old sh -c '. "$HOME/.config/shell/env.sh"; printf %s "${ZDOTDIR-unset}"'
    assert_output "unset"
}

@test "the shells still run while env.sh is not linked yet" {
    [ -n "$zsh_bin" ] || skip "zsh not installed"
    use_home base-home
    mv "$h/.config/shell/env.sh" "$h/env.sh.away"
    run --separate-stderr in_h "$zsh_bin" -c 'print ok'
    assert_output "ok"
    run --separate-stderr in_h "$zsh_bin" -lc 'print ok'
    assert_output "ok"
    run --separate-stderr in_h bash -lc 'echo ok'
    assert_output "ok"
}

@test "the SDLC paths are exported only where the checkouts are" {
    use_home base-home
    run in_h sh -c '. "$HOME/.config/shell/env.sh"; printf %s "${SDLC_CHECKOUT-unset}:${AI_SDLC_STATE-unset}"'
    assert_output "unset:unset"
    mkdir -p "$h/Repos/github.com/smores56/ai-sdlc" "$h/Repos/github.com/smores56/ai-sdlc-state"
    run in_h sh -c '. "$HOME/.config/shell/env.sh"; printf %s "$SDLC_CHECKOUT:$AI_SDLC_STATE"'
    assert_output "$h/Repos/github.com/smores56/ai-sdlc:$h/Repos/github.com/smores56/ai-sdlc-state"
}

@test "an existing ~/.zprofile survives the apply, and unapply removes the links" {
    h=$BATS_TEST_TMPDIR/home
    mkdir -p "$h"
    printf 'export PATH="$PATH:$HOME/.docker/bin"\n' >"$h/.zprofile"
    run run_mise "$h" "" dot apply
    assert_success
    run grep -qF '.docker/bin' "$h/.zprofile"
    assert_success
    run grep -q 'shell/env.sh' "$h/.zprofile"
    assert_success
    assert_no_mise_warnings
    run run_mise "$h" "" dot unapply
    assert_success
    run test -L "$h/.config/helix/config.toml"
    assert_failure
    # Unapply takes back the block it added and nothing else: the user's line stays.
    run grep -q 'shell/env.sh' "$h/.zprofile"
    assert_failure
    run grep -qF '.docker/bin' "$h/.zprofile"
    assert_success
    assert_no_mise_warnings
}

@test "a real file in the way is kept" {
    h=$BATS_TEST_TMPDIR/home
    mkdir -p "$h/.config/helix"
    printf 'mine\n' >"$h/.config/helix/config.toml"
    # mise reports the conflict and exits non-zero; the file is the contract.
    run run_mise "$h" "" dot apply
    run grep -qx mine "$h/.config/helix/config.toml"
    assert_success
    run test -L "$h/.config/helix/config.toml"
    assert_failure
}

# --- personal environment ----------------------------------------------------

@test "personal links the checkout, renders the includes, and applies without SSH keys" {
    assert_equal "$(apply_status personal-home)" 0
    use_home personal-home
    run links_into_repo "$h/.config/git/config"
    assert_success
    run links_into_repo "$h/.ssh/config"
    assert_success
    run links_into_repo "$h/.ssh/smortress.conf"
    assert_success
    # A fresh home has no ~/.ssh; the personal links create it, and the
    # permissions entry must run after that to leave it owner-only.
    assert_equal "$(mode_of "$h/.ssh")" 700
    # The terminal URL is per-environment, so personal's link has to land.
    run links_into_repo "$h/.config/shell/env.d/20-personal.sh"
    assert_success
    # personal is an overlay: the base links stay.
    run links_into_repo "$h/.config/helix/config.toml"
    assert_success
    run test -f "$h/.config/git/machine.inc"
    assert_success
    # The work identity comes from the rendered include: the fixture home holds
    # no SSH key, which the apply must not need.
    run grep -q 'email = "smohr@blitzy.com"' "$h/.config/git/work.inc"
    assert_success
    # The fish identity is a rendered template too, and no other test reads it:
    # the path the repo root var feeds has to have interpolated.
    run grep -qF 'for d in ~/Repos/*/*/*/' "$h/.config/fish/conf.d/85-personal.fish"
    assert_success
    run links_into_repo "$h/.local/bin/sops-age-key"
    assert_success
    run links_into_repo "$h/.local/bin/zellij-remote"
    assert_success
}

# The route is one file under home/, included by both ssh configs: the tailnet is
# the only route, so ssh's own transport carries it and nothing proxies.
@test "the smortress route needs no proxy" {
    use_home personal-home
    assert_equal "$(proxy_of smortress)" ""
    assert_equal "$(hostname_of smortress)" smortress
    assert_equal "$(proxy_of ssh.sammohr.dev)" ""
}

@test "the identity picks per checkout: personal local, work pr, https remotes" {
    use_home personal-home
    mkrepo "$h/scratch"
    assert_equal "$(gitcfg "$h/scratch" user.name)" "Sam Mohr"
    assert_equal "$(gitcfg "$h/scratch" user.email)" sam@sammohr.dev
    assert_equal "$(gitcfg "$h/scratch" smores.flow)" local
    # d's pull carries only --ff-only; the dirty-tree stash is config.
    assert_equal "$(gitcfg "$h/scratch" rebase.autostash)" true
    # The clone helper is the fish gc function; the git alias is gone.
    run test -z "$(gitcfg "$h/scratch" alias.get)"
    assert_success
    assert_equal "$(gitcfg "$h/scratch" smores.reposRoot)" "~/Repos"
    assert_equal "$(gitcfg "$h/scratch" smores.reposDepth)" 3
    run test -z "$(gitcfg "$h/scratch" commit.gpgsign)"
    assert_success
    mkrepo "$h/wip/elsewhere" git@github.com:blitzy-ai/service.git
    mkrepo "$h/Blitzy/flat"
    mkrepo "$h/wip/https-work" https://github.com/blitzy-ai/other.git
    # A remote-less clone under the root picks its org from the path: git
    # expands the rendered ~ in the gitdir pattern.
    mkrepo "$h/Repos/github.com/blitzy-ai/svc"
    assert_equal "$(gitcfg "$h/Repos/github.com/blitzy-ai/svc" user.email)" smohr@blitzy.com
    assert_equal "$(gitcfg "$h/wip/elsewhere" user.email)" smohr@blitzy.com
    assert_equal "$(gitcfg "$h/wip/elsewhere" smores.flow)" pr
    assert_equal "$(gitcfg "$h/Blitzy/flat" user.email)" smohr@blitzy.com
    assert_equal "$(gitcfg "$h/wip/https-work" user.email)" smohr@blitzy.com
    run test -z "$(gitcfg "$h/wip/elsewhere" commit.gpgsign)"
    assert_success
    # Both remote shapes reach the wire over https, whatever the identity.
    mkrepo "$h/wip/old-personal" ssh://git@github.com/smores56/old.git
    assert_equal "$(url_of "$h/wip/elsewhere")" https://github.com/blitzy-ai/service.git
    assert_equal "$(url_of "$h/wip/old-personal")" https://github.com/smores56/old.git
}

# --- desktop environment -----------------------------------------------------

# The desktop and work applies are fixtures: applying them costs more than every
# other environment together, so each runs once and its status is the contract.
@test "the desktop and work applies exit 0, and desktop stays out of personal" {
    assert_equal "$(apply_status desktop-home)" 0
    use_home desktop-home
    run test -e "$h/.ssh/config"
    assert_failure
    # The work Mac applies desktop-macos plus work/.
    assert_equal "$(apply_status work-home)" 0
}

# The emoji fallback is a download, not a dotfile: the bootstrap task owns it.
@test "desktop links what the platform uses" {
    use_home desktop-home
    if [ "$os" = Darwin ]; then
        # AeroSpace is the desktop-macos profile's window manager.
        run test -f "$h/.config/aerospace/aerospace.toml"
        assert_success
        run test -f "$h/.config/zellij/config.kdl"
        assert_success
        run test -e "$h/.local/bin/wallpapers"
        assert_failure
        run test -e "$h/.config/systemd"
        assert_failure
    else
        run links_into_repo "$h/.local/bin/wallpapers"
        assert_success
        run test -f "$h/.local/share/applications/dev.zellij.Zellij.desktop"
        assert_success
        # Rendered, not a raw template: both launchers name the session.
        run grep -q '^Exec=zellij-terminal ' \
            "$h/.local/share/applications/dev.zellij.Zellij.desktop"
        assert_success
        run grep -qF '{{' "$h/.local/share/applications/dev.zellij.Zellij.desktop"
        assert_failure
        run grep -q 'spawn zellij-terminal ' "$h/.config/umbriel/config.toml"
        assert_success
        # The FileChooser portal preference deploys with the desktop dotfiles.
        run test -f "$h/.config/xdg-desktop-portal/portals.conf"
        assert_success
        run grep -qx 'org.freedesktop.impl.portal.FileChooser=luciole;gtk' \
            "$h/.config/xdg-desktop-portal/portals.conf"
        assert_success
        # The Fastmail desktop override deploys beside the Flatpak's exported entry.
        run grep -qx 'Exec=/usr/bin/flatpak run --file-forwarding com.fastmail.Fastmail @@u %U @@' \
            "$h/.local/share/applications/com.fastmail.Fastmail.desktop"
        assert_success
        run test -f "$h/.config/mimeapps.list"
        assert_success
        # The desktop units are bootstrap declarations now, not linked files.
        for unit in ssh-agent.service wallpapers.timer yubikey-touch-detector.service; do
            run test -e "$h/.config/systemd/user/$unit"
            assert_failure
        done
        run python3 -c 'import sys,tomllib; d=tomllib.load(open(sys.argv[1],"rb")); u=d["bootstrap"]["linux"]["systemd"]["units"]; a=u["ssh-agent"]; assert "-a %h/.ssh/agent.sock" in a["exec_start"], a; assert any("rm -f %h/.ssh/agent.sock" in x for x in a["exec_start_pre"]), a; assert a["exec_start_post"][0].endswith("scripts/add-sudo-credential.sh"), a; assert a["environment"]["SUDO_CREDENTIAL_WAIT"] == "100", a; w=u["wallpapers"]; assert w["start"] is False and w["wanted_by"] == [], w; y=u["yubikey-touch-detector"]; assert y["start"] is False, y; t=u["wallpapers-timer"]; assert t["on_unit_inactive_sec"] == "3h" and t["unit"] == "wallpapers", t; assert "OnStartupSec=2min" in d["bootstrap"]["files"]["~/.config/systemd/user/dev.mise.wallpapers-timer.timer.d/startup.conf"]["content"]; assert "--notify" in u["yubikey-touch-detector"]["exec_start"]' "$dotfiles_root/global/mise.desktop-linux.toml"
        assert_success
        run grep -q 'SSH_AUTH_SOCK' "$h/.config/shell/env.d/10-ssh-agent.sh"
        assert_success
        run links_into_repo "$h/.config/fish/conf.d/80-linux.fish"
        assert_success
        run test -e "$h/.config/aerospace/aerospace.toml"
        assert_failure
    fi
}

# --- install-mise ------------------------------------------------------------

# A fresh root account has no ~/.local/bin on PATH, yet the bootstrap task's
# dependencies call `mise` by name, so install-mise must export it first.
@test "install-mise exports the checkout's bin for the bootstrap" {
    h=$BATS_TEST_TMPDIR/home
    local fake=$BATS_TEST_TMPDIR/fake-bin
    local log=$BATS_TEST_TMPDIR/install-mise.log
    local tree=$BATS_TEST_TMPDIR/tree
    checkout_copy "$tree"
    mkdir -p "$h/.local/bin" "$fake"
    cat >"$h/.local/bin/mise" <<EOF
#!/bin/sh
printf 'PATH=%s\n' "\$PATH" >>"$log"
printf 'ARGS=%s\n' "\$*" >>"$log"
[ "\${1-}" = --version ] && printf 'mise stub\n'
exit 0
EOF
    chmod +x "$h/.local/bin/mise"
    printf '#!/bin/sh\nexit 0\n' >"$fake/curl"
    chmod +x "$fake/curl"
    # The copy is the checkout install-mise runs from, so the machine set it
    # saves lands in the copy and not in this tree.
    run env -i HOME="$h" PATH="$fake:/usr/bin:/bin" DOTFILES_ENVS=personal \
        DOTFILES_CHECKOUT="$tree" sh "$tree/scripts/install-mise.sh"
    assert_success
    run grep -qxF "PATH=$h/.local/bin:$fake:/usr/bin:/bin" "$log"
    assert_success
    run grep -qF 'ARGS=bootstrap --from https://github.com/smores56/homelab.git' "$log"
    assert_success
}

# The checkout is where mise's --from-dir clones it: a personal machine keeps it
# among its repositories, the work Mac under its state directory.
@test "install-mise bootstraps the checkout where this OS keeps it" {
    h=$BATS_TEST_TMPDIR/home
    local fake=$BATS_TEST_TMPDIR/fake-bin
    local log=$BATS_TEST_TMPDIR/install-mise.log
    local tree=$BATS_TEST_TMPDIR/tree
    checkout_copy "$tree"
    mkdir -p "$h/.local/bin" "$fake"
    cat >"$h/.local/bin/mise" <<EOF
#!/bin/sh
printf 'ARGS=%s\n' "\$*" >>"$log"
[ "\${1-}" = --version ] && printf 'mise stub\n'
exit 0
EOF
    chmod +x "$h/.local/bin/mise"
    printf '#!/bin/sh\nexit 0\n' >"$fake/curl"
    chmod +x "$fake/curl"
    # From a copy, so the checkout this OS keeps is only named, never touched.
    run env -i HOME="$h" PATH="$fake:/usr/bin:/bin" DOTFILES_ENVS=personal \
        sh "$tree/scripts/install-mise.sh"
    assert_success
    want=$h/Repos/github.com/smores56/homelab
    run grep -qF -- "--from-dir $want --config-dir user/global" "$log"
    assert_success
}

# A checkout reached through a link is keyed by mise and prune-dotfile-state by
# its physical path, so the installer must resolve it too.
@test "install-mise names a checkout behind a linked root by its physical path" {
    h=$BATS_TEST_TMPDIR/home
    local fake=$BATS_TEST_TMPDIR/fake-bin
    local log=$BATS_TEST_TMPDIR/install-mise.log
    local tree=$BATS_TEST_TMPDIR/tree
    local pool=$BATS_TEST_TMPDIR/pool
    checkout_copy "$tree"
    mkdir -p "$h/.local/bin" "$fake" "$pool/github.com/smores56/homelab"
    ln -s "$pool" "$h/Repos"
    cat >"$h/.local/bin/mise" <<EOF
#!/bin/sh
printf 'ARGS=%s\n' "\$*" >>"$log"
[ "\${1-}" = --version ] && printf 'mise stub\n'
exit 0
EOF
    chmod +x "$h/.local/bin/mise"
    printf '#!/bin/sh\nexit 0\n' >"$fake/curl"
    chmod +x "$fake/curl"
    run env -i HOME="$h" PATH="$fake:/usr/bin:/bin" DOTFILES_ENVS=personal \
        sh "$tree/scripts/install-mise.sh"
    assert_success
    want=$(cd "$pool" && pwd -P)/github.com/smores56/homelab
    run grep -qF -- "--from-dir $want --config-dir user/global" "$log"
    assert_success
}

# Linking the config dir makes mise load the dotfiles config, and with no group
# list it refuses the personal and work groups' shared machine.inc, so the list
# has to be saved before the pass that links.
@test "install-mise saves the group list before mise links the config" {
    h=$BATS_TEST_TMPDIR/home
    local fake=$BATS_TEST_TMPDIR/fake-bin
    local log=$BATS_TEST_TMPDIR/install-mise.log
    local tree=$BATS_TEST_TMPDIR/tree
    checkout_copy "$tree"
    rm -f "$tree/global/config.local.toml" "$tree/global/miserc.local.toml"
    mkdir -p "$h/.local/bin" "$fake"
    cat >"$h/.local/bin/mise" <<EOF
#!/bin/sh
printf 'ARGS=%s\n' "\$*" >>"$log"
case \${1-} in
    --version) printf 'mise stub\n' ;;
    bootstrap)
        case \$* in
            *--config-dir*)
                if [ -e "$tree/global/config.local.toml" ]; then
                    printf 'SELECTION=yes\n' >>"$log"
                else
                    printf 'SELECTION=no\n' >>"$log"
                fi
                ;;
        esac
        ;;
esac
exit 0
EOF
    chmod +x "$h/.local/bin/mise"
    printf '#!/bin/sh\nexit 0\n' >"$fake/curl"
    chmod +x "$fake/curl"
    run env -i HOME="$h" PATH="$fake:/usr/bin:/bin" DOTFILES_ENVS=personal \
        DOTFILES_CHECKOUT="$tree" sh "$tree/scripts/install-mise.sh"
    assert_success
    run grep -qxF 'SELECTION=yes' "$log"
    assert_success
    # Only the second pass links, so only it names the config dir.
    run grep -c -- '--config-dir' "$log"
    assert_output 1
}

# A machine an earlier order left linked but unselected cannot run mise at all,
# so the installer writes the list before the first pass, not just before the
# second.
@test "install-mise repairs a linked checkout with no group list" {
    h=$BATS_TEST_TMPDIR/home
    local fake=$BATS_TEST_TMPDIR/fake-bin
    local log=$BATS_TEST_TMPDIR/install-mise.log
    local tree=$BATS_TEST_TMPDIR/tree
    checkout_copy "$tree"
    rm -f "$tree/global/config.local.toml" "$tree/global/miserc.local.toml"
    mkdir -p "$h/.local/bin" "$fake"
    link_checkout "$h" "$tree"
    cat >"$h/.local/bin/mise" <<EOF
#!/bin/sh
printf 'ARGS=%s\n' "\$*" >>"$log"
case \${1-} in
    --version) printf 'mise stub\n' ;;
    bootstrap)
        # The link makes mise load the config, so no list means no run.
        [ -e "$tree/global/config.local.toml" ] || exit 1
        ;;
esac
exit 0
EOF
    chmod +x "$h/.local/bin/mise"
    printf '#!/bin/sh\nexit 0\n' >"$fake/curl"
    chmod +x "$fake/curl"
    run env -i HOME="$h" PATH="$fake:/usr/bin:/bin" DOTFILES_ENVS=personal \
        DOTFILES_CHECKOUT="$tree" sh "$tree/scripts/install-mise.sh"
    assert_success
}

# --- work environment --------------------------------------------------------

@test "work links its own additions and no personal route" {
    use_home work-home
    # The launcher names the session, so this one is rendered, not linked.
    run grep -qF 'exec-and-forget "$HOME/.local/bin/zellij-terminal"' \
        "$h/.config/aerospace/aerospace.toml"
    assert_success
    run grep -qF '{{' "$h/.config/aerospace/aerospace.toml"
    assert_failure
    # The personal smortress, tailscale and agent wiring stays off this Mac.
    for target in .ssh/config .ssh/smortress.conf \
        Library/LaunchAgents/dev.sammohr.tailscaled.plist \
        Library/LaunchAgents/dev.sammohr.ssh-agent.plist; do
        run test -e "$h/$target"
        assert_failure
    done
    run grep -nE 'SSH_AUTH_SOCK|SSH_SK_PROVIDER|ZELLIJ_REMOTE_URL|OPENCODE_(ASSISTANT_)?REMOTE_URL' \
        "$h/.config/shell/env.d/30-work.sh" "$h/.config/fish/conf.d/90-work.fish"
    assert_failure
    run links_into_repo "$h/.config/shell/env.d/30-work.sh"
    assert_success
    run links_into_repo "$h/.config/fish/conf.d/90-work.fish"
    assert_success
    run grep -q 'This is a work host' "$h/.claude/work.md"
    assert_success
    run sh -c "awk '/^terminal \\{/,/^\\}/' '$h/.config/zellij/config.kdl' | grep -qx '    font_size 18'"
    assert_success
    # The employer's own rc file is a real file the env must not replace.
    run test -L "$h/.zshrc"
    assert_failure
}

# Docker Desktop otherwise appends this to config.fish, which dirties the
# checkout so the hourly fetch stops fast-forwarding it.
@test "work shells find Docker Desktop's user-mode CLI" {
    use_home work-home
    mkdir -p "$h/.docker/bin"
    run in_h sh -c '. "$HOME/.config/shell/env.sh"; printf %s "$PATH"'
    assert_output --partial ":$h/.docker/bin"
}

@test "work merges the repo's Claude settings and keeps Claude's own" {
    settings_key() {
        python3 -c 'import json,sys
d=json.load(open(sys.argv[1]))
for k in sys.argv[2].split("."): d=d[k]
print(json.dumps(d))' "$h/.claude/settings.json" "$1"
    }
    use_home work-home
    run settings_key permissions.deny
    assert_output --partial '"mcp__claude_ai_Slack__slack_schedule_message"'
    # A deny would hide the send tool from the hook that gates it.
    refute_output --partial '"mcp__claude_ai_Slack__slack_send_message"'
    run settings_key permissions.allow
    assert_output --partial '"mcp__claude_ai_Slack__slack_read_canvas"'
    run grep -qF 'slack-write-allowlist.sh\" || exit 2' "$h/.claude/settings.json"
    assert_success
    run settings_key attribution.commit
    assert_output '""'
    run settings_key autoMemoryEnabled
    assert_output 'true'
    run settings_key statusLine.command
    assert_output '"~/.claude/ccline/ccline"'
    run settings_key prefersReducedMotion
    assert_failure
    run settings_key theme
    assert_output '"dark"'
    run test -e "$h/.claude-merge"
    assert_failure
}

@test "work runs Claude on Grid from the shared ~/.claude with only its own settings" {
    use_home work-home
    for target in .local/bin/claude-grid .local/bin/claude-grid-bg .config/claude-grid/settings.json \
        .claude/hooks/require-grid-bg.sh .claude/hooks/slack-write-allowlist.sh; do
        run links_into_repo "$h/$target"
        assert_success
    done
    run test -f "$h/.claude/skills/claude-bg/SKILL.md"
    assert_success
    run grep -q 'require-grid-bg.sh' "$h/.claude/settings.json"
    assert_success
    # Grid cannot expand ToolSearch results, so deferred tools never load.
    run python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["env"]["ENABLE_TOOL_SEARCH"])' \
        "$h/.config/claude-grid/settings.json"
    assert_output 'false'

    bin=$BATS_TEST_TMPDIR/bin
    mkdir -p "$bin"
    printf '#!/bin/sh\nprintf "%%s\\n" "key=${ANTHROPIC_API_KEY-unset}" "$@"\n' >"$bin/claude"
    chmod +x "$bin/claude"
    run env HOME="$h" PATH="$bin:/usr/bin:/bin" ANTHROPIC_API_KEY=leak "$h/.local/bin/claude-grid-bg" hi
    assert_success
    assert_line --index 0 'key=unset'
    assert_line --index 1 '--settings'
    assert_line --index 2 "$h/.config/claude-grid/settings.json"
    assert_line --index 3 '--bg'
    assert_line --index 6 'hi'
}

@test "the work zsh sources the employer's rc and sees no Nix path" {
    [ -n "$zsh_bin" ] || skip "zsh not installed"
    use_home work-home
    run in_h "$zsh_bin" -c 'print -r -- $path[1]'
    assert_output "$h/.local/bin"
    run --separate-stderr in_h "$zsh_bin" -lc 'print -rl -- $path'
    assert_equal "${lines[0]}" "$h/.local/bin"
    run --separate-stderr in_h TERM=dumb "$zsh_bin" -ic 'print -r -- ${EMPLOYER_RC_TEST-}'
    assert_output "1"
    run grep -rqE '/nix/|nix-profile|hm-session' "$dotfiles_root/work"
    assert_failure
}

# Every environment, smoreswork included, takes gh from mise.
@test "every environment takes gh from mise" {
    h=$BATS_TEST_TMPDIR/home
    mkdir -p "$h/.config"
    ln -s "$dotfiles_root/global" "$h/.config/mise"
    run grep -qx gh <<<"$(current_tools "")"
    assert_success
    run grep -qx gh <<<"$(current_tools desktop-macos,work)"
    assert_success
}

# --- work identity: work everywhere ------------------------------------------

@test "every checkout on a work machine uses the work identity" {
    use_home work-home
    mkrepo "$h/Blitzy/svc" https://github.com/blitzy-ai/svc.git
    mkrepo "$h/scratch"
    mkrepo "$h/Blitzy/old" git@github.com:blitzy-platform/old.git
    assert_equal "$(url_of "$h/Blitzy/old")" https://github.com/blitzy-platform/old.git
    assert_equal "$(gitcfg "$h/Blitzy/svc" user.email)" smohr@blitzy.com
    assert_equal "$(gitcfg "$h/scratch" user.email)" smohr@blitzy.com
    assert_equal "$(gitcfg "$h/scratch" user.name)" "Sam Mohr"
    run test -z "$(gitcfg "$h/scratch" commit.gpgsign)"
    assert_success
    assert_equal "$(gitcfg "$h/scratch" smores.flow)" pr
    run test -z "$(gitcfg "$h/scratch" alias.get)"
    assert_success
    assert_equal "$(url_of "$h/Blitzy/svc")" https://github.com/blitzy-ai/svc.git
    # A fresh work clone must join maintenance on checkout, as on personal hosts.
    run links_into_repo "$h/.config/git/template/hooks/post-checkout"
    assert_success
    assert_equal "$(gitcfg "$h/scratch" init.templateDir)" '~/.config/git/template'
    run in_h ssh -F "$h/.ssh/config" -G github.com
    run grep -qi '^identityagent ' <<<"$output"
    assert_failure
}

# --- dotfile state from a checkout at another path ---------------------------

# A moved checkout leaves state keyed by its old source path, and prune reads
# that state: a record colliding with a live link made --prune-dotfiles delete
# the link and the next bootstrap recreate it. The pre-dotfiles hook drops the
# record before the apply, so prune never sees it. The first bootstrap is what
# leaves the live record the stale one collides with.
@test "the bootstrap drops dotfile state from another checkout path" {
    h=$BATS_TEST_TMPDIR/home
    mkdir -p "$h"
    local state=$h/.local/state/mise/dotfiles
    run run_mise "$h" "" bootstrap --only dotfiles
    assert_success
    assert_no_mise_warnings
    mkdir -p "$state"
    cat >"$state/stale.toml" <<EOF
version = 1
source = "$h/old/home/.config/gh"
target = "$h/.config/gh"

[[links]]
source = "$h/old/home/.config/gh/config.yml"
target = "$h/.config/gh/config.yml"
EOF
    run run_mise "$h" "" bootstrap --only dotfiles --prune-dotfiles
    assert_success
    assert_no_mise_warnings
    run test -e "$state/stale.toml"
    assert_failure
    run links_into_repo "$h/.config/gh/config.yml"
    assert_success
}

# mise applies every declared group when none is selected, and loads
# mise.<env>.toml only while an environment is saved or named. A bootstrap or an
# apply that has neither the set nor the group list for it deploys nothing, and
# says how to save them; the rerun then loads the lane they name.
@test "the bootstrap refuses to deploy without a saved group list" {
    h=$BATS_TEST_TMPDIR/home
    own_checkout
    mkdir -p "$h"
    # With none selected mise applies every group, and identity and work declare
    # the same files, so it stops on that conflict before writing anything.
    run run_mise_unsaved "$h" bootstrap --only dotfiles
    assert_failure
    assert_output --partial 'conflicting dotfile declarations'
    run test -e "$h/.config/helix/config.toml"
    assert_failure
    run run_mise_unsaved "$h" dot apply
    assert_failure
    run test -e "$h/.config/helix/config.toml"
    assert_failure
}

@test "a saved set deploys its groups on the next bootstrap" {
    h=$BATS_TEST_TMPDIR/home
    own_checkout
    mkdir -p "$h"
    link_checkout "$h" "$checkout"
    run env -i HOME="$h" DOTFILES_ENVS=personal PATH=/usr/bin:/bin \
        sh "$checkout/scripts/detect-envs.sh" --save
    assert_equal "$status" 3
    run run_mise_unsaved "$h" bootstrap --only dotfiles
    assert_success
    run test -x "$h/.config/git/template/hooks/post-checkout"
    assert_success
    run test -e "$h/.config/opencode/AGENTS.md"
    assert_success
}

# A list from another set deploys the wrong trees, so it is as much a refusal as
# a missing one.
@test "a group list that does not match the environments deploys nothing" {
    h=$BATS_TEST_TMPDIR/home
    own_checkout base
    mkdir -p "$h"
    run run_mise "$h" desktop-macos,work dot apply
    assert_failure
    assert_output --partial 'need [common, desktop-macos, work]'
    run test -e "$h/.config/helix/config.toml"
    assert_failure
}

# A hook runs in the directory the command was typed in, not the config root;
# the rendered path is what finds the script from a subdirectory.
@test "the pre-dotfiles hook finds its script from a subdirectory" {
    h=$BATS_TEST_TMPDIR/home
    own_checkout base
    mkdir -p "$h"
    cd "$dotfiles_root/scripts"
    run run_mise "$h" personal bootstrap --only dotfiles
    assert_failure
    assert_output --partial 'need [common, personal]'
}

# --- the bootstrap task ------------------------------------------------------
#
# Every step of it touches the machine: it drops a copy, uninstalls a tool,
# starts user units, downloads a font and loads keys into an agent. So it runs
# the way `mise bootstrap` runs it -- a scratch HOME whose ~/.local/bin holds a
# recording stub for every tool that would otherwise leave the fixture -- and the
# tests assert the state it left, not the text that produces it. The platform is
# a stub `uname`, so a Linux gate drives the Mac's steps too.

# task_home <name> <os>: a private HOME whose tools record into $calls, and whose
# platform is the fixture's.
task_home() {
    h=$BATS_TEST_TMPDIR/$1
    calls=$BATS_TEST_TMPDIR/$1.calls
    mkdir -p "$h/.local/bin" "$h/.ssh"
    : >"$calls"
    printf '#!/bin/sh\nprintf "%%s\\n" %s\n' "$2" >"$h/.local/bin/uname"
    chmod 755 "$h/.local/bin/uname"
    # One shim under every tool's name: $0 says which ran, `mise which` answers
    # with a path the Mac's wrappers can exec, and curl writes a body the digest
    # has to reject, so no download leaves the fixture.
    cat >"$h/.local/bin/record" <<EOF
#!/bin/sh
printf '%s %s\n' "\${0##*/}" "\$*" >>'$calls'
case \${0##*/} in
    mise) case \$* in *' which '*) printf '%s\n' '$h/.local/bin/resolved' ;; esac ;;
    curl) printf 'not the pin\n' >"\${5:-/dev/null}" ;;
    # A unit counts as running only when the test names it in systemd-state; by
    # default the probes fail, so the task takes the enable/start path it used to.
    systemctl) case \$* in
        *' is-enabled '*|*' is-active '*)
            for unit do :; done
            [ -f '$h/systemd-state' ] && grep -qxF "\$unit" '$h/systemd-state' && exit 0
            exit 1 ;;
    esac ;;
    # Same idea for launchd: only a label the test names is loaded.
    launchctl) case \$1 in
        print)
            for unit do :; done
            [ -f '$h/launchd-state' ] && grep -qxF "\$unit" '$h/launchd-state' && exit 0
            exit 1 ;;
    esac ;;
esac
exit 0
EOF
    chmod 755 "$h/.local/bin/record"
    for tool in mise systemctl launchctl ssh-add curl resolved; do
        ln -s record "$h/.local/bin/$tool"
    done
}

# run_task [VAR=value...]: scripts/bootstrap-task.sh against $h.
run_task() {
    env -i HOME="$h" PATH="/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin" \
        "$@" sh "${task_script:-$dotfiles_root/scripts/bootstrap-task.sh}"
}

# A recording git that still runs the real one, so a test can tell a scheduler
# start from the registration that precedes it.
git_wrapper() {
    cat >"$h/.local/bin/git" <<EOF
#!/bin/sh
printf 'git %s\n' "\$*" >>'$calls'
exec '$git_bin' "\$@"
EOF
    chmod 755 "$h/.local/bin/git"
}

# The mode ssh refuses to see loosened; stat spells it differently per platform.
mode_of() { stat -c %a "$1" 2>/dev/null || stat -f %Lp "$1"; }

# The setup screen's "Copy Zellij to a Permanent Folder" leaves a regular file in
# ~/.local/bin, where it shadows the platform's binary; a symlink there is mise's
# shim or a dotfile and stays. mise's own zellij install only covers a Linux host
# whose image has none, so nothing else may uninstall it.
@test "the bootstrap drops the zellij copy, keeps a link, and leaves mise alone" {
    task_home copy FreeBSD
    mkdir -p "$h/Applications/Zellij.app"
    printf 'zellij\n' >"$h/.local/bin/zellij"
    run run_task
    assert_success
    run test -e "$h/.local/bin/zellij"
    assert_failure
    run grep -q '^mise uninstall' "$calls"
    assert_failure

    task_home link FreeBSD
    mkdir -p "$h/Applications/Zellij.app"
    ln -s record "$h/.local/bin/zellij"
    run run_task
    assert_success
    run test -L "$h/.local/bin/zellij"
    assert_success
}

# The units step writes a start=false timer stopped; the task starts the
# desktop timers once their programs and unit files exist.
@test "the bootstrap starts the flatpak update timer" {
    task_home flatpak-timer Linux
    mkdir -p "$h/.config/systemd/user"
    : >"$h/.config/systemd/user/dev.mise.flatpak-update-timer.timer"
    run run_task
    assert_success
    run grep -qxF 'systemctl --user start dev.mise.flatpak-update-timer.timer' "$calls"
    assert_success
}

# Background maintenance is per-user state: git's scheduler plus a registration
# for every checkout. The bootstrap is the only step that can create both, and
# registration is idempotent, so re-runs only pick up new clones.
@test "the bootstrap registers every checkout for git maintenance" {
    task_home maintenance FreeBSD
    root=$BATS_TEST_TMPDIR/repos
    git init -q --bare "$root/github.com/me/bare/.git"
    git init -q "$root/github.com/me/plain"
    run run_task SMORES_REPOS_ROOT="$root"
    assert_success
    run env -i HOME="$h" PATH=/usr/bin:/bin \
        git config --file "$h/.config/git/local.inc" --get-all maintenance.repo
    assert_success
    assert_output --partial "$root/github.com/me/bare/.git"
    assert_output --partial "$root/github.com/me/plain"
}

# The work Mac keeps the dotfiles under its state directory, outside the flat
# ~/Blitzy root, and the hourly fetch still has to reach it.
@test "the bootstrap registers its own checkout wherever it sits" {
    task_home own-checkout FreeBSD
    mkdir -p "$BATS_TEST_TMPDIR/state/dotfiles" "$BATS_TEST_TMPDIR/blitzy"
    co=$(cd -P "$BATS_TEST_TMPDIR/state/dotfiles" && pwd -P)
    cp -a "$dotfiles_root/scripts" "$co/scripts"
    git init -q "$co"
    task_script=$co/scripts/bootstrap-task.sh
    run run_task SMORES_REPOS_ROOT="$BATS_TEST_TMPDIR/blitzy" SMORES_REPOS_DEPTH=1
    assert_success
    run env -i HOME="$h" PATH=/usr/bin:/bin \
        git config --file "$h/.config/git/local.inc" --get-all maintenance.repo
    assert_success
    assert_output "$co"
}

# An identity that cannot decrypt (a YubiKey left unplugged or untouched) is a
# failed bootstrap, so the final hook keeps "bootstrap needed"; a machine with no
# identity at all is decrypt-secrets' own exit 0. The steps after it still run.
@test "the bootstrap fails after its other steps when the secrets cannot be decrypted" {
    task_home secrets-fail Linux
    co=$BATS_TEST_TMPDIR/secrets-co
    mkdir -p "$co"
    cp -a "$dotfiles_root/scripts" "$co/scripts"
    printf '#!/bin/sh\nexit 1\n' >"$co/scripts/decrypt-secrets.sh"
    printf '#!/bin/sh\n: >"%s/later-step"\n' "$BATS_TEST_TMPDIR" >"$co/scripts/check-sudo-pins.sh"
    task_script=$co/scripts/bootstrap-task.sh
    run run_task
    assert_failure
    assert_output --partial "secrets refresh failed"
    [ -e "$BATS_TEST_TMPDIR/later-step" ]
}

# The work Mac keeps its clones flat in ~/Blitzy, one level below the root, so
# the walker cannot hardcode <host>/<owner>/<repo>.
@test "the bootstrap registers a flat repos root at the declared depth" {
    task_home work-repos FreeBSD
    root=$BATS_TEST_TMPDIR/blitzy
    git init -q "$root/libfoo"
    git init -q "$root/libfoo/vendored"
    run run_task SMORES_REPOS_ROOT="$root" SMORES_REPOS_DEPTH=1
    assert_success
    run env -i HOME="$h" PATH=/usr/bin:/bin \
        git config --file "$h/.config/git/local.inc" --get-all maintenance.repo
    assert_success
    assert_output --partial "$root/libfoo"
    refute_output --partial "libfoo/vendored"
}

# git config returns a lane's ~/ verbatim; only the walker can expand it.
@test "the bootstrap expands a tilde repos root" {
    task_home tilde-repos FreeBSD
    mkdir -p "$h/Blitzy"
    git init -q "$h/Blitzy/libfoo"
    run run_task SMORES_REPOS_ROOT="~/Blitzy" SMORES_REPOS_DEPTH=1
    assert_success
    run env -i HOME="$h" PATH=/usr/bin:/bin \
        git config --file "$h/.config/git/local.inc" --get-all maintenance.repo
    assert_success
    assert_output --partial "$h/Blitzy/libfoo"
}

# The systemd unit runs `for-each-repo` over the registered list, so `start` is
# only work when the units are gone or git itself moved. Re-running it rewrites
# the units on every bootstrap for no change.
@test "the bootstrap does not restart a scheduler that is already running" {
    task_home maintenance-up Linux
    mkdir -p "$h/.config/systemd/user" "$h/.local/state/dotfiles"
    : >"$h/.config/systemd/user/git-maintenance@.service"
    git --version >"$h/.local/state/dotfiles/git-maintenance.version"
    printf '%s\n' git-maintenance@hourly.timer git-maintenance@daily.timer \
        git-maintenance@weekly.timer >"$h/systemd-state"
    git_wrapper
    root=$BATS_TEST_TMPDIR/repos-up
    git init -q "$root/github.com/me/plain"
    run run_task SMORES_REPOS_ROOT="$root"
    assert_success
    run grep -q 'maintenance start' "$calls"
    assert_failure
    run grep -q 'maintenance register' "$calls"
    assert_success
    run env -i HOME="$h" PATH=/usr/bin:/bin \
        git config --file "$h/.config/git/local.inc" --get-all maintenance.repo
    assert_output --partial "$root/github.com/me/plain"
}

# A git upgrade rewrites the units, so the version stamp is what notices.
@test "the bootstrap restarts the scheduler when git moved" {
    task_home maintenance-version Linux
    mkdir -p "$h/.config/systemd/user" "$h/.local/state/dotfiles"
    : >"$h/.config/systemd/user/git-maintenance@.service"
    printf 'old git\n' >"$h/.local/state/dotfiles/git-maintenance.version"
    printf '%s\n' git-maintenance@hourly.timer git-maintenance@daily.timer \
        git-maintenance@weekly.timer >"$h/systemd-state"
    git_wrapper
    root=$BATS_TEST_TMPDIR/repos-version
    git init -q "$root/github.com/me/plain"
    run run_task SMORES_REPOS_ROOT="$root"
    assert_success
    run grep -q 'maintenance start' "$calls"
    assert_success
}

# is-enabled passes when any unit in its list is enabled, so a half-installed
# scheduler must be caught one timer at a time.
@test "the bootstrap restarts the scheduler when a timer is disabled" {
    task_home maintenance-partial Linux
    mkdir -p "$h/.config/systemd/user" "$h/.local/state/dotfiles"
    : >"$h/.config/systemd/user/git-maintenance@.service"
    git --version >"$h/.local/state/dotfiles/git-maintenance.version"
    printf '%s\n' git-maintenance@hourly.timer git-maintenance@daily.timer >"$h/systemd-state"
    git_wrapper
    root=$BATS_TEST_TMPDIR/repos-partial
    git init -q "$root/github.com/me/plain"
    run run_task SMORES_REPOS_ROOT="$root"
    assert_success
    run grep -q 'maintenance start' "$calls"
    assert_success
}

# Prefetch rewrites every destination into refs/prefetch/, so it warms objects
# and never moves origin/*. The hourly fetch is the leg that does, and a second
# hourly network pass would only duplicate it.
@test "the bootstrap turns off the scheduled prefetch" {
    task_home maintenance-prefetch Linux
    mkdir -p "$h/.config/systemd/user"
    : >"$h/.config/systemd/user/dev.mise.git-fetch-timer.timer"
    root=$BATS_TEST_TMPDIR/repos-prefetch
    git init -q "$root/github.com/me/plain"
    run run_task SMORES_REPOS_ROOT="$root"
    assert_success
    run env -i HOME="$h" PATH=/usr/bin:/bin \
        git config --file "$h/.config/git/local.inc" --get maintenance.prefetch.enabled
    assert_success
    assert_output false
}

# Both legs now exist, so the Mac disables prefetch too.
@test "a Mac bootstrap turns off the scheduled prefetch" {
    task_home maintenance-prefetch-mac Darwin
    mkdir -p "$h/Library/LaunchAgents"
    : >"$h/Library/LaunchAgents/dev.mise.git-fetch.plist"
    root=$BATS_TEST_TMPDIR/repos-prefetch-mac
    git init -q "$root/github.com/me/plain"
    run run_task SMORES_REPOS_ROOT="$root"
    assert_success
    run env -i HOME="$h" PATH=/usr/bin:/bin \
        git config --file "$h/.config/git/local.inc" --get maintenance.prefetch.enabled
    assert_success
    assert_output false
}

# The timer is the whole job: one fixed hourly tick over the registered list.
# The service is declared stopped, so only the timer starts it, and the start
# limits are carried by a drop-in because systemd has no bootstrap key for them.
@test "the fetch timer and service are declared for bootstrap" {
    run python3 -c 'import sys,tomllib; d=tomllib.load(open(sys.argv[1],"rb")); u=d["bootstrap"]["linux"]["systemd"]["units"]; s=u["git-fetch"]; t=u["git-fetch-timer"]; assert s["exec_start"] == "~/.local/bin/git-fetch-all", s; assert s["type"] == "oneshot" and s["start"] is False and s["wanted_by"] == [], s; assert t["on_calendar"] == "*-*-* *:17:00", t; assert t["persistent"] is True and t["unit"] == "git-fetch" and t["start"] is False, t; f=d["bootstrap"]["files"]["~/.config/systemd/user/dev.mise.git-fetch.service.d/limits.conf"]["content"]; assert "StartLimitBurst=3" in f, f' "$dotfiles_root/global/config.toml"
    assert_success
}

# The script is the whole job, shared by the Linux timer and the Mac agent.
@test "the fetch script moves remote refs and skips dead registrations" {
    script=$dotfiles_root/common/.local/bin/git-fetch-all
    run grep -q -- '-c maintenance.auto=false' "$script"
    assert_success
    run grep -q -- '--all --prune' "$script"
    assert_success
    run grep -q 'gh/token' "$script"
    assert_success
    # One failing remote must not skip the repos after it.
    base=$BATS_TEST_TMPDIR/fetch-script
    mkdir -p "$base"
    for name in one two; do
        git init -q -b main "$base/src-$name"
        git -C "$base/src-$name" -c user.email=a@b -c user.name=a \
            commit -q --allow-empty -m init
        git clone -q --bare "$base/src-$name" "$base/$name.git"
        git init -q "$base/$name"
        git -C "$base/$name" remote add origin "$base/$name.git"
    done
    printf '[maintenance]\n\trepo = %s\n\trepo = %s\n\trepo = %s\n' \
        "$base/one" "$base/gone" "$base/two" >"$base/global"
    run env -i HOME="$BATS_TEST_TMPDIR/fetch-home" PATH=/usr/bin:/bin \
        GIT_CONFIG_GLOBAL="$base/global" "$script"
    assert_success
    for name in one two; do
        run git -C "$base/$name" for-each-ref refs/remotes/origin
        assert_success
        assert_output --partial "origin/main"
    done
}

# A clean checkout sitting on its upstream is what `r` should land on. Anything
# the human is in the middle of stays untouched.
@test "the fetch script fast-forwards a clean checkout" {
    base=$BATS_TEST_TMPDIR/fetch-ff
    mkdir -p "$base"
    git init -q "$base/src"
    git -C "$base/src" -c user.email=a@b -c user.name=a commit -q --allow-empty -m one
    git clone -q --bare "$base/src" "$base/origin.git"
    git clone -q "$base/origin.git" "$base/work"
    git clone -q "$base/origin.git" "$base/other"
    git -C "$base/other" -c user.email=a@b -c user.name=a commit -q --allow-empty -m two
    git -C "$base/other" push -q origin HEAD
    printf '[maintenance]\n\trepo = %s\n' "$base/work" >"$base/global"
    run env -i HOME="$base/home" PATH=/usr/bin:/bin \
        GIT_CONFIG_GLOBAL="$base/global" "$dotfiles_root/common/.local/bin/git-fetch-all"
    assert_success
    run git -C "$base/work" rev-parse HEAD
    assert_equal "$output" "$(git -C "$base/other" rev-parse HEAD)"
    run git -C "$base/work" status --porcelain
    assert_output ""
}

# A remote with branches that differ only in case cannot be stored in a files
# backend on a case-insensitive filesystem; the fetch then fails every hour and
# the checkout never fast-forwards.
@test "the fetch script excludes branches that differ only in case and still fast-forwards" {
    base=$BATS_TEST_TMPDIR/fetch-case
    mkdir -p "$base"
    : >"$base/probe"
    [ -e "$base/PROBE" ] || skip "the filesystem is case-sensitive"
    git init -q --ref-format=reftable "$base/src"
    git -C "$base/src" -c user.email=a@b -c user.name=a commit -q --allow-empty -m one
    git clone -q --bare --ref-format=reftable "$base/src" "$base/origin.git"
    git clone -q "$base/origin.git" "$base/work"
    git -C "$base/src" -c user.email=a@b -c user.name=a commit -q --allow-empty -m two
    git -C "$base/src" branch bugfix/ARUI-1
    git -C "$base/src" branch bugfix/arui-1
    git -C "$base/src" push -q "$base/origin.git" HEAD:main bugfix/ARUI-1 bugfix/arui-1
    printf '[maintenance]\n\trepo = %s\n' "$base/work" >"$base/global"
    run env -i HOME="$base/home" PATH=/usr/bin:/bin \
        GIT_CONFIG_GLOBAL="$base/global" "$dotfiles_root/common/.local/bin/git-fetch-all"
    assert_success
    run git -C "$base/work" rev-parse HEAD
    assert_equal "$output" "$(git -C "$base/src" rev-parse HEAD)"
    run git -C "$base/work" config --get-all remote.origin.fetch
    assert_line '^refs/heads/bugfix/ARUI-1'
    assert_line '^refs/heads/bugfix/arui-1'
}

@test "the fetch script leaves a dirty or diverged checkout alone" {
    base=$BATS_TEST_TMPDIR/fetch-ff-safe
    mkdir -p "$base"
    for name in dirty diverged; do
        git init -q "$base/src-$name"
        printf 'one\n' >"$base/src-$name/file"
        git -C "$base/src-$name" add file
        git -C "$base/src-$name" -c user.email=a@b -c user.name=a commit -q -m one
        git clone -q --bare "$base/src-$name" "$base/$name-origin.git"
        git clone -q "$base/$name-origin.git" "$base/$name"
        git clone -q "$base/$name-origin.git" "$base/$name-other"
        printf 'two\n' >"$base/$name-other/file"
        git -C "$base/$name-other" -c user.email=a@b -c user.name=a commit -q -am two
        git -C "$base/$name-other" push -q origin HEAD
    done
    printf 'mine\n' >"$base/dirty/untracked"
    printf 'mine\n' >"$base/dirty/file"
    local_before=$(git -C "$base/dirty" rev-parse HEAD)
    git -C "$base/diverged" -c user.email=a@b -c user.name=a commit -q --allow-empty -m mine
    local_diverged=$(git -C "$base/diverged" rev-parse HEAD)
    printf '[maintenance]\n\trepo = %s\n\trepo = %s\n' \
        "$base/dirty" "$base/diverged" >"$base/global"
    run env -i HOME="$base/home" PATH=/usr/bin:/bin \
        GIT_CONFIG_GLOBAL="$base/global" "$dotfiles_root/common/.local/bin/git-fetch-all"
    assert_success
    run git -C "$base/dirty" rev-parse HEAD
    assert_output "$local_before"
    run cat "$base/dirty/file"
    assert_output mine
    run git -C "$base/diverged" rev-parse HEAD
    assert_output "$local_diverged"
}

# apply_fixture <name> [<body>]: a dotfiles checkout on its upstream, reached
# through ~/.config/mise as on a machine, and a stand-in mise that records how it
# was called and then runs <body>. $base/other pushes the commits that move it.
apply_fixture() {
    mkdir -p "$BATS_TEST_TMPDIR/$1/home/.config" "$BATS_TEST_TMPDIR/$1/home/.local/bin"
    base=$(cd -P "$BATS_TEST_TMPDIR/$1" && pwd -P)
    git init -q -b main "$base/src"
    mkdir "$base/src/global"
    printf 'x\n' >"$base/src/global/config.toml"
    git -C "$base/src" add global
    git -C "$base/src" -c user.email=a@b -c user.name=a commit -q -m one
    git clone -q --bare "$base/src" "$base/origin.git"
    git clone -q "$base/origin.git" "$base/work"
    git clone -q "$base/origin.git" "$base/other"
    ln -s "$base/work/global" "$base/home/.config/mise"
    printf '[maintenance]\n\trepo = %s\n' "$base/work" >"$base/global"
    cat >"$base/home/.local/bin/mise" <<EOF
#!/bin/sh
{
    printf 'args=%s\n' "\$*"
    if [ -t 0 ]; then echo tty; else echo notty; fi
    printf 'stdin=%s\n' "\$(cat | wc -c | tr -d ' ')"
    printf 'env git=%s git_askpass=%s ssh_askpass=%s ssh_require=%s sudo_askpass=%s display=[%s]\n' \
        "\$GIT_TERMINAL_PROMPT" "\$GIT_ASKPASS" "\$SSH_ASKPASS" "\$SSH_ASKPASS_REQUIRE" \
        "\$SUDO_ASKPASS" "\${DISPLAY-}"
} >>'$base/mise.calls'
${2-:}
EOF
    chmod 755 "$base/home/.local/bin/mise"
    : >"$base/mise.calls"
}

push_dotfiles_change() {
    git -C "$base/other" -c user.email=a@b -c user.name=a commit -q --allow-empty -m "$1"
    git -C "$base/other" push -q origin HEAD
}

fetch_all() { # fetch_all <extra env...>: the job as a timer runs it
    env -i HOME="$base/home" PATH=/usr/bin:/bin GIT_CONFIG_GLOBAL="$base/global" \
        DISPLAY=:0 SSH_ASKPASS=/bin/evil "$@" "$dotfiles_root/common/.local/bin/git-fetch-all"
}

apply_marker() { printf '%s' "$base/home/.local/state/dotfiles-apply.failed"; }

# The apply must never be able to ask anyone anything: stdin is /dev/null, every
# askpass is /usr/bin/false and the job's own display is dropped.
@test "the fetch script applies the dotfiles once, unattended, after it moves them" {
    apply_fixture apply-once
    push_dotfiles_change two
    run fetch_all
    assert_success
    run grep -c '^args=' "$base/mise.calls"
    assert_output 1
    run cat "$base/mise.calls"
    assert_line 'args=dot apply --prune'
    assert_line notty
    assert_line stdin=0
    assert_line 'env git=0 git_askpass=/usr/bin/false ssh_askpass=/usr/bin/false ssh_require=never sudo_askpass=/usr/bin/false display=[]'
    run test -e "$(apply_marker)"
    assert_failure
    # Nothing moved this time: the checkout is as applied.
    run fetch_all
    assert_success
    run grep -c '^args=' "$base/mise.calls"
    assert_output 1
}

@test "the fetch script never forces or confirms the apply" {
    apply_fixture apply-no-force
    push_dotfiles_change two
    run fetch_all
    run grep -E -- '--(yes|force)|-y|-f' "$base/mise.calls"
    assert_failure
    run grep -E -- '--(yes|force)' "$dotfiles_root/common/.local/bin/git-fetch-all"
    assert_failure
}

@test "the fetch script leaves the apply alone when another checkout moved" {
    apply_fixture apply-other
    ln -sfn "$base/src/global" "$base/home/.config/mise"
    push_dotfiles_change two
    run fetch_all
    assert_success
    run git -C "$base/work" rev-parse HEAD
    assert_output "$(git -C "$base/other" rev-parse HEAD)"
    run cat "$base/mise.calls"
    assert_output ""
}

@test "the fetch script leaves a marker with the first error when the apply fails" {
    apply_fixture apply-fails "echo noise; echo 'mise ERROR boom happened' >&2; echo 'mise ERROR later' >&2; exit 1"
    push_dotfiles_change two
    run fetch_all
    assert_success
    # The job's own log keeps the whole output.
    assert_output --partial 'mise ERROR later'
    run cat "$(apply_marker)"
    assert_output --regexp '^[0-9]{4}-[0-9]{2}-[0-9]{2}.* mise ERROR boom happened$'
}

@test "the fetch script kills an apply that blocks and marks it" {
    apply_fixture apply-hangs 'exec sleep 30'
    push_dotfiles_change two
    SECONDS=0
    run fetch_all DOTFILES_APPLY_TIMEOUT=1
    assert_success
    [ "$SECONDS" -lt 20 ]
    run cat "$(apply_marker)"
    assert_output --partial 'timed out'
}

bootstrap_marker() { printf '%s' "$base/home/.local/state/dotfiles-bootstrap.needed"; }

# push_dotfiles_files <path>...: one commit on the upstream that touches them.
push_dotfiles_files() {
    for f in "$@"; do
        mkdir -p "$(dirname "$base/other/$f")"
        printf 'x\n' >"$base/other/$f"
    done
    git -C "$base/other" add -A
    push_dotfiles_change files
}

# What only `mise bootstrap` delivers is flagged, never run: restarting a unit
# would kill live sessions and secrets need a key.
@test "the fetch script does not flag a pull that apply delivers whole" {
    apply_fixture bootstrap-quiet
    push_dotfiles_files common/.config/foo README.md tests/x.bats global/conf.d/dotfiles.toml mise.toml common/.local/bin/sdlc desktop-linux/.config/y
    run fetch_all
    assert_success
    run test -e "$(bootstrap_marker)"
    assert_failure
}

@test "the fetch script flags a pull that needs a bootstrap, with the first path" {
    for path in scripts/bootstrap-task.sh global/mise.desktop-linux.toml global/conf.d/bootstrap.toml \
        secrets/dotfiles.json mise.build.lock unknown/file \
        common/.config/systemd/user/a.service desktop-linux/.config/containers/systemd/b.container \
        common/Library/LaunchAgents/c.plist; do
        apply_fixture "bootstrap-needed-${path//\//-}"
        push_dotfiles_files common/.config/foo "$path"
        run fetch_all
        assert_success
        run cat "$(bootstrap_marker)"
        assert_output --regexp "^[0-9]{4}-[0-9]{2}-[0-9]{2}.* $path\$"
    done
}

@test "the fetch script keeps an earlier bootstrap marker, even when the apply fails" {
    apply_fixture bootstrap-kept 'exit 1'
    push_dotfiles_files scripts/one.sh
    run fetch_all
    first=$(cat "$(bootstrap_marker)")
    git -C "$base/other" pull -q
    push_dotfiles_files scripts/two.sh
    run fetch_all
    run cat "$(bootstrap_marker)"
    assert_output "$first"
    run test -e "$(apply_marker)"
    assert_success
}

# The final hook runs only at the end of a full bootstrap: dot apply never
# clears the flag, and --only skips the hook.
@test "only a bootstrap clears the bootstrap marker" {
    own_checkout base
    h=$BATS_TEST_TMPDIR/home
    mkdir -p "$h/.local/state"
    printf 'now scripts/x.sh\n' >"$h/.local/state/dotfiles-bootstrap.needed"
    run run_mise "$h" "" dot apply
    assert_success
    run test -e "$h/.local/state/dotfiles-bootstrap.needed"
    assert_success
    run run_mise "$h" "" bootstrap --yes --only final-hook
    assert_success
    run test -e "$h/.local/state/dotfiles-bootstrap.needed"
    assert_failure
}

# One mechanism: a manual `d` and the job clear the marker the same way.
@test "a successful apply clears the failure marker" {
    own_checkout base
    h=$BATS_TEST_TMPDIR/home
    mkdir -p "$h/.local/state"
    printf 'yesterday boom\n' >"$h/.local/state/dotfiles-apply.failed"
    run run_mise "$h" "" dot apply
    assert_success
    run test -e "$h/.local/state/dotfiles-apply.failed"
    assert_failure
}

# launchd is the Mac's scheduler: a loaded label is what makes it running.
@test "a Mac bootstrap leaves a launchd scheduler that is already running alone" {
    task_home maintenance-up-mac Darwin
    mkdir -p "$h/Library/LaunchAgents" "$h/.local/state/dotfiles"
    : >"$h/Library/LaunchAgents/org.git-scm.git.hourly.plist"
    : >"$h/Library/LaunchAgents/org.git-scm.git.daily.plist"
    : >"$h/Library/LaunchAgents/org.git-scm.git.weekly.plist"
    git --version >"$h/.local/state/dotfiles/git-maintenance.version"
    for freq in hourly daily weekly; do
        printf 'gui/%s/org.git-scm.git.%s\n' "$(id -u)" "$freq"
    done >"$h/launchd-state"
    git_wrapper
    root=$BATS_TEST_TMPDIR/repos-up-mac
    git init -q "$root/github.com/me/plain"
    run run_task SMORES_REPOS_ROOT="$root"
    assert_success
    run grep -q 'maintenance start' "$calls"
    assert_failure
    run grep -q 'maintenance register' "$calls"
    assert_success
}

# The plist surviving is not enough: a label launchd is not running must be
# bootstrapped again, or the Mac keeps stale refs with a scheduler on disk.
@test "a Mac bootstrap restarts a scheduler launchd does not run" {
    task_home maintenance-down-mac Darwin
    mkdir -p "$h/Library/LaunchAgents" "$h/.local/state/dotfiles"
    : >"$h/Library/LaunchAgents/org.git-scm.git.hourly.plist"
    : >"$h/Library/LaunchAgents/org.git-scm.git.daily.plist"
    : >"$h/Library/LaunchAgents/org.git-scm.git.weekly.plist"
    git --version >"$h/.local/state/dotfiles/git-maintenance.version"
    : >"$h/launchd-state"
    git_wrapper
    root=$BATS_TEST_TMPDIR/repos-down-mac
    git init -q "$root/github.com/me/plain"
    run run_task SMORES_REPOS_ROOT="$root"
    assert_success
    run grep -q 'maintenance start' "$calls"
    assert_success
}

# The retired route must never exist on the Mac: the work group asserts the
# wrappers and plists absent, and the final hook boots out the loaded jobs.
@test "the retired personal route is asserted absent" {
    run python3 -c 'import sys,tomllib; d=tomllib.load(open(sys.argv[1],"rb"))["dotfile_groups"]["work"]["entries"]; want=["~/Library/LaunchAgents/dev.sammohr.tailscaled.plist","~/Library/LaunchAgents/dev.sammohr.git-fetch.plist","~/Library/LaunchAgents/dev.sammohr.ssh-agent.plist","~/.local/bin/tailscale","~/.local/bin/tailscaled","~/.local/bin/ssh-agent-smortress"]; missing=[k for k in want if d.get(k,{}).get("mode") != "absent"]; assert not missing, missing' "$dotfiles_root/global/conf.d/dotfiles.toml"
    assert_success
    run grep -q 'retire-old-units.sh' "$dotfiles_root/global/conf.d/bootstrap.toml"
    assert_success
    run grep -q 'tailscale' "$dotfiles_root/global/conf.d/bootstrap.toml"
    assert_failure
    run grep -q 'remove_old_work_route' "$dotfiles_root/scripts/bootstrap-task.sh"
    assert_failure
}

# Retirement records ownership before the prune, then removes those units and
# leaves a distro or user unit with the same name alone.
@test "retirement touches only checkout-owned old units" {
    h=$BATS_TEST_TMPDIR/retire-home
    co=$BATS_TEST_TMPDIR/retire-checkout
    mkdir -p "$h/.config/systemd/user" "$h/bin" "$co/common/.config/systemd/user"
    printf '#!/bin/sh\nprintf "%%s\\n" "$*" >>"$CALLS"\n' >"$h/bin/systemctl"
    chmod +x "$h/bin/systemctl"
    ln -s "$co/common/.config/systemd/user/git-fetch.timer" "$h/.config/systemd/user/git-fetch.timer"
    : >"$h/.config/systemd/user/ssh-agent.service"
    calls=$BATS_TEST_TMPDIR/retire-calls
    : >"$calls"
    run env -i HOME="$h" PATH="$h/bin:/usr/bin:/bin" CALLS="$calls" \
        sh "$dotfiles_root/scripts/retire-old-units.sh" record "$co"
    assert_success
    run env -i HOME="$h" PATH="$h/bin:/usr/bin:/bin" CALLS="$calls" \
        sh "$dotfiles_root/scripts/retire-old-units.sh" apply "$co"
    assert_success
    run test -e "$h/.config/systemd/user/git-fetch.timer"
    assert_failure
    run test -f "$h/.config/systemd/user/ssh-agent.service"
    assert_success
    run grep -q 'stop git-fetch.timer' "$calls"
    assert_success
    run grep -q 'ssh-agent.service' "$calls"
    assert_failure
}

# ssh-agent unlinks its -a socket on exit and the replacement binds the same
# path. The units step starts the replacement before the final hook retires the
# old unit, so a stop after that point leaves the replacement active with no
# socket and sudo silently falls back to the password. The final hook must kill
# any agent still naming the path and rebind the replacement.
@test "the final hook rebinds the sudo agent after retirement" {
    run python3 -c 'import sys,tomllib; f=tomllib.load(open(sys.argv[1],"rb"))["bootstrap"]["hooks"]["final"]["run"]; assert "retire-old-units.sh" in f, f; assert "pkill -f" in f, f; assert "systemctl --user restart dev.mise.ssh-agent.service" in f, f' "$dotfiles_root/global/conf.d/bootstrap.toml"
    assert_success
}

# The agent is the Mac's replacement for the prefetch's missing ref update: an
# hourly calendar, the shared script, and a bounded log because launchd discards
# stdio.
@test "the Mac fetch agent is declared for bootstrap" {
    run python3 -c 'import sys,tomllib; d=tomllib.load(open(sys.argv[1],"rb")); a=d["bootstrap"]["macos"]["launchd"]["agents"]["git-fetch"]; args=" ".join(a["args"]); assert a["program"] == "/bin/sh", a; assert a["start_calendar_interval"] == [{"minute": 17}], a; assert "git-fetch-all" in args and "Library/Logs/git-fetch.log" in args and "umask 077" in args, args' "$dotfiles_root/global/config.toml"
    assert_success
}

# The template hook is what makes a plain `git clone` join maintenance with no
# second command. The root guard keeps fixture and throwaway repositories out of
# the user's maintenance list.
@test "the clone hook registers only checkouts under the repos root" {
    use_home personal-home
    hook=$h/.config/git/template/hooks/post-checkout
    run test -x "$hook"
    assert_success
    # The root is reached through a symlink: the hook sees the physical cwd, so
    # it has to compare physical paths. A real host may carry an operator's
    # leftover ~/Repos link until the tree is migrated.
    mkdir -p "$BATS_TEST_TMPDIR/real-repos/github.com/me"
    ln -s "$BATS_TEST_TMPDIR/real-repos" "$BATS_TEST_TMPDIR/repos"
    root=$BATS_TEST_TMPDIR/repos
    git init -q "$root/github.com/me/repo"
    git init -q "$BATS_TEST_TMPDIR/outside"
    git -C "$root/github.com/me/repo" config smores.reposRoot "$root"
    git -C "$BATS_TEST_TMPDIR/outside" config smores.reposRoot "$root"
    (cd "$root/github.com/me/repo" &&
        env -i HOME="$h" PATH=/usr/bin:/bin "$hook")
    (cd "$BATS_TEST_TMPDIR/outside" &&
        env -i HOME="$h" PATH=/usr/bin:/bin "$hook")
    run env -i HOME="$h" PATH=/usr/bin:/bin \
        git config --file "$h/.config/git/local.inc" --get-all maintenance.repo
    assert_output --partial "$(cd "$root/github.com/me/repo" && pwd -P)"
    refute_output --partial "/outside"
}

# The flat work layout: a clone one level below the root joins, a nested checkout
# under it does not.
@test "the clone hook honours the declared depth" {
    use_home personal-home
    hook=$h/.config/git/template/hooks/post-checkout
    root=$BATS_TEST_TMPDIR/blitzy-hook
    git init -q "$root/libfoo"
    git init -q "$root/nested/libbar"
    for repo in "$root/libfoo" "$root/nested/libbar"; do
        git -C "$repo" config smores.reposRoot "$root"
        git -C "$repo" config smores.reposDepth 1
    done
    (cd "$root/libfoo" &&
        env -i HOME="$h" PATH=/usr/bin:/bin "$hook")
    (cd "$root/nested/libbar" &&
        env -i HOME="$h" PATH=/usr/bin:/bin "$hook")
    run env -i HOME="$h" PATH=/usr/bin:/bin \
        git config --file "$h/.config/git/local.inc" --get-all maintenance.repo
    assert_output --partial "$(cd "$root/libfoo" && pwd -P)"
    refute_output --partial "libbar"
}

# A root written as ~/ is the work lane's whole shape; the hook must expand it.
@test "the clone hook expands a tilde repos root" {
    use_home personal-home
    hook=$h/.config/git/template/hooks/post-checkout
    git init -q "$h/Blitzy/libfoo"
    git -C "$h/Blitzy/libfoo" config smores.reposRoot "~/Blitzy"
    git -C "$h/Blitzy/libfoo" config smores.reposDepth 1
    (cd "$h/Blitzy/libfoo" &&
        env -i HOME="$h" PATH=/usr/bin:/bin "$hook")
    run env -i HOME="$h" PATH=/usr/bin:/bin \
        git config --file "$h/.config/git/local.inc" --get-all maintenance.repo
    assert_output --partial "$(cd "$h/Blitzy/libfoo" && pwd -P)"
}

# A symlinked child is how a checkout outside the root could sneak into the
# hourly fetch; the walker compares physical paths.
@test "the bootstrap skips a symlinked checkout outside the root" {
    task_home symlink-escape FreeBSD
    root=$BATS_TEST_TMPDIR/escape-root
    mkdir -p "$root"
    git init -q "$BATS_TEST_TMPDIR/outside/repo"
    ln -s "$BATS_TEST_TMPDIR/outside/repo" "$root/sneaky"
    run run_task SMORES_REPOS_ROOT="$root" SMORES_REPOS_DEPTH=1
    assert_success
    run env -i HOME="$h" PATH=/usr/bin:/bin \
        git config --file "$h/.config/git/local.inc" --get-all maintenance.repo
    assert_output "$(git -C "$dotfiles_root" rev-parse --show-toplevel)"
}

# A depth no walker implements must fail loudly, not half-work: only the
# checkout itself, registered wherever it sits, reaches the list.
@test "a depth no layout implements registers only the checkout" {
    task_home bogus-depth FreeBSD
    root=$BATS_TEST_TMPDIR/bogus-depth
    git init -q "$root/github.com/me/plain"
    run run_task SMORES_REPOS_ROOT="$root" SMORES_REPOS_DEPTH=9
    assert_success
    run env -i HOME="$h" PATH=/usr/bin:/bin \
        git config --file "$h/.config/git/local.inc" --get-all maintenance.repo
    assert_output "$(git -C "$dotfiles_root" rev-parse --show-toplevel)"
}

# CaskaydiaCove Nerd Font carries no emoji, so the terminal falls back to
# Noto's, which is too big for the repo: the task fetches it, and the pinned
# digest -- not the download -- decides whether it lands.
@test "a font download that does not match the pin is discarded" {
    task_home noto FreeBSD
    run run_task
    assert_success
    run grep -q 'NotoColorEmoji.ttf' "$calls"
    assert_success
    run test -e "$h/.local/share/fonts/NotoColorEmoji.ttf"
    assert_failure
    run test -e "$h/.local/share/fonts/NotoColorEmoji.ttf.new"
    assert_failure
}

# Both sudo checks are silent at use time, so the bootstrap is where they speak:
# every enrolled handle goes into the agent that signs, and a handle smortress
# does not pin is named there and then.
@test "the bootstrap loads the sudo handles and reports pin drift" {
    command -v python3 >/dev/null 2>&1 || skip "python3 is not installed to make an agent socket"
    task_home sudo Linux
    mkdir -p "$h/.ssh"
    python3 -c 'import socket,sys; socket.socket(socket.AF_UNIX).bind(sys.argv[1])' \
        "$h/.ssh/agent.sock"
    : >"$h/.ssh/id_smortress_sudo_1"
    printf 'sk-ssh-ed25519@openssh.com AAAAone smores-sudo-key1\n' \
        >"$h/.ssh/id_smortress_sudo_1.pub"
    # A pin file that names a different key, so this machine's handle is the drift.
    printf 'sk-ssh-ed25519@openssh.com AAAAother smores-sudo-key2\n' \
        >"$BATS_TEST_TMPDIR/pins"
    run --separate-stderr run_task "SUDO_PINS_FILE=$BATS_TEST_TMPDIR/pins"
    assert_success
    assert_stderr --partial 'smores-sudo-key1 is not pinned on smortress'
    # The handle reaches the agent only because the loader found the socket.
    run grep -qF "ssh-add $h/.ssh/id_smortress_sudo_1" "$calls"
    assert_success
}

# mise bootstrap can exit 0 with dotfiles left unapplied; the task runs after the
# dotfiles on every bootstrap, so drift fails the run here, for every caller.
@test "the bootstrap fails and shows the table when dotfiles drift" {
    task_home drift FreeBSD
    rm "$h/.local/bin/mise"
    cat >"$h/.local/bin/mise" <<'EOF'
#!/bin/sh
case $* in
    *'dot status --missing --json'*) exit 1 ;;
    *'dot status --missing'*) printf 'differs ~/.config/fish\n'; exit 1 ;;
esac
exit 0
EOF
    chmod 755 "$h/.local/bin/mise"
    run --separate-stderr run_task
    assert_failure
    assert_stderr --partial 'differs ~/.config/fish'
}

# The dotfiles are global config, so the check reads them from wherever it runs.
@test "the bootstrap checks the machine's dotfiles" {
    task_home clean FreeBSD
    run run_task
    assert_success
    run grep -qxF "mise dot status --missing --json" "$calls"
    assert_success
}

# --- platform config environments --------------------------------------------

# auto_env in the checkout's miserc.toml is what makes the platform a config
# layer instead of a selection: the file loads with no MISE_ENV naming it, while
# the selection a task inherits still names only the role environments.
@test "the platform config environment loads without joining the selection" {
    [ "$os" = Darwin ] && skip "the case pins the Linux platform file"
    h=$BATS_TEST_TMPDIR/home
    # A copy, not an apply: the layer is mise's config load, and installing the
    # tools to prove it would cost a fixture's whole install.
    own_checkout base
    mkdir -p "$h"
    # An env-only file proves the layer loads; tools would drag in a lock.
    printf '[env]\nPLATFORM_ENV_TEST = "1"\n' >"$checkout/global/mise.linux.toml"
    run run_mise "$h" desktop-linux,personal config ls
    assert_success
    assert_output --partial mise.linux.toml
    # exec gives a child the environment a task gets; auto_install off keeps a
    # case that only reads two variables from installing anything.
    link_checkout "$h" "$checkout"
    run --separate-stderr env -i HOME="$h" PATH=/usr/bin:/bin:/usr/sbin:/sbin TERM=dumb \
        MISE_ENV=desktop-linux,personal MISE_AUTO_INSTALL=false \
        "$mise_bin" -C "$h" exec -- sh -c 'printf "%s|%s\n" "$MISE_ENV" "$PLATFORM_ENV_TEST"'
    assert_success
    assert_output "desktop-linux,personal|1"
}

# The retired Rune client is removed by the dotfiles step. The last GUI must
# not disappear before OpenCode Dev is installed.
@test "the pre-dotfiles hook keeps the Rune client until OpenCode Dev is installed" {
    run grep -qF 'install OpenCode-Dev.AppImage before the apply removes' \
        "$dotfiles_root/global/conf.d/bootstrap.toml"
    assert_success
    run grep -qF 'OpenCode-Dev.AppImage' "$dotfiles_root/global/conf.d/bootstrap.toml"
    assert_success
}
