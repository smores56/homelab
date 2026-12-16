#!/usr/bin/env bats
# bats file_tags=core
# The operator's session state is a declared, bounded class (features/home-state).
#
# `/var/home` is a root-filesystem path: no dataset row covers it and no quota
# bounds it, so `storage-layout.sh` names the two heaps nobody can reproduce --
# zellij's resurrection cache and its web token store -- with the bound each one
# must stay under and the capture directory under the pooled state root. The
# access check measures the rows and reports a home path a unit declares that no
# row covers; these cases drive that check, not the helpers alone.
load ../../../tests/helpers

checker=hosts/server/check.sh

# assert_check_finding <needle>: the check's output carries the finding. The
# failure names the path that went unreported, which is the defect this class
# closes: a home path the check used to ignore.
assert_check_finding() { # needle
    if [[ $output != *"$1"* ]]; then
        printf 'expected a finding for %s, got none\n' "$1" >&2
        return 1
    fi
}

# unit_dir <name> <Environment=...>: one user unit that points XDG state at a
# path. Several units in one directory are one check run.
unit_dir() { # dir name environment
    mkdir -p "$1"
    printf '[Service]\nEnvironment=%s\n' "$3" >"$1/$2.service"
}

@test "the class names the two heaps with a bound and a capture directory" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    assert_equal "$(home_state_bound_for /var/home/smores/.cache/zellij)" 2G
    assert_equal "$(home_state_capture_for /var/home/smores/.cache/zellij)" \
        /var/lib/state/home/zellij-cache
    assert_equal "$(home_state_bound_for /var/home/smores/.local/share/zellij)" 256M
    assert_equal "$(home_state_capture_for /var/home/smores/.local/share/zellij)" \
        /var/lib/state/home/zellij-tokens
}

@test "the class captures every row under the pooled state root" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    for path in "${!home_state[@]}"; do
        case $(home_state_capture_for "$path") in
            /var/lib/state/home/*) ;;
            *) printf '%s does not land under /var/lib/state/home\n' "$path" >&2; return 1 ;;
        esac
    done
}

@test "the check reports an unlisted path and refuses the paths that stay out" {
    # One check run, four home paths: an unknown cache heap is a finding, and the
    # derived and out-of-scope trees are findings that carry the reason the class
    # refuses them instead of the generic "not declared" message.
    units=$BATS_TEST_TMPDIR/units
    unit_dir "$units" rogue XDG_CACHE_HOME=%h/.cache/rogue
    unit_dir "$units" derived XDG_CACHE_HOME=%h/.local/bin
    unit_dir "$units" mise XDG_DATA_HOME=%h/.local/share/mise/shims
    unit_dir "$units" repos XDG_CACHE_HOME=%h/Repos
    run env HOME_STATE_UNITS_DIR="$units" "$checker"
    assert_check_finding "/var/home/smores/.cache/rogue is not a declared home_state path"
    assert_check_finding "/var/home/smores/.local/bin is derived from the toolchain"
    assert_check_finding "/var/home/smores/.local/share/mise/shims is derived from the toolchain"
    assert_check_finding "/var/home/smores/Repos is out of scope: the clone root is remote-backed"
}

@test "the check reports a declared path over its bound" {
    # The class has no dataset to quota, so the check measures the tree. A sparse
    # 3G file is over the 2G row without writing 3G to the test disk.
    home=$BATS_TEST_TMPDIR/home
    units=$BATS_TEST_TMPDIR/no-units
    mkdir -p "$home/.cache/zellij" "$home/.local/share/zellij" "$units"
    truncate -s 3G "$home/.cache/zellij/scrollback"
    run env HOME_STATE_ROOT="$home" HOME_STATE_UNITS_DIR="$units" "$checker"
    assert_check_finding "$home/.cache/zellij is "
    assert_check_finding "over its 2G bound"
}

@test "a listed path within its bound is allowed" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    run home_state_finding /var/home/smores/.cache/zellij 1G
    assert_success
    assert_output ""
}

@test "a path outside the operator home belongs to another class" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    run home_state_finding /var/lib/state/home/zellij-cache 1T
    assert_success
    assert_output ""
}

@test ".ssh stays out of the class with its out-of-scope reason" {
    # The runbook lane says ssh is neither captured nor restored. It is not a
    # refusal of state, so the class must not name it; the reason says which
    # decision owns it.
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    run home_state_row_for /var/home/smores/.ssh
    assert_failure
    run home_state_finding /var/home/smores/.ssh 1K
    assert_success
    assert_output --partial "out of scope"
}

@test "the capture program reads the class instead of naming the paths again" {
    # The class is the one spelling of both the source and its capture
    # directory: a program that carried either path could not follow a row added
    # to the table later.
    program=apps/materia/components/host-jobs/home-state-snapshot.sh
    run grep -nF '/var/home/smores' "$program"
    assert_failure
    run grep -nF '/var/lib/state/home/' "$program"
    assert_failure
    assert grep -qF 'for source in "${!home_state[@]}"' "$program"
    assert grep -qF 'home_state_capture_for' "$program"
}

@test "the capture copies every row into its declared directory" {
    # The test roots the class's home and capture the same way HOME_STATE_ROOT
    # roots the measured home, and stubs rsync so the copy needs no host binary.
    home=$BATS_TEST_TMPDIR/home
    capture=$BATS_TEST_TMPDIR/capture
    bin=$BATS_TEST_TMPDIR/bin
    mkdir -p "$home/.cache/zellij" "$home/.local/share/zellij" "$bin"
    printf 'session\n' >"$home/.cache/zellij/snapshot"
    printf 'tokens\n' >"$home/.local/share/zellij/tokens.db"
    cat >"$bin/rsync" <<'SH'
#!/usr/bin/env bash
set -euo pipefail
source=${@: -2:1}
target=${@: -1}
find "$target" -mindepth 1 -maxdepth 1 -exec rm -rf {} +
cp -a "$source." "$target/"
SH
    chmod +x "$bin/rsync"

    run env HOME_STATE_ROOT="$home" HOME_STATE_CAPTURE_ROOT="$capture" \
        STORAGE_LAYOUT=hosts/server/scripts/storage-layout.sh RSYNC_BIN="$bin/rsync" bash apps/materia/components/host-jobs/home-state-snapshot.sh
    assert_success
    [ -f "$capture/zellij-cache/snapshot" ]
    [ -f "$capture/zellij-tokens/tokens.db" ]

    # A second run removes what the source no longer holds, inside the target.
    rm "$home/.cache/zellij/snapshot"
    printf 'stale\n' >"$capture/zellij-cache/stale"
    run env HOME_STATE_ROOT="$home" HOME_STATE_CAPTURE_ROOT="$capture" \
        STORAGE_LAYOUT=hosts/server/scripts/storage-layout.sh RSYNC_BIN="$bin/rsync" bash apps/materia/components/host-jobs/home-state-snapshot.sh
    assert_success
    [ ! -e "$capture/zellij-cache/stale" ]
    [ -f "$capture/zellij-tokens/tokens.db" ]
}

@test "the capture unit and timer are host-jobs component resources" {
    service=apps/materia/components/host-jobs/home-state-snapshot.service
    timer=apps/materia/components/host-jobs/home-state-snapshot.timer
    assert grep -qxF 'ExecStart=/var/lib/materia/scripts/home-state-snapshot.sh' "$service"
    # The sources are written by the owner's user units, so the service orders
    # after the manager that runs them; `%h` is not a system unit's home.
    assert grep -qE '^After=.*user@1000\.service' "$service"
    assert grep -qxF 'Requires=zfs-ready@state.service' "$service"
    assert grep -qxF 'Unit=home-state-snapshot.service' "$timer"
    assert grep -qF 'Scripts = ["github-capture.sh", "state-snapshot.sh", "home-state-snapshot.sh", "tailscale-serve.sh", "tailscale-cli.sh"]' apps/materia/components/host-jobs/MANIFEST.toml
    assert grep -qF 'Service = "home-state-snapshot.timer"' apps/materia/components/host-jobs/MANIFEST.toml
    run grep -qF 'hosts/server/scripts/home-state-snapshot.sh' hosts/server/sysext/payload.tsv
    assert_failure
    run grep -qF 'home-state-snapshot.timer - - - -' hosts/server/rootfs/etc/tmpfiles.d/homelab.conf
    assert_failure
}
