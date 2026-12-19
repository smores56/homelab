# shellcheck shell=bash
# Podman stub for suites that drive a container unit; loaded after tests/helpers.bash.

# stub_podman <path>: every container these units run is `podman run` of a pinned
# image, so that is the one place a call is observable. The stub records the
# whole argv in $PODMAN_LOG when a suite sets one, writes the container id into
# --cidfile the way podman does -- that file and the container's name are the
# only handles a deadline or a stop has -- and execs the fake container's program
# with the argv the container would see, which is everything after the image
# name. PODMAN_STUB_BIN names that program; RESTIC_BIN is the older name for the
# same thing, kept because the restic suites already set it.
#
# PODMAN_STUB_ENTRYPOINT carries the --entrypoint the caller named, and every
# `-e`/`--env` is applied first, exactly as podman applies it: `name=value` sets
# it and a bare `name` passes the caller's value through. A suite with more than
# one entrypoint (a version read and the tool itself) answers both from one stub
# this way, and a suite can assert the environment a unit hands the container by
# driving the program the stub execs.
#
# A cidfile whose directory is gone is podman's own failure, so the stub fails
# there too: a runner that removed a directory another call still pointed at has
# to be caught by the test, not papered over.
stub_podman() { # <path>
	local path=$1
	mkdir -p "$(dirname -- "$path")"
	cat >"$path" <<'STUB'
#!/usr/bin/env bash
printf '%s\n' "$*" >>"${PODMAN_LOG:-/dev/null}"
case ${1:-} in
    kill) exit 0 ;;
    run) ;;
    *) printf 'podman stub: unexpected command: %s\n' "${1:-}" >&2; exit 2 ;;
esac
prev=''
for a in "$@"; do
    if [[ $prev == --cidfile ]]; then
        [[ -d ${a%/*} ]] || {
            printf 'podman stub: cidfile directory is gone: %s\n' "${a%/*}" >&2
            exit 1
        }
        printf 'stubcid\n' >"$a"
    fi
    if [[ $prev == -e || $prev == --env ]]; then export "$a"; fi
    prev=$a
done
args=("$@")
for ((i = 0; i < ${#args[@]}; i++)); do
    if [[ ${args[i]} == --entrypoint ]]; then
        export PODMAN_STUB_ENTRYPOINT=${args[i+1]}
        exec "${PODMAN_STUB_BIN:-${RESTIC_BIN:-restic}}" "${args[@]:i+3}"
    fi
done
printf 'podman stub: run without --entrypoint\n' >&2
exit 1
STUB
	chmod 0755 "$path"
}
