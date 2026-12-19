#!/usr/bin/env bats
# bats file_tags=core
# Podman's own unit generator over the repo's Quadlets (SDLC #1246): the
# generator is the only authority on what a Quadlet file may say.
#
# `Umask=` in a `[Container]` group is a key podman's `[Container]` group learned
# in 6.0 and the image ships 5.6, so the generator stopped on both of the
# Quadlets that carried it with `unsupported key 'Umask' in group 'Container'`
# and exited 1. A generator that fails is not one Quadlet missing: every unit the
# generator would have written is gone, which took Immich, Syncthing and the
# agents down with the two files that were wrong. No grep in the other suites can
# see that -- a key is only wrong to the binary that carries the key set -- so
# this runs the generator and reads what it says.
#
# The generator is the one the host has: the key set moves with podman, and no
# table in the tree can stand in for it.
#
#   bats hosts/server/tests/app-quadlets-generator.bats
load ../../../tests/helpers

load ../../../tests/helpers-register
quadlet_dir=hosts/server/units/quadlet
component_dir=apps/materia/components
shopt -s nullglob
quadlets=("$quadlet_dir"/*.container "$quadlet_dir"/*.network \
    "$component_dir"/*/*.container "$component_dir"/*/*.network)
networks=("$quadlet_dir"/*.network "$component_dir"/*/*.network)
shopt -u nullglob

# Podman installs one binary and symlinks systemd's generator name at it, so a
# host may answer to either path.
quadlet_generator() {
    local candidate
    for candidate in \
        /usr/libexec/podman/quadlet \
        /usr/lib/systemd/system-generators/podman-system-generator; do
        if [[ -x $candidate ]]; then
            printf '%s\n' "$candidate"
            return 0
        fi
    done
    return 1
}

# The generator resolves a container's `Network=` against the Quadlet files in
# the same source directory, so a lone container cannot be converted at all
# ("requested Quadlet unit agent-local.network was not found"). The directory
# therefore carries every network beside the file under test and nothing else:
# the component's own Quadlets live in their component directories, and a
# second file's error would be reported against this one.
generates() { # quadlet file
    local file=$1 name=${1##*/} dir=$BATS_TEST_TMPDIR/units out=$BATS_TEST_TMPDIR/out
    install -d "$dir" "$out"
    cp "$file" "$dir/$name"
    case $name in
        *.network) ;;
        *) cp "${networks[@]}" "$dir/" ;;
    esac

    # QUADLET_UNIT_DIRS is the generator's documented knob for the source
    # directory, and it replaces the default ones, so this run sees these files.
    run env QUADLET_UNIT_DIRS="$dir" "$generator" "$out"
    assert_success
    refute_output --partial 'unsupported key'
    refute_output --partial 'processing encountered some errors'
    # A generator that ignored the knob would convert nothing and answer 0,
    # which must not read as a pass.
    assert [ -n "$(ls -A "$out")" ]
}

generator=$(quadlet_generator || true)

if [[ -n $generator ]]; then
    for _file in "${quadlets[@]}"; do
        register "podman's generator converts $_file" generates "$_file"
    done
else
    # Reported as skipped, not omitted: a host without the binary has not
    # proved the key set, and must not look like one that did.
    for _file in "${quadlets[@]}"; do
        register_skip "podman's generator converts $_file" \
            'no podman quadlet generator on this host'
    done
fi
unset _file
