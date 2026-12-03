#!/usr/bin/env bats
# bats file_tags=image
# The renderer is the only place a host's platform unit text is produced, so a
# value the facts do not supply, a token it does not know, or shell syntax it
# would have to expand has to fail the build rather than ship.
#
#   bats tests/image/plane-render.bats
load ../helpers

# fixture: a private copy of the renderer, one host's facts and the templates,
# so each case can break exactly one rule.
fixture() {
	tmp=$BATS_TEST_TMPDIR/tree
	mkdir -p "$tmp/units"
	cp lib/systemd/render-units.py "$tmp/"
	cp lib/hosts.d/edge.env "$tmp/edge.env"
	cp lib/systemd/units/*.in "$tmp/units/"
	printf '%s\n' "$tmp"
}

@test "the renderer writes the host's prefixed names" {
	out=$BATS_TEST_TMPDIR/out
	run python3 lib/systemd/render-units.py --facts lib/hosts.d/edge.env \
		--templates lib/systemd/units --out "$out"
	assert_success
	assert [ -f "$out/smoresnet-page@.service" ]
	assert grep -qxF 'ExecStart=/usr/libexec/deploy-page %i' "$out/smoresnet-page@.service"
	assert grep -qxF 'Environment=DEPLOY_PING_SECRET=/etc/smoresnet/notifications.yaml' "$out/smoresnet-page@.service"
}

# Rendering the same body for both hosts is the point of the change: what differs
# between the two files is exactly the values the facts declare, and nothing else.
@test "the plane differs only in the values a host supplies" {
	for host in server edge; do
		python3 lib/systemd/render-units.py --facts "lib/hosts.d/$host.env" \
			--templates lib/systemd/units --out "$BATS_TEST_TMPDIR/$host"
	done
	run diff "$BATS_TEST_TMPDIR/server/smortress-page@.service" \
		"$BATS_TEST_TMPDIR/edge/smoresnet-page@.service"
	assert_output --partial 'DEPLOY_PING_SECRET='
	# One pair per fact that differs between the hosts: the check key and the
	# document each host stages.
	assert_equal "$(printf '%s\n' "$output" | grep -c '^[<>] ')" 6
}

# skopeo's --format argument is a Go template, so `{{.Digest}}` is unit text and
# not a token: a renderer that refused it would break the daily switch.
@test "the renderer leaves a Go template placeholder alone" {
	out=$BATS_TEST_TMPDIR/out
	render_plane edge "$out"
	assert grep -qF '"{{.Digest}}"' "$out/smoresnet-platform-update.service"
	assert grep -qF 'docker://ghcr.io/smores56/homelab-platform/edge:latest' "$out/smoresnet-platform-update.service"
}

@test "a host with no plane renders nothing" {
	run python3 lib/systemd/render-units.py --facts lib/hosts.d/laptop.env \
		--templates lib/systemd/units --out "$BATS_TEST_TMPDIR/none"
	assert_success
	assert [ -z "$(ls -A "$BATS_TEST_TMPDIR/none" 2>/dev/null)" ]
}

@test "the renderer refuses a value the facts do not supply" {
	tmp=$(fixture)
	sed -i '/^PLANE_PING_SECRET=/d' "$tmp/edge.env"
	run python3 "$tmp/render-units.py" --facts "$tmp/edge.env" \
		--templates "$tmp/units" --out "$tmp/out"
	assert_failure 2
	assert_output --partial 'no PLANE_PING_SECRET in the host'
}

@test "the renderer refuses a token it does not know" {
	tmp=$(fixture)
	printf 'Environment=BROKEN={{ Wrong }}\n' >>"$tmp/units/page@.service.in"
	run python3 "$tmp/render-units.py" --facts "$tmp/edge.env" \
		--templates "$tmp/units" --out "$tmp/out"
	assert_failure 2
	assert_output --partial 'a placeholder survived the render'
}

# The facts file is sourced as shell by the builder and read literally here, so a
# value needing expansion would mean the image and the rendered unit disagreed.
@test "the renderer refuses a value that needs shell expansion" {
	tmp=$(fixture)
	sed -i 's|^PLANE_PING_READ_ONLY=.*|PLANE_PING_READ_ONLY=$HOME/etc|' "$tmp/edge.env"
	run python3 "$tmp/render-units.py" --facts "$tmp/edge.env" \
		--templates "$tmp/units" --out "$tmp/out"
	assert_failure 2
	assert_output --partial 'needs shell expansion'
}

# A typo the token syntax does not even match -- `{{UNIT-PREFIX}}` instead of
# `{{UNIT_PREFIX}}` -- would otherwise ship the literal string into a unit.
@test "the renderer refuses a malformed token" {
	tmp=$(fixture)
	printf 'Requires={{UNIT-PREFIX}}-boot-rw.service\n' >>"$tmp/units/boot-rw.service.in"
	run python3 "$tmp/render-units.py" --facts "$tmp/edge.env" \
		--templates "$tmp/units" --out "$tmp/out"
	assert_failure 2
	assert_output --partial 'a placeholder survived the render'
}

# A fact is one literal line. A quote or a semicolon in one is a mistake, and
# escaping it would mean guessing what the author meant.
@test "the renderer refuses a fact that is not a literal value" {
	tmp=$(fixture)
	sed -i 's|^IMAGE_REPO=.*|IMAGE_REPO=ghcr.io/x;curl y|' "$tmp/edge.env"
	run python3 "$tmp/render-units.py" --facts "$tmp/edge.env" \
		--templates "$tmp/units" --out "$tmp/out"
	assert_failure 2
	assert_output --partial 'carries a character the renderer will not emit'
}

# The prefix is part of the output filename, so it is a name and not a path.
@test "the renderer refuses a prefix that is not a unit-name prefix" {
	tmp=$(fixture)
	sed -i 's|^UNIT_PREFIX=.*|UNIT_PREFIX=../edge|' "$tmp/edge.env"
	run python3 "$tmp/render-units.py" --facts "$tmp/edge.env" \
		--templates "$tmp/units" --out "$tmp/out"
	assert_failure 2
	assert_output --partial 'is not a unit-name prefix'
}

# systemd-sysext merges into the mount namespace of the process that runs it.
# Any sandbox option that gives a unit a namespace of its own therefore discards
# the merge when the unit exits, while the updater goes on to report the digest it
# installed: the host serves the previous extension and every check inside the
# unit passed (2026-12-03, `systemd-sysext status` still naming the boot merge).
# These are the directives that create one; the units carry none of them.
@test "the sysext units merge in the host's mount namespace" {
	python3 lib/systemd/render-units.py --facts lib/hosts.d/edge.env \
		--templates lib/systemd/units --out "$BATS_TEST_TMPDIR/units"
	for unit in smoresnet-sysext-update.service smoresnet-sysext-boot.service; do
		run grep -E '^(PrivateTmp|PrivateDevices|PrivateMounts|PrivateUsers|Protect[A-Z][A-Za-z]*|ReadWritePaths|ReadOnlyPaths|InaccessiblePaths|BindPaths|BindReadOnlyPaths|TemporaryFileSystem|RootDirectory|RootImage|MountFlags)=' \
			"$BATS_TEST_TMPDIR/units/$unit"
		assert_failure || fail "$unit runs in a private mount namespace, so its merge is discarded"
	done
}
