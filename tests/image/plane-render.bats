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

@test "the renderer writes each unit under the template's own name" {
	out=$BATS_TEST_TMPDIR/out
	run python3 lib/systemd/render-units.py --facts lib/hosts.d/edge.env \
		--templates lib/systemd/units --out "$out"
	assert_success
	assert [ -f "$out/deploy-page@.service" ]
	assert grep -qxF 'ExecStart=/usr/libexec/deploy-page %i' "$out/deploy-page@.service"
	assert grep -qxF 'Environment=DEPLOY_PING_SECRET=/etc/homelab/notifications.yaml' "$out/deploy-page@.service"
}

# --out is the image's own /usr/lib/systemd/system, so a template named after a
# base-image unit would replace that unit with nothing recording it: the name
# would start this body and the reader would have no way to tell.
@test "the renderer refuses to replace a unit that is already installed" {
	mkdir -p "$BATS_TEST_TMPDIR/existing"
	printf '[Unit]\nDescription=the base image'"'"'s own\n' \
		>"$BATS_TEST_TMPDIR/existing/deploy-page@.service"
	run python3 lib/systemd/render-units.py --facts lib/hosts.d/edge.env \
		--templates lib/systemd/units --out "$BATS_TEST_TMPDIR/existing"
	assert_failure 2
	assert_output --partial 'deploy-page@.service'
	assert_output --partial 'already exists'
}

# Rendering the same body for both hosts is the point of the change: what differs
# between the two files is exactly the values the facts declare, and nothing else.
@test "the plane differs only in the values a host supplies" {
	for host in server edge; do
		python3 lib/systemd/render-units.py --facts "lib/hosts.d/$host.env" \
			--templates lib/systemd/units --out "$BATS_TEST_TMPDIR/$host"
	done
	run diff "$BATS_TEST_TMPDIR/server/deploy-page@.service" \
		"$BATS_TEST_TMPDIR/edge/deploy-page@.service"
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
	assert grep -qF '"{{.Digest}}"' "$out/platform-update.service"
	assert grep -qF 'docker://ghcr.io/smores56/homelab-platform/edge:latest' "$out/platform-update.service"
}

# The laptop renders only the sysext templates from the shared set, so the
# property is keyed on the facts alone: no PLANE, no units -- whatever the rest of
# the file says.
@test "a host with no plane renders nothing" {
	sed '/^PLANE=/d' lib/hosts.d/laptop.env >"$BATS_TEST_TMPDIR/no-plane.env"
	run python3 lib/systemd/render-units.py --facts "$BATS_TEST_TMPDIR/no-plane.env" \
		--templates lib/systemd/units --out "$BATS_TEST_TMPDIR/none"
	assert_success
	assert [ -z "$(ls -A "$BATS_TEST_TMPDIR/none" 2>/dev/null)" ]
}

# A host that pages nothing has no page lines to render: the laptop runs the
# sysext updater with no deploy-page and no declared check, and an empty fact is
# neither a value nor a check.
@test "a host that pages nothing renders the sysext units without the page" {
	mkdir -p "$BATS_TEST_TMPDIR/sysext"
	cp lib/systemd/units/sysext-*.in "$BATS_TEST_TMPDIR/sysext/"
	run python3 lib/systemd/render-units.py --facts lib/hosts.d/laptop.env \
		--templates "$BATS_TEST_TMPDIR/sysext" --out "$BATS_TEST_TMPDIR/pageless"
	assert_success
	unit=$BATS_TEST_TMPDIR/pageless/sysext-update.service
	assert [ -f "$unit" ]
	# Every rendered unit, not just the one that carries the page today: the
	# boot unit kept an unconditional OnFailure= once, and a laptop's hook then
	# named a unit it does not ship.
	for rendered in "$BATS_TEST_TMPDIR/pageless"/*; do
		refute grep -qE 'DEPLOY_PING|OnFailure=|deploy-page' "$rendered"
	done
}

# A block key the facts do not carry is the same mistake as a token they miss:
# a typo must not silently delete the page hook of a host that pages.
@test "a block whose key the facts do not carry fails the render" {
	tmp=$(fixture)
	sed -i '/^PLANE_PAGE=/d' "$tmp/edge.env"
	run python3 "$tmp/render-units.py" --facts "$tmp/edge.env" \
		--templates "$tmp/units" --out "$tmp/out"
	assert_failure 2
	assert_output --partial 'no PLANE_PAGE in the host'
}

@test "a block key that is neither 0 nor 1 fails the render" {
	tmp=$(fixture)
	sed -i 's|^PLANE_PAGE=.*|PLANE_PAGE=yes|' "$tmp/edge.env"
	run python3 "$tmp/render-units.py" --facts "$tmp/edge.env" \
		--templates "$tmp/units" --out "$tmp/out"
	assert_failure 2
	assert_output --partial 'a block key is 0 or 1'
}

# And a host that does page keeps the hook, on the check its facts name.
@test "a host that pages keeps the page hook" {
	python3 lib/systemd/render-units.py --facts lib/hosts.d/edge.env \
		--templates lib/systemd/units --out "$BATS_TEST_TMPDIR/paged"
	unit=$BATS_TEST_TMPDIR/paged/sysext-update.service
	assert grep -qxF 'OnFailure=deploy-page@%n.service' "$unit"
	assert grep -qxF 'Environment=DEPLOY_PING_KEY=smoresnet-boot' "$unit"
	assert grep -qxF 'ExecStartPost=-/usr/libexec/deploy-page --ok %n' "$unit"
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
	printf 'Environment=BROKEN={{ Wrong }}\n' >>"$tmp/units/deploy-page@.service.in"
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

# A typo the token syntax does not even match -- `{{PLANE-PING}}` instead of
# `{{PLANE_PING}}` -- would otherwise ship the literal string into a unit.
@test "the renderer refuses a malformed token" {
	tmp=$(fixture)
	printf 'Requires={{PLANE-PING}}-boot-rw.service\n' >>"$tmp/units/boot-rw.service.in"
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

# systemd-sysext merges into the mount namespace of the process that runs it.
# Any sandbox option that gives a unit a namespace of its own therefore discards
# the merge when the unit exits, while the updater goes on to report the digest it
# installed: the host serves the previous extension and every check inside the
# unit passed (2026-12-03, `systemd-sysext status` still naming the boot merge).
# These are the directives that create one; the units carry none of them.
@test "the sysext units merge in the host's mount namespace" {
	python3 lib/systemd/render-units.py --facts lib/hosts.d/edge.env \
		--templates lib/systemd/units --out "$BATS_TEST_TMPDIR/units"
	for unit in sysext-update.service sysext-boot.service; do
		run grep -E '^(PrivateTmp|PrivateDevices|PrivateMounts|PrivateUsers|Protect[A-Z][A-Za-z]*|ReadWritePaths|ReadOnlyPaths|InaccessiblePaths|BindPaths|BindReadOnlyPaths|TemporaryFileSystem|RootDirectory|RootImage|MountFlags)=' \
			"$BATS_TEST_TMPDIR/units/$unit"
		assert_failure || fail "$unit runs in a private mount namespace, so its merge is discarded"
	done
}
