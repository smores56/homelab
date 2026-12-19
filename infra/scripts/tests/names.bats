#!/usr/bin/env bats
# bats file_tags=fleet
# The four naming buckets (docs/conventions.md), and the ratchet that lets the
# names which predate them disappear one task at a time.
#
#   bats infra/scripts/tests/names.bats
#
# Each violation is asserted against a tree of its own: the real allowlist is the
# tree's, and every row in it is present by construction, so a violation written
# into the checkout would have to be allowlisted to pass. The fixture carries the
# checker itself, so the suite drives the program the gate runs.
load ../../../tests/helpers

checker=infra/scripts/check/names.sh

track() { # <dir> [message]: everything written since the last call is one commit
    git -C "$1" add -A
    git -C "$1" -c user.name=t -c user.email=t@t commit -qm "${2:-base}"
}

fixture() { # <dir>: a repository with the checker, its list, and one row in both
    local dir=$1
    mkdir -p "$dir/infra/scripts/check" "$dir/hosts/server/units/systemd" \
        "$dir/hosts/edge/rootfs/usr/lib/systemd/system" "$dir/infra/lib/systemd/units"
    cp infra/scripts/check/names.sh infra/scripts/check/lib.sh infra/scripts/check/names.shadow \
        "$dir/infra/scripts/check/"
    printf '# the one name this fixture already has\nsmortress-legacy.service\tT4 the fixture row\n' \
        >"$dir/infra/scripts/check/names.allowlist"
    printf '[Unit]\nDescription=the server pool\n' \
        >"$dir/hosts/server/units/systemd/zpool.service"
    printf '[Unit]\nDescription=a name the rule already retired\n' \
        >"$dir/hosts/server/units/systemd/smortress-legacy.service"
    git -C "$dir" init -q
    track "$dir"
}

run_check() { # <dir>: the checker, from inside the tree it was copied into
    run bash "$1/infra/scripts/check/names.sh"
}

@test "the tree as committed carries no identity name in a unit or a path" {
    run bash "$checker"
    assert_success
    refute_output --partial 'FAIL'
    assert_output --partial 'checks, 0 problems'
}

@test "the checker is tracked as an executable" {
    run git ls-files -s "$checker"
    assert_output --partial '100755'
}

@test "a tree whose one allowlisted name is present passes" {
    dir=$BATS_TEST_TMPDIR/pass
    fixture "$dir"
    run_check "$dir"
    assert_success
    assert_output --partial 'checks, 0 problems'
}

# The ratchet, which is what lets this land before the renames do: a row is a
# rename a later task owes, and a row nobody removed after the rename fails here
# naming the task, rather than sitting in the list as a name the tree no longer
# has.
@test "an allowlist row whose name is gone fails, naming the task" {
    dir=$BATS_TEST_TMPDIR/gone
    fixture "$dir"
    rm "$dir/hosts/server/units/systemd/smortress-legacy.service"
    track "$dir" gone
    run_check "$dir"
    assert_failure
    assert_output --partial 'are gone: delete the row'
    assert_output --partial 'smortress-legacy.service (T4 the fixture row)'
}

@test "an allowlist row with no task fails" {
    dir=$BATS_TEST_TMPDIR/row
    fixture "$dir"
    printf '# the one name this fixture already has\nsmortress-legacy.service\n' \
        >"$dir/infra/scripts/check/names.allowlist"
    track "$dir" row
    run_check "$dir"
    assert_failure
    assert_output --partial 'a row is <name> TAB <task>'
}

@test "an allowlist that is not sorted fails" {
    dir=$BATS_TEST_TMPDIR/order
    fixture "$dir"
    printf '[Unit]\nDescription=the other legacy name\n' \
        >"$dir/hosts/server/units/systemd/zpool.service"
    printf '# out of order on purpose\nzpool.service\tT4 the later row\nsmortress-legacy.service\tT4 the fixture row\n' \
        >"$dir/infra/scripts/check/names.allowlist"
    track "$dir" order
    run_check "$dir"
    assert_failure
    assert_output --partial 'the allowlist is sorted'
}

# The list itself is gone: no name predates the rule, so the tree ships no file
# and a missing file is zero legacy names rather than a check that skipped the
# question. The row mechanism stays for a later rename to ratchet with.
@test "the tree ships no allowlist and passes without one" {
    run git ls-files infra/scripts/check/names.allowlist
    assert_output ''
    run bash "$checker"
    assert_success
    assert_output --partial 'no infra/scripts/check/names.allowlist'
}

# And no file is not no rule: the legacy name a tree carries is still the one
# the rules judge.
@test "a tree with no allowlist still fails the legacy name it carries" {
    dir=$BATS_TEST_TMPDIR/no-list
    fixture "$dir"
    rm "$dir/infra/scripts/check/names.allowlist"
    track "$dir" no-list
    run_check "$dir"
    assert_failure
    assert_output --partial 'carries a host identity'
    assert_output --partial 'smortress-legacy.service'
}

# A unit exists on one host, so an identity token in its name is characters of a
# fact the reader already has.
@test "a new unit carrying an identity name fails" {
    dir=$BATS_TEST_TMPDIR/prefix
    fixture "$dir"
    printf '[Unit]\nDescription=a fresh prefixed name\n' \
        >"$dir/hosts/server/units/systemd/smortress-zpool-guard.service"
    track "$dir" prefix
    run_check "$dir"
    assert_failure
    assert_output --partial 'carries a host identity'
    assert_output --partial 'smortress-zpool-guard.service'
}

# The token is judged on a word boundary, not as a prefix, and a template is
# judged by the unit name it renders to -- the template's own basename.
@test "a template whose own name carries an identity token fails" {
    dir=$BATS_TEST_TMPDIR/template
    fixture "$dir"
    printf '[Unit]\nDescription=the firewall a host inherits\n' \
        >"$dir/infra/lib/systemd/units/firewall-smortress.service.in"
    track "$dir" template
    run_check "$dir"
    assert_failure
    assert_output --partial 'carries a host identity'
    assert_output --partial 'firewall-smortress.service'
}

# A unit is a unit wherever the host's layout puts it, so a copy nested in a tree
# this file does not know is still judged by its name and still scanned for
# another host's identity.
@test "a nested unit copy is judged where it sits" {
    dir=$BATS_TEST_TMPDIR/nested
    fixture "$dir"
    mkdir -p "$dir/hosts/server/rootfs/usr/local/lib/systemd/system"
    printf '[Unit]\nDescription=a nested copy\nAfter=smoresnet-recovery.service\n' \
        >"$dir/hosts/server/rootfs/usr/local/lib/systemd/system/smortress-nested.service"
    track "$dir" nested
    run_check "$dir"
    assert_failure
    assert_output --partial 'carries a host identity'
    assert_output --partial 'smortress-nested.service'
    assert_output --partial 'names another host'
    assert_output --partial 'names smoresnet'
}

# And one name is one body however deeply the second copy sits.
@test "a nested copy of another tree's unit is still a second body" {
    dir=$BATS_TEST_TMPDIR/nested-shared
    fixture "$dir"
    printf '[Unit]\nDescription=the firewall zones\n' \
        >"$dir/hosts/server/units/systemd/firewall-zones.service"
    mkdir -p "$dir/hosts/edge/rootfs/usr/local/lib/systemd/system"
    printf '[Unit]\nDescription=the firewall zones\n' \
        >"$dir/hosts/edge/rootfs/usr/local/lib/systemd/system/firewall-zones.service"
    track "$dir" nested-shared
    run_check "$dir"
    assert_failure
    assert_output --partial 'one unit name is one body'
    assert_output --partial 'firewall-zones.service'
}

# And the same name in another host's unit is the way one machine starts or pages
# for another: it reads as prose until the day it fires, so there is no
# allowance for it.
@test "a unit that names another host fails" {
    dir=$BATS_TEST_TMPDIR/foreign
    fixture "$dir"
    printf '[Unit]\nDescription=the server pool\nAfter=smoresnet-recovery.service\n' \
        >"$dir/hosts/server/units/systemd/zpool.service"
    track "$dir" foreign
    run_check "$dir"
    assert_failure
    assert_output --partial 'names another host'
    assert_output --partial 'names smoresnet'
}

# A comment is prose about the estate, and the taxonomy allows the identity name
# there: a unit explaining which host it replaced must be able to say so.
@test "a comment naming another host passes" {
    dir=$BATS_TEST_TMPDIR/comment
    fixture "$dir"
    printf '[Unit]\n# what smoresnet-recovery.service used to do on this host\nDescription=the server pool\n' \
        >"$dir/hosts/server/units/systemd/zpool.service"
    track "$dir" comment
    run_check "$dir"
    assert_success
}

# /usr/share, /usr/libexec, /usr/lib/systemd, /etc, /run and /var/lib are where an
# image and its operator meet.
@test "a path literal under /usr/share carrying an identity token fails" {
    dir=$BATS_TEST_TMPDIR/path
    fixture "$dir"
    mkdir -p "$dir/infra/scripts"
    printf 'install -D -m 0644 policy.json /usr/share/smoresnet/policy.json\n' \
        >"$dir/infra/scripts/install-policy.sh"
    track "$dir" path
    run_check "$dir"
    assert_failure
    assert_output --partial 'carries a host identity'
    assert_output --partial '/usr/share/smoresnet'
}

# A checked-in Pants BUILD manifest repeats tracked source paths as target
# inputs; it is not a path literal in a script or unit, so it is not judged.
@test "a checked-in BUILD manifest naming a source path is not a path literal" {
    dir=$BATS_TEST_TMPDIR/build
    fixture "$dir"
    mkdir -p "$dir/hosts"
    printf 'files(name="f", sources=["server/rootfs/etc/sysctl.d/90-smortress.conf"])\n' \
        >"$dir/hosts/BUILD"
    track "$dir" build
    run_check "$dir"
    assert_success
    assert_output --partial 'checks, 0 problems'
}

# The program root and the unit root are the same namespace as the four roots
# above: an installed binary or unit named by the identity is the same debt.
@test "a path literal under /usr/libexec or /usr/lib/systemd is judged" {
    dir=$BATS_TEST_TMPDIR/roots
    fixture "$dir"
    mkdir -p "$dir/infra/scripts"
    printf 'install -D -m 0755 caddy-apply /usr/libexec/smoresnet-caddy-apply\n' \
        >"$dir/infra/scripts/install-caddy.sh"
    printf 'COPY app.service /usr/lib/systemd/system/smortress-app.service\n' \
        >>"$dir/infra/scripts/install-caddy.sh"
    track "$dir" roots
    run_check "$dir"
    assert_failure
    assert_output --partial '/usr/libexec/smoresnet-caddy-apply'
    assert_output --partial '/usr/lib/systemd/system/smortress-app.service'
}

# A role name belongs to the artefact that must differ per host, so a name inside
# an image is not one -- the image is already that host's.
@test "a unit named by role fails" {
    dir=$BATS_TEST_TMPDIR/role-unit
    fixture "$dir"
    printf '[Unit]\nDescription=the nightly backup\n' \
        >"$dir/hosts/server/units/systemd/server-backup.service"
    track "$dir" role-unit
    run_check "$dir"
    assert_failure
    assert_output --partial 'prefixed by a role'
    assert_output --partial 'server-backup.service'
}

# The tang tree is a role too, so its units are judged by the same rule.
@test "a tang unit named by role fails" {
    dir=$BATS_TEST_TMPDIR/role-tang
    fixture "$dir"
    mkdir -p "$dir/hosts/tang/rootfs/usr/lib/systemd/system"
    printf '[Unit]\nDescription=the weekly update window\n' \
        >"$dir/hosts/tang/rootfs/usr/lib/systemd/system/tang-update.service"
    track "$dir" role-tang
    run_check "$dir"
    assert_failure
    assert_output --partial 'prefixed by a role'
    assert_output --partial 'tang-update.service'
}

# The same rule one level down: a path component that starts with a role token is
# a role name in an image path.
@test "a path component starting with a role fails" {
    dir=$BATS_TEST_TMPDIR/role-path
    fixture "$dir"
    mkdir -p "$dir/infra/scripts"
    printf 'install -D -m 0644 apps.json /usr/share/server-apps/apps.json\n' \
        >"$dir/infra/scripts/install-apps.sh"
    track "$dir" role-path
    run_check "$dir"
    assert_failure
    assert_output --partial 'prefixed by a role'
    assert_output --partial '/usr/share/server-apps'
}

# The role bucket owns the artefact that must differ per host, and the sysext
# asset is one: the image, the previous copy the updater keeps as its rollback
# and the release it downloads carry the role on purpose. The name beside them
# is still judged -- only those exact shapes are the bucket.
@test "the sysext asset, its previous copy and its release are role locations" {
    dir=$BATS_TEST_TMPDIR/role-asset
    fixture "$dir"
    mkdir -p "$dir/infra/scripts"
    cat >"$dir/infra/scripts/sysext.sh" <<'EOF'
install -m 0644 raw /var/lib/extensions/server.sysext.raw
cp /var/lib/extensions/server.sysext.raw /var/lib/extensions/server.sysext.raw.prev
install -D -m 0644 raw /run/build/baseline/edge.sysext.raw
install -d /var/lib/extensions/sysext-laptop-latest
EOF
    track "$dir" role-asset
    run_check "$dir"
    assert_success
    assert_output --partial 'checks, 0 problems'
    printf 'install -m 0644 raw /var/lib/extensions/server-apps.sysext.raw\n' \
        >"$dir/infra/scripts/sysext.sh"
    track "$dir" role-asset-sibling
    run_check "$dir"
    assert_failure
    assert_output --partial 'prefixed by a role'
    assert_output --partial '/var/lib/extensions/server-apps.sysext.raw'
}

# A migration step is an instruction about the state a previous image left, so
# the names it quotes are history: the marker exempts the fence that follows it,
# and the same step written without one is a live name and fails.
@test "a marked migration block is not judged, and the same block unmarked is" {
    dir=$BATS_TEST_TMPDIR/legacy
    fixture "$dir"
    printf '<!-- names:legacy -->\n```sh\nsudo mv /etc/smortress/. /etc/homelab/\n```\n' \
        >"$dir/migrate.md"
    track "$dir" marked
    run_check "$dir"
    assert_success
    assert_output --partial 'inside a marked migration block'
    printf 'The old tree moves:\n\n```sh\nsudo mv /etc/smortress/. /etc/homelab/\n```\n' \
        >"$dir/migrate.md"
    track "$dir" unmarked
    run_check "$dir"
    assert_failure
    assert_output --partial '/etc/smortress'
}

# A directory directive is a path every program on the host reads, so the
# machine's name in it is the identity in the one namespace where no reader
# already knows which host it is on.
@test "a directory directive carrying an identity token fails" {
    dir=$BATS_TEST_TMPDIR/runtime-directory
    fixture "$dir"
    printf '[Service]\nRuntimeDirectory=smortress-deploy\n' \
        >"$dir/hosts/server/units/systemd/zpool.service"
    track "$dir" runtime-directory
    run_check "$dir"
    assert_failure
    assert_output --partial 'no directory a unit asks systemd for carries a host identity'
    assert_output --partial 'smortress-deploy'
}

# The `:mode` suffix is a permission and the `%t/` form is the same directory
# written from the unit's side, so a type name passes through both.
@test "a directory directive named by type, with a mode, passes" {
    dir=$BATS_TEST_TMPDIR/runtime-type
    fixture "$dir"
    printf '[Service]\nRuntimeDirectory=deploy:0755\nEnvironment=TOKEN_FILE=%%t/deploy/token\n' \
        >"$dir/hosts/server/units/systemd/zpool.service"
    track "$dir" runtime-type
    run_check "$dir"
    assert_success
    assert_output --partial 'checks, 0 problems'
}

# The specifier path is judged on its own: a clean directive value is no cover
# for an identity name in the `%t/` form of the same directory.
@test "a specifier path carrying an identity token fails" {
    dir=$BATS_TEST_TMPDIR/specifier
    fixture "$dir"
    printf '[Service]\nRuntimeDirectory=deploy\nEnvironment=TOKEN_FILE=%%t/deploy-smortress/token\n' \
        >"$dir/hosts/server/units/systemd/zpool.service"
    track "$dir" specifier
    run_check "$dir"
    assert_failure
    assert_output --partial 'no directory a unit asks systemd for carries a host identity'
    assert_output --partial '%t/deploy-smortress'
}

# `ContainerName=` is the name the host types, so the machine is its namespace
# too.
@test "a container named with an identity token fails" {
    dir=$BATS_TEST_TMPDIR/container
    fixture "$dir"
    mkdir -p "$dir/hosts/server/units/quadlet"
    printf '[Container]\nImage=localhost/app\nContainerName=smortress-app\n' \
        >"$dir/hosts/server/units/quadlet/app.container"
    track "$dir" container
    run_check "$dir"
    assert_failure
    assert_output --partial 'container carries a host identity'
    assert_output --partial 'smortress-app'
}

# One name is one body: two trees installing the same unit name is two answers a
# reader cannot tell apart, and the renderer is the one legitimate shared name.
@test "the same unit in two host trees fails unless it is rendered" {
    dir=$BATS_TEST_TMPDIR/shared
    fixture "$dir"
    printf '[Unit]\nDescription=the firewall zones\n' \
        >"$dir/hosts/server/units/systemd/firewall-zones.service"
    printf '[Unit]\nDescription=the firewall zones\n' \
        >"$dir/hosts/edge/rootfs/usr/lib/systemd/system/firewall-zones.service"
    track "$dir" shared
    run_check "$dir"
    assert_failure
    assert_output --partial 'one unit name is one body'
    printf '[Unit]\nDescription=the firewall zones for {{TS_HOSTNAME}}\n' \
        >"$dir/infra/lib/systemd/units/firewall-zones.service.in"
    track "$dir" rendered
    # The template is the one body, so the two committed files are now copies of a
    # rendered unit rather than a shared name: the tree has to lose both.
    run_check "$dir"
    assert_failure
    assert_output --partial 'installs a copy of a rendered unit'
    rm "$dir/hosts/server/units/systemd/firewall-zones.service" \
        "$dir/hosts/edge/rootfs/usr/lib/systemd/system/firewall-zones.service"
    track "$dir" template-only
    run_check "$dir"
    assert_success
}

# The template is the one body for that name, so a committed copy under a host
# tree is the second body whichever layout holds it: lib-drift.sh compares the two
# layouts it knows, and this reads the name.
@test "a host tree installing a file a template renders fails" {
    dir=$BATS_TEST_TMPDIR/copy
    fixture "$dir"
    printf '[Unit]\nDescription=the firewall zones\n' \
        >"$dir/infra/lib/systemd/units/firewall-zones.service.in"
    track "$dir" template
    run_check "$dir"
    assert_success
    mkdir -p "$dir/hosts/edge/rootfs/usr/local/lib/systemd"
    printf '[Unit]\nDescription=the firewall zones\n' \
        >"$dir/hosts/edge/rootfs/usr/local/lib/systemd/firewall-zones.service"
    track "$dir" copy
    run_check "$dir"
    assert_failure
    assert_output --partial 'installs a copy of a rendered unit'
    assert_output --partial 'firewall-zones.service'
}

# The laptop runs this homelab image and a dotfiles session, and the shared name is
# the one shape that can collide between the layers.
@test "a unit whose name the layer above owns fails" {
    dir=$BATS_TEST_TMPDIR/shadow
    fixture "$dir"
    printf '[Unit]\nDescription=a name dotfiles already owns\n' \
        >"$dir/hosts/server/units/systemd/ssh-agent.service"
    track "$dir" shadow
    run_check "$dir"
    assert_failure
    assert_output --partial 'shadows an upstream or dotfiles unit'
    assert_output --partial 'ssh-agent.service'
}

# The same rule for the base image: every host runs its upstream units, so a
# host unit of one of those names replaces one a reader cannot see.
@test "a host unit of an upstream unit's name fails" {
    dir=$BATS_TEST_TMPDIR/upstream
    fixture "$dir"
    printf '[Unit]\nDescription=the firewall daemon\n' \
        >"$dir/hosts/server/units/systemd/firewalld.service"
    track "$dir" upstream
    run_check "$dir"
    assert_failure
    assert_output --partial 'shadows an upstream or dotfiles unit'
    assert_output --partial 'firewalld.service'
}

# A row's second column is the host tree that replaces the name on purpose, so
# the vendored tarball's missing unit is the tang tree's answer and not a debt:
# the same name installed by another tree is still two bodies for one name.
@test "a unit a host tree replaces on purpose passes in that tree" {
    dir=$BATS_TEST_TMPDIR/replaced
    fixture "$dir"
    mkdir -p "$dir/hosts/tang/rootfs/usr/lib/systemd/system"
    printf '[Unit]\nDescription=the tailscale daemon\n' \
        >"$dir/hosts/tang/rootfs/usr/lib/systemd/system/tailscaled.service"
    track "$dir" replaced
    run_check "$dir"
    assert_success
    assert_output --partial 'checks, 0 problems'
}

@test "the same name installed by another tree still fails" {
    dir=$BATS_TEST_TMPDIR/replaced-elsewhere
    fixture "$dir"
    printf '[Unit]\nDescription=the tailscale daemon\n' \
        >"$dir/hosts/server/units/systemd/tailscaled.service"
    track "$dir" replaced-elsewhere
    run_check "$dir"
    assert_failure
    assert_output --partial 'shadows an upstream or dotfiles unit'
    assert_output --partial 'tailscaled.service'
}

# The list is static by design: the check may not read a dotfiles checkout or a
# base image, so the names it refuses are written in the repository and CI needs
# nothing else to hold them.
@test "the shadow list is a static file in this repository" {
    run git ls-files infra/scripts/check/names.shadow
    assert_output 'infra/scripts/check/names.shadow'
    # Rows are names a layer above owns, never a path into that layer, and the
    # only column a row may carry is the host tree that replaces the name on
    # purpose: the file has to be enough on its own for CI to hold the rule.
    run awk -F'\t' '
        /^[[:space:]]*(#|$)/ { next }
        NF > 2 || (NF == 2 && $2 !~ /^hosts\/[a-z]+$/) { print }
    ' infra/scripts/check/names.shadow
    assert_output ''
}

# The role rule is limited to unambiguous shapes: a name that ends in a role is a
# type name, and a clean tree still passes with one in it.
@test "a type name that ends in a role passes" {
    dir=$BATS_TEST_TMPDIR/negative
    fixture "$dir"
    mkdir -p "$dir/hosts/server/units/quadlet"
    printf '[Container]\nImage=localhost/immich\nContainerName=immich-server\n' \
        >"$dir/hosts/server/units/quadlet/immich-server.container"
    track "$dir" negative
    run_check "$dir"
    assert_success
    refute_output --partial 'FAIL'
    assert_output --partial 'checks, 0 problems'
}
