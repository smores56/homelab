#!/usr/bin/env bats
# The canonical policy passes its own check, and every checkout that vendors a
# copy carries the same bytes. A missing sibling checkout is skipped: this test
# must pass on a lone clone too.
load helpers

@test "the canonical policy passes and every vendored copy is byte-identical" {
    run python3 "$dotfiles_root/scripts/sops-policy.py" check --repo "$dotfiles_root"
    assert_success

    repo_root=$(git -C "$dotfiles_root" rev-parse --show-toplevel)
    differing=''
    for repo in "${HOMELAB_REPO:-$repo_root}" \
        "${HOMELAB_APPS_REPO:-$HOME/Repos/github.com/smores56/homelab-apps}"; do
        copy=$(find "$repo/infra/scripts" -maxdepth 1 -type f -name 'sops-policy.py' -print -quit 2>/dev/null || true)
        [ -n "$copy" ] || continue
        cmp -s "$dotfiles_root/scripts/sops-policy.py" "$copy" || differing="$differing $copy"
    done
    assert_equal "$differing" ""
}

@test "a tracked symlink to a missing target is not read" {
    repo=$BATS_TEST_TMPDIR/repo
    mkdir -p "$repo/hosts/laptop/rootfs/etc/greetd"
    git -C "$repo" init -q
    # An image's /etc link points at /usr/share, which exists only after a merge.
    ln -s /usr/share/greetd/config.toml "$repo/hosts/laptop/rootfs/etc/greetd/config.toml"
    python3 "$dotfiles_root/scripts/sops-policy.py" render --profile platform --out "$repo/.sops.yaml"
    git -C "$repo" add .

    run python3 "$dotfiles_root/scripts/sops-policy.py" check --repo "$repo"
    assert_success
}
