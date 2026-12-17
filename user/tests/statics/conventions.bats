#!/usr/bin/env bats
# The tree's own conventions: scripts/*.sh are kebab-case and verb-first with a
# same-named unit suite, the shellcheck enumeration covers every shell file the
# tree ships, and every mise.*.toml that pins tools has its lock beside it.
load ../helpers
load ../shell-scripts-lib

# The verbs scripts/ starts with. A new operation reuses one, so the same act
# reads the same in scripts/ and tests/; a new verb is a deliberate addition.
verbs='add bootstrap build check decrypt detect install link migrate prune retire'

# A script's suite is tests/<name>.bats. These are the declared exceptions: the
# suites that cover a script under another name, and the scripts another layer
# runs with no unit suite of their own. script=suite pairs, not an associative
# array: macOS ships bash 3.2, which bats runs under there.
suite_of='bootstrap.sh=bootstrap-script install-mise.sh=bootstrap-task install-desktop-theme.sh=desktop-theme install-zellij-bar-controller.sh=zellij-bar install-zjstatus.sh=zellij-bar retire-old-units.sh=bootstrap-task build-umbriel-focus-or-tab.sh=umbriel-focus-or-tab'
no_suite='build-cbonsai.sh build-yubikey-touch-detector.sh install-bats-libs.sh install-homebrew.sh'

# Every file in the tree, or about to be, that sh or bash runs: a .sh or .bash
# name, or a shell shebang.
# Anything printed here has to come out of shell_scripts too, or nothing ever
# shellchecks it.
shell_files() {
    git -C "$dotfiles_root" ls-files --cached --others --exclude-standard |
        while IFS= read -r file; do
            case $file in
                *.sh | *.bash) printf '%s/%s\n' "$dotfiles_root" "$file" ;;
                *)
                    case $(head -n 1 "$dotfiles_root/$file" 2>/dev/null) in
                        '#!'*'bash'* | '#!'*'/sh' | '#!'*'/sh '*) printf '%s/%s\n' "$dotfiles_root" "$file" ;;
                    esac
                    ;;
            esac
        done
}

@test "every scripts/*.sh is kebab-case" {
    offenders=''
    for script in "$dotfiles_root"/scripts/*.sh; do
        name=$(basename "$script")
        printf '%s\n' "$name" | grep -qxE '[a-z0-9]+(-[a-z0-9]+)*\.sh' || offenders="$offenders $name"
    done
    assert_equal "$offenders" ""
}

@test "every scripts/*.sh starts with a verb" {
    offenders=''
    for script in "$dotfiles_root"/scripts/*.sh; do
        name=$(basename "$script")
        head=${name%.sh}
        head=${head%%-*}
        case " $verbs " in
            *" $head "*) ;;
            *) offenders="$offenders $name" ;;
        esac
    done
    assert_equal "$offenders" ""
}

@test "every scripts/*.sh has a unit suite" {
    offenders=''
    for script in "$dotfiles_root"/scripts/*.sh; do
        name=$(basename "$script")
        case " $no_suite " in *" $name "*) continue ;; esac
        suite=${name%.sh}
        for pair in $suite_of; do
            [ "${pair%%=*}" = "$name" ] && suite=${pair#*=}
        done
        [ -f "$dotfiles_root/tests/$suite.bats" ] || offenders="$offenders $name (tests/$suite.bats)"
    done
    assert_equal "$offenders" ""
}

@test "the declared exceptions still hold" {
    offenders=''
    for pair in $suite_of; do
        [ -f "$dotfiles_root/scripts/${pair%%=*}" ] || offenders="$offenders scripts/${pair%%=*}"
        [ -f "$dotfiles_root/tests/${pair#*=}.bats" ] || offenders="$offenders tests/${pair#*=}.bats"
    done
    for name in $no_suite; do
        [ -f "$dotfiles_root/scripts/$name" ] || offenders="$offenders scripts/$name"
    done
    # The reverse: a script declared suite-free must not have gained one.
    for name in $no_suite; do
        [ ! -f "$dotfiles_root/tests/${name%.sh}.bats" ] || offenders="$offenders tests/${name%.sh}.bats"
    done
    assert_equal "$offenders" ""
}

@test "the shellcheck enumeration covers every shell file" {
    covered=$(shell_scripts | cut -d' ' -f2-)
    offenders=''
    while IFS= read -r file; do
        printf '%s\n' "$covered" | grep -qxF -- "$file" || offenders="$offenders ${file#"$dotfiles_root"/}"
    done < <(shell_files)
    assert_equal "$offenders" ""
}

# Each mise config pairs with mise.<env>.lock, the base one with mise.lock;
# an unlocked tool cannot install. The pairing and the check are
# tests/statics/lockfiles.py, shared with lockfiles.bats. Tools live in global/;
# the root holds the build environment's.
@test "every mise.*.toml that pins tools has its lock" {
    python3 -c 'import tomllib' >/dev/null 2>&1 || skip "python3 tomllib missing"
    run python3 "$BATS_TEST_DIRNAME/lockfiles.py" unpaired "$dotfiles_root"
    assert_success
    assert_output ""
    run python3 "$BATS_TEST_DIRNAME/lockfiles.py" unpaired "$dotfiles_root/global"
    assert_success
    assert_output ""
}
