# shellcheck shell=bash
# Boot-plane rendering and unit verification; loaded after tests/helpers.bash.

# render_plane <host> <outdir>: the boot-plane units are rendered into the image
# from infra/lib/systemd/units/ and that host's facts, so a suite that asserts on one
# renders it the same way instead of grepping a copy the tree no longer holds.
render_plane() {
	python3 infra/lib/systemd/render-units.py --facts "infra/lib/hosts.d/$1.env" \
		--templates infra/lib/systemd/units --out "$2"
}

# verify_systemd_units <unit>...: run systemd-analyze verify in a private root.
# The backup oneshots name host-only commands such as /usr/sbin/zfs, and newer
# systemd-analyze checks every Exec path against the host root, so CI would
# fail for a package it does not install. The root holds stubs for the host
# commands the component units are allowed to name; any other path still fails.
verify_systemd_units() {
	local root=$BATS_TEST_TMPDIR/systemd-verify path unit
	local -a units=()
	rm -rf "$root"
	mkdir -p "$root/etc/systemd/system"
	for path in /usr/bin/caddy /usr/bin/copyparty /usr/bin/env /usr/bin/install /usr/bin/podman \
		/usr/bin/systemd-tmpfiles \
		/usr/libexec/recovery /usr/sbin/zfs \
		/var/lib/materia/scripts/assistant-opencode-update.sh \
		/var/lib/materia/scripts/caddy-apply.sh \
		/var/lib/materia/scripts/github-capture.sh \
		/var/lib/materia/scripts/home-state-snapshot.sh \
		/var/lib/materia/scripts/immich-dump.sh \
		/var/lib/materia/scripts/state-snapshot.sh \
		/var/lib/materia/scripts/tailscale-serve.sh; do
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
