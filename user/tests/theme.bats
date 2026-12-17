#!/usr/bin/env bats
# theme offers the upstream base16 schemes both editors have a built-in theme
# for, flattens the chosen one into the state file mise's [vars] read, and
# re-renders only the themed files.
load helpers

setup() {
    helper=$dotfiles_root/common/.local/bin/theme
    export HOME=$BATS_TEST_TMPDIR/home
    export XDG_STATE_HOME=$HOME/.local/state
    schemes=$HOME/.local/share/tinted-theming/schemes/base16
    mkdir -p "$schemes"
    scheme rose-pine-moon '#232136' '#eb6f92'
    scheme tokyo-night-dark '#1a1b26' '#f7768e'
    scheme no-editor-theme '#000000' '#ff0000'

    fake=$BATS_TEST_TMPDIR/bin
    mkdir -p "$fake"
    for editor in hx ms; do
        mkdir -p "$BATS_TEST_TMPDIR/$editor/runtime/themes"
        : >"$BATS_TEST_TMPDIR/$editor/$editor"
        : >"$BATS_TEST_TMPDIR/$editor/runtime/themes/rose_pine_moon.toml"
        : >"$BATS_TEST_TMPDIR/$editor/runtime/themes/tokyonight.toml"
    done
    export FAKE=$BATS_TEST_TMPDIR CALLS=$BATS_TEST_TMPDIR/calls
    : >"$CALLS"
    cat >"$fake/mise" <<'EOF'
#!/bin/sh
case $1 in
    which) printf '%s/%s/%s\n' "$FAKE" "$2" "$2" ;;
    dot) printf 'swap=%s history=%s %s\n' "${DOTFILES_THEME_SWAP:-}" \
        "${MISE_HISTORY_ENABLED:-}" "$*" >>"$CALLS"
        [ -z "${RENDER_FAILS:-}" ] || exit 1
        [ -z "${SLOW_RENDER:-}" ] || sleep 3 ;;
esac
EOF
    printf '#!/bin/sh\nexit 1\n' >"$fake/pkill"
    chmod +x "$fake/mise" "$fake/pkill"
    export PATH=$fake:$PATH
}

# scheme <slug> <base00> <base08>: an upstream file, nested palette and all.
# Most upstream files carry no slug: the file name is the slug.
scheme() {
    cat >"$schemes/$1.yaml" <<EOF
system: "base16"
name: "$1"
variant: "dark"
palette:
  base00: "$2" # base
  base08: "$3"
  base0F: "#a0a0a0"
EOF
}

@test "only schemes with a built-in theme in both editors are listed" {
    run --separate-stderr "$helper" list
    assert_success
    assert_output $'rose-pine-moon\ntokyo-night-dark'
}

@test "a scheme the editors lack is refused and the state is left alone" {
    run --separate-stderr "$helper" set no-editor-theme
    assert_failure
    run test -e "$XDG_STATE_HOME/theme/scheme.yaml"
    assert_failure
}

@test "an unknown scheme is refused" {
    run --separate-stderr "$helper" set nope
    assert_failure
}

@test "set flattens the scheme and names the editor theme" {
    run "$helper" set tokyo-night-dark
    assert_success
    run cat "$XDG_STATE_HOME/theme/scheme.yaml"
    assert_line 'editor: tokyonight'
    assert_line 'slug: "tokyo-night-dark"'
    assert_line 'base08: "#f7768e"'
    refute_line --partial 'palette'
}

@test "set derives the diff tints from the scheme's green, red and background" {
    # Upstream's rose-pine-moon palette at the pinned commit.
    {
        printf 'system: "base16"\nslug: "rose-pine-moon"\npalette:\n'
        for pair in 00:232136 01:2a273f 02:393552 03:6e6a86 04:908caa 05:e0def4 \
            06:e0def4 07:56526e 08:eb6f92 09:f6c177 0A:ea9a97 0B:3e8fb0 \
            0C:9ccfd8 0D:c4a7e7 0E:f6c177 0F:56526e; do
            printf '  base%s: "#%s"\n' "${pair%%:*}" "${pair#*:}"
        done
    } >"$schemes/rose-pine-moon.yaml"
    run "$helper" set rose-pine-moon
    assert_success
    run cat "$XDG_STATE_HOME/theme/scheme.yaml"
    assert_line 'diff_add: "#273248"'
    assert_line 'diff_add_emph: "#2c4861"'
    assert_line 'diff_del: "#412d44"'
    assert_line 'diff_del_emph: "#693c56"'
    run grep -c '^slug: ' "$XDG_STATE_HOME/theme/scheme.yaml"
    assert_output 1
}

@test "set re-renders only the themed files, without history or hooks" {
    run "$helper" set rose-pine-moon
    assert_success
    run cat "$CALLS"
    assert_output --partial 'swap=1 history=false dot apply -y'
    assert_output --partial "$HOME/.config/mitos/themes/active.toml"
    assert_output --partial "$HOME/.config/zellij/config.kdl"
    assert_output --partial "$HOME/.config/git/delta.inc"
    assert_output --partial "$HOME/.claude/themes/active.json"
    refute_output --partial 'ccline'
}

@test "set re-renders the ccline palette only where ccline is deployed" {
    mkdir -p "$HOME/.claude/ccline"
    : >"$HOME/.claude/ccline/config.toml"
    run "$helper" set rose-pine-moon
    assert_success
    run cat "$CALLS"
    assert_output --partial "$HOME/.claude/ccline/palettes/active.toml"
}

@test "current names the default until a scheme is set" {
    run "$helper" current
    assert_output rose-pine-moon
    run "$helper" set tokyo-night-dark
    assert_success
    run "$helper" current
    assert_output tokyo-night-dark
}

# fake_fzf <line> <exit> [wait]: focus <line>, running the picker's focus
# binding on it the way fzf would and timing it, then pick it (exit 0) or abort
# (exit 130). With wait, it first waits for the preview to render.
fake_fzf() {
    cat >"$fake/fzf" <<EOF
#!/bin/sh
cat >/dev/null
printf '%s\n' "\$@" >"\$FAKE/fzf-args"
for arg; do
    case \$arg in
        focus:execute-silent\\(*\\))
            cmd=\${arg#focus:execute-silent(}
            cmd=\${cmd%)}
            calls=\$(grep -c 'dot apply' "\$CALLS")
            begin=\$(date +%s)
            sh -c "\$(printf '%s' "\$cmd" | sed "s/{}/'$1'/")"
            echo \$((\$(date +%s) - begin)) >"\$FAKE/binding-secs" ;;
    esac
done
if [ "${3:-}" = wait ]; then
    i=0
    until [ "\$(grep -c 'dot apply' "\$CALLS")" -gt "\$calls" ] || [ \$i -ge 100 ]; do
        sleep 0.05
        i=\$((i + 1))
    done
    cp "\$XDG_STATE_HOME/theme/scheme.yaml" "\$FAKE/previewed"
fi
[ "$2" = 0 ] && echo $1
exit $2
EOF
    chmod +x "$fake/fzf"
}

@test "the picker previews the focused scheme and keeps the one picked" {
    fake_fzf tokyo-night-dark 0
    run "$helper"
    assert_success
    run "$helper" current
    assert_output tokyo-night-dark
}

@test "aborting the picker restores the scheme it started on" {
    "$helper" set rose-pine-moon
    fake_fzf tokyo-night-dark 130 wait
    run "$helper"
    assert_success
    run grep -x 'slug: "tokyo-night-dark"' "$FAKE/previewed"
    assert_success
    run "$helper" current
    assert_output rose-pine-moon
}

# A render takes a few hundred ms; the cursor must not wait for it.
@test "the focus binding returns before the preview renders" {
    "$helper" set rose-pine-moon
    fake_fzf tokyo-night-dark 0
    SLOW_RENDER=1 run "$helper"
    assert_success
    run cat "$FAKE/binding-secs"
    assert_output 0
    run "$helper" current
    assert_output tokyo-night-dark
}

@test "the picker opens on the current scheme, or the top when it is not offered" {
    "$helper" set tokyo-night-dark
    fake_fzf tokyo-night-dark 0
    "$helper"
    run grep -x 'load:pos(2)' "$FAKE/fzf-args"
    assert_success
    sed 's/tokyo-night-dark/gone/' "$XDG_STATE_HOME/theme/scheme.yaml" >"$BATS_TEST_TMPDIR/s"
    mv "$BATS_TEST_TMPDIR/s" "$XDG_STATE_HOME/theme/scheme.yaml"
    "$helper"
    run grep -x 'load:pos(1)' "$FAKE/fzf-args"
    assert_success
}

@test "a failed render keeps the previous scheme" {
    "$helper" set rose-pine-moon
    RENDER_FAILS=1 run --separate-stderr "$helper" set tokyo-night-dark
    assert_failure
    run "$helper" current
    assert_output rose-pine-moon
}

@test "a state file with no slug is refused" {
    mkdir -p "$XDG_STATE_HOME/theme"
    echo 'base00: "#000000"' >"$XDG_STATE_HOME/theme/scheme.yaml"
    run --separate-stderr "$helper" current
    assert_failure
}

@test "a scheme that does not flatten is refused" {
    printf 'slug: "rose-pine-moon"\nbase00: "#232136"\n' >"$schemes/rose-pine-moon.yaml"
    run --separate-stderr "$helper" set rose-pine-moon
    assert_failure
    run test -e "$XDG_STATE_HOME/theme/scheme.yaml"
    assert_failure
}

@test "ensure sets the default scheme only when none is saved" {
    run "$helper" ensure
    assert_success
    run "$helper" current
    assert_output rose-pine-moon
    run test -f "$XDG_STATE_HOME/theme/scheme.yaml"
    assert_success
    "$helper" set tokyo-night-dark
    : >"$CALLS"
    run "$helper" ensure
    assert_success
    run "$helper" current
    assert_output tokyo-night-dark
    run cat "$CALLS"
    assert_output ''
}
