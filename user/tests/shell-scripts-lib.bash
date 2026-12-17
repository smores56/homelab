# shellcheck shell=bash
# Every shell script the tree ships, as "<dialect> <path>" lines: the dialect is
# the shebang's, or, for a sourced lib, the shellcheck directive on line one; a
# file with neither is POSIX sh.
# Shared by the syntax and shellcheck statics.

shell_scripts() {
    # shellcheck disable=SC2154 # dotfiles_root is tests/helpers.bash's
    for script in "$dotfiles_root"/common/.config/shell/env.sh "$dotfiles_root"/common/.config/shell/env.d/*.sh \
            "$dotfiles_root"/common/.config/shell/opencode/* \
            "$dotfiles_root"/personal/.config/shell/env.d/*.sh \
            "$dotfiles_root"/desktop-linux/.config/shell/env.d/*.sh \
            "$dotfiles_root"/common/.config/git/template/hooks/* \
            "$dotfiles_root"/work/.config/shell/env.d/*.sh \
            "$dotfiles_root"/common/.local/bin/* "$dotfiles_root"/desktop-linux/.local/bin/* \
            "$dotfiles_root"/personal/.local/bin/* "$dotfiles_root"/desktop-macos/.local/bin/* \
            "$dotfiles_root"/desktop-macos/.config/shell/env.d/*.sh \
            "$dotfiles_root"/work/.local/share/gh/extensions/*/gh-* \
            "$dotfiles_root"/work/.local/bin/* "$dotfiles_root"/work/.claude/hooks/* \
            "$dotfiles_root"/scripts/*.sh "$dotfiles_root"/tests/*.sh "$dotfiles_root"/tests/*.bash \
            "$dotfiles_root"/.githooks/*; do
        [ -f "$script" ] || continue
        case $(head -n 1 "$script") in
            *python*) ;;
            *bash*) printf 'bash %s\n' "$script" ;;
            *) printf 'sh %s\n' "$script" ;;
        esac
    done
}
