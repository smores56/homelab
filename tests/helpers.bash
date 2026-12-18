# shellcheck shell=bash
# Sourced by every .bats file: the checkout the scripts run against, the pinned
# assertion libraries, and the table helper a suite needs.

# `load` may hand over a bare name, so fall back to the test's own dir.
helpers_dir=$(dirname -- "${BASH_SOURCE[0]}")
case $helpers_dir in /*) ;; *) helpers_dir=$BATS_TEST_DIRNAME ;; esac
# A hermetic Pants target sets CHROOT={chroot} and workdir="/": the checkout is
# materialized at the sandbox root rather than resolved from the test's parent.
# Outside a sandbox it stays the directory above tests/.
# shellcheck disable=SC2034 # the suites read it
if [[ -n ${CHROOT:-} ]]; then
	repo_root=$CHROOT
else
	repo_root=$(CDPATH='' cd -- "$helpers_dir/.." && pwd -P)
fi

# The shared packages are imported by name, the way every consumer names them:
# a suite puts infra/lib/python on the path, exactly as an image's program resolves the
# installed package.
PYTHONPATH="$repo_root/infra/lib/python${PYTHONPATH:+:$PYTHONPATH}"
export PYTHONPATH

# bats searches only $BATS_LIB_PATH, which defaults to /usr/lib/bats: no root
# here, and the same path on every host. Assigned, never appended: an inherited
# entry could shadow the pinned library. A sandbox target sets BATS_LIB_DEST to
# its declared vendored copy, or falls back to tests/vendor/bats when only
# CHROOT is set; infra/scripts/install-ci-tools.sh fills the host location.
if [[ -n ${BATS_LIB_DEST:-} ]]; then
	BATS_LIB_PATH=$BATS_LIB_DEST
elif [[ -n ${CHROOT:-} ]]; then
	BATS_LIB_PATH=$repo_root/tests/vendor/bats
else
	BATS_LIB_PATH=${XDG_DATA_HOME:-$HOME/.local/share}/bats
fi
export BATS_LIB_PATH
bats_load_library bats-support
bats_load_library bats-assert

# The suites exercise scripts that expect the checkout as their cwd.
cd "$repo_root" || return 1

# assert_contains <haystack> <needle>: for output a suite captured itself
# (assert_output reads only `$output`, which `run` fills).
assert_contains() {
	if [[ $1 != *"$2"* ]]; then
		printf 'missing %q in:\n%s\n' "$2" "$1" >&2
		return 1
	fi
}

# The retired agent framework's name must not return to the tracked tree. The
# bracketed pattern keeps the assertion from matching its own source, and git
# grep keeps untracked caches (`.venv`, `node_modules`) out. Both the lint and
# docs suites call this so a script or a runbook edit is covered.
assert_no_retired_agent_brand() {
	run git grep -i -n 'h[e]rmes' -- . ':(exclude)user/**'
	assert_output ""
}

# machine_files <pathspec>...: the tracked paths the machine domains own.
# `user/` is the human-interactive domain imported from dotfiles; it has its own
# gate and its own CI, so a repository-wide machine scan must not read it.
machine_files() {
	git -C "$repo_root" ls-files -- "$@" ':(exclude)user/**'
}

# count_in <file> <pattern>: how many lines carry the pattern. A file the subject
# never wrote is zero calls, not a reader error.
count_in() {
	local n
	n=$(grep -c -- "$2" "$1" 2>/dev/null) || n=${n:-0}
	printf '%s\n' "${n:-0}"
}

# expect_failure [<detail file>]: the last run failed. The run's own output is
# carried into the failure, or the file it wrote its streams to, so a run that
# failed for a reason the assertion did not expect shows that reason rather than
# only its exit code. `rc` and `out` are what a suite's driver set.
# shellcheck disable=SC2154
expect_failure() {
	((rc != 0)) && return 0
	if [[ -n ${1:-} ]]; then
		cat "$1" >&2 || true
	else
		printf '%s\n' "$out" >&2
	fi
	return 1
}

# register <description> <command...>: a @test a suite generates in a loop —
# bats only understands a literal `@test`. The tag is read from the file's own
# `# bats file_tags=` line: suites live beside the package they own, so a path
# no longer says which gate runs them. Reading the file is a builtin loop, not a
# subprocess: every test of every file re-runs its registration loops.
register() {
	local line
	tag=lint
	while IFS= read -r line; do
		case $line in
		'# bats file_tags='*)
			tag=${line#*file_tags=}
			tag=${tag%% *}
			break
			;;
		esac
	done <"$BATS_TEST_FILENAME"
	bats_test_function --tags "$tag" --description "$1" -- "${@:2}"
}

# bats identifies a test by its command and arguments, so both must be unique:
# the description travels as an argument for that reason.
bats_skip() { skip "$2"; }

# register_skip <description> <reason>: a test this host cannot run. It is
# reported as skipped rather than omitted, so a closed host gate is visible and
# never mistaken for a proof.
register_skip() { register "$1" bats_skip "$1" "$2"; }

# render_plane <host> <outdir>: the boot-plane units are rendered into the image
# from infra/lib/systemd/units/ and that host's facts, so a suite that asserts on one
# renders it the same way instead of grepping a copy the tree no longer holds.
render_plane() {
	python3 infra/lib/systemd/render-units.py --facts "infra/lib/hosts.d/$1.env" \
		--templates infra/lib/systemd/units --out "$2"
}

# verify_systemd_units <unit>...: run systemd-analyze verify in a private root.
# The generated backup oneshots name host-only commands such as /usr/sbin/zfs,
# and newer systemd-analyze checks every Exec path against the host root, so CI
# would fail for a package it does not install. The root holds stubs for the
# host commands the generated units are allowed to name; any other path still
# fails.
verify_systemd_units() {
	local root=$BATS_TEST_TMPDIR/systemd-verify path unit
	local -a units=()
	rm -rf "$root"
	mkdir -p "$root/etc/systemd/system"
	for path in /usr/bin/caddy /usr/bin/env /usr/bin/install /usr/sbin/zfs; do
		mkdir -p "$root${path%/*}"
		: >"$root$path"
		chmod 0755 "$root$path"
	done
	for unit in "$@"; do
		cp "$unit" "$root/etc/systemd/system/${unit##*/}"
		units+=("${unit##*/}")
	done
	systemd-analyze verify --root="$root" --recursive-errors=no "${units[@]}"
}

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
