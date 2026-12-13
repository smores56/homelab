#!/usr/bin/env bats
# bats file_tags=image
# The renderer is the only place a host's boot-plane unit text is produced, so a
# value the facts do not supply, a token it does not know, or shell syntax it
# would have to expand has to fail the build rather than ship.
#
#   bats infra/lib/tests/plane-render.bats
load ../../../tests/helpers

# render_host <host> <outdir>: the templates that host's Containerfile copies,
# rendered with that host's facts. The set is the host's -- the servers render the
# whole plane, the laptop the sysext units and the update pair it stages, tang the
# update pair, the join and the bind unit -- so a suite that rendered everything
# for every host would assert on units no image ships.
render_host() {
	local host=$1 out=$2 templates=$BATS_TEST_TMPDIR/units-$1
	mkdir -p "$templates" "$out"
	case $host in
	server | edge) cp infra/lib/systemd/units/*.in "$templates/" ;;
	laptop) cp infra/lib/systemd/units/sysext-*.in infra/lib/systemd/units/image-update*.in "$templates/" ;;
	tang) cp infra/lib/systemd/units/image-update*.in infra/lib/systemd/units/tailscale-up.service.in infra/lib/systemd/units/firewall-tailscale.service.in "$templates/" ;;
	esac
	python3 infra/lib/systemd/render-units.py --facts "infra/lib/hosts.d/$host.env" \
		--templates "$templates" --out "$out"
}

# fixture: a private copy of the renderer, one host's facts and the templates,
# so each case can break exactly one rule.
fixture() {
	tmp=$BATS_TEST_TMPDIR/tree
	mkdir -p "$tmp/units"
	cp infra/lib/systemd/render-units.py "$tmp/"
	cp infra/lib/hosts.d/edge.env "$tmp/edge.env"
	cp infra/lib/systemd/units/*.in "$tmp/units/"
	printf '%s\n' "$tmp"
}

@test "the renderer writes each unit under the template's own name" {
	out=$BATS_TEST_TMPDIR/out
	run python3 infra/lib/systemd/render-units.py --facts infra/lib/hosts.d/edge.env \
		--templates infra/lib/systemd/units --out "$out"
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
	run python3 infra/lib/systemd/render-units.py --facts infra/lib/hosts.d/edge.env \
		--templates infra/lib/systemd/units --out "$BATS_TEST_TMPDIR/existing"
	assert_failure 2
	assert_output --partial 'deploy-page@.service'
	assert_output --partial 'already exists'
}

# Rendering the same body for both hosts is the point of the change: what differs
# between the two files is exactly the values the facts declare, and nothing else.
@test "the plane differs only in the values a host supplies" {
	for host in server edge; do
		python3 infra/lib/systemd/render-units.py --facts "infra/lib/hosts.d/$host.env" \
			--templates infra/lib/systemd/units --out "$BATS_TEST_TMPDIR/$host"
	done
	run diff "$BATS_TEST_TMPDIR/server/deploy-page@.service" \
		"$BATS_TEST_TMPDIR/edge/deploy-page@.service"
	assert_output --partial 'DEPLOY_PING_SECRET='
	# One pair per fact that differs between the hosts: the check key and the
	# document each host stages.
	assert_equal "$(printf '%s\n' "$output" | grep -c '^[<>] ')" 6
}

# One command, and it resolves nothing: the deployment tracks the published tag,
# so `bootc upgrade` pulls the reference the host already boots. The flag is the
# host's one difference -- ` --apply` where the reboot belongs to the window, an
# empty fact where the staged deployment waits for a person.
@test "the daily update is one bootc upgrade and the host's flag" {
	for host in server edge; do
		render_host "$host" "$BATS_TEST_TMPDIR/$host"
		assert grep -qxF 'ExecStart=/usr/bin/bootc upgrade --apply --soft-reboot=auto' \
			"$BATS_TEST_TMPDIR/$host/image-update.service"
	done
	for host in laptop tang; do
		render_host "$host" "$BATS_TEST_TMPDIR/$host"
		assert grep -qxF 'ExecStart=/usr/bin/bootc upgrade' \
			"$BATS_TEST_TMPDIR/$host/image-update.service"
	done
	for host in server edge laptop tang; do
		refute grep -qE '^(ExecStart|ExecStartPre|ExecStartPost)=.*(skopeo|bootc switch)' \
			"$BATS_TEST_TMPDIR/$host/image-update.service"
	done
}

# The window's own restart is the success path. `Type=oneshot` would otherwise
# report the SIGTERM that takes the queued reboot as a failure, ask OnFailure=
# for a page, and have systemd drop that page as destructive. Real failures keep
# the hook, and a tag that did not move keeps its own `--ok`. The rows are the
# design's table: stage+restart (SIGTERM), tag-not-moved (exit 0), a failure
# before staging, a timeout, and an abnormal signal.
@test "the update counts its expected restart as success and keeps the failure table" {
	for host in server edge laptop tang; do
		render_host "$host" "$BATS_TEST_TMPDIR/$host"
		unit=$BATS_TEST_TMPDIR/$host/image-update.service
		# Stage+restart and an operator stop or reboot during the window are the
		# same SIGTERM; a oneshot needs the signal named explicitly.
		assert grep -qxF 'Type=oneshot' "$unit"
		assert grep -qxF 'SuccessExitStatus=SIGTERM' "$unit"
		# Timeout and an abnormal signal keep failing: no other signal is success.
		assert grep -qxF 'TimeoutStartSec=8000' "$unit"
		refute grep -qE '^SuccessExitStatus=.*(SIGKILL|SIGSEGV|SIGHUP|SIGINT|SIGPIPE)' "$unit"
	done
	for host in server edge; do
		unit=$BATS_TEST_TMPDIR/$host/image-update.service
		# A tag that did not move answers the check from ExecStartPost; a failure
		# before staging, a timeout, or an abnormal signal pages once.
		assert grep -qxF 'ExecStartPost=-/usr/libexec/deploy-page --ok %n' "$unit"
		assert grep -qxF 'OnFailure=deploy-page@%n.service' "$unit"
	done
}

# The rendered names are the template's, on every host the plane reaches: the
# timer and the service are the same pair everywhere, whatever the facts say about
# the window or the reboot.
@test "every host renders the same update pair under the template names" {
	for host in server edge laptop tang; do
		render_host "$host" "$BATS_TEST_TMPDIR/$host"
		assert [ -f "$BATS_TEST_TMPDIR/$host/image-update.service" ]
		assert [ -f "$BATS_TEST_TMPDIR/$host/image-update.timer" ]
		assert grep -qxF 'Unit=image-update.service' \
			"$BATS_TEST_TMPDIR/$host/image-update.timer"
	done
}

# The window, its persistence and its jitter are the fact's: a host that states
# neither of the last two renders neither line, because `Persistent=` with nothing
# after it is a parse error and an empty `RandomizedDelaySec=` is not something
# the servers ever ran.
@test "the timer is the host's window, persistence and jitter" {
	render_host server "$BATS_TEST_TMPDIR/server"
	render_host tang "$BATS_TEST_TMPDIR/tang"
	assert grep -qxF 'OnCalendar=*-*-* 03:00:00 America/New_York' \
		"$BATS_TEST_TMPDIR/server/image-update.timer"
	refute grep -qE '^(Persistent|RandomizedDelaySec)=' \
		"$BATS_TEST_TMPDIR/server/image-update.timer"
	assert grep -qxF 'OnCalendar=Sun *-*-* 04:30:00 America/New_York' \
		"$BATS_TEST_TMPDIR/tang/image-update.timer"
	assert grep -qxF 'Persistent=true' "$BATS_TEST_TMPDIR/tang/image-update.timer"
	assert grep -qxF 'RandomizedDelaySec=15m' "$BATS_TEST_TMPDIR/tang/image-update.timer"
}

# A host that runs part of the plane names the part, and a template it does not
# name is written nowhere: the server renders every unit it runs, and the bind
# unit -- the edge's and the Pi's -- must not reach it, because the image installs
# no helper for it. A host with no PLANE_TEMPLATES still renders everything it was
# given, which is what the edge's copy of the whole set states.
@test "a host renders the part of the plane its facts name" {
	tmp=$BATS_TEST_TMPDIR/partial
	mkdir -p "$tmp/units"
	cp infra/lib/systemd/units/*.in "$tmp/units/"
	sed 's/^PLANE=1$/PLANE=1\nPLANE_TEMPLATES=image-update*.in tailscale-up.service.in/' \
		infra/lib/hosts.d/edge.env >"$tmp/edge.env"
	run python3 infra/lib/systemd/render-units.py --facts "$tmp/edge.env" \
		--templates "$tmp/units" --out "$tmp/out"
	assert_success
	assert_equal "$(ls "$tmp/out")" "image-update.service
image-update.timer
tailscale-up.service"
}

# A block key the facts do not carry is the same mistake as a token they miss, in
# both forms: a typo must not silently drop a directive a host runs with.
@test "an absent jitter fact fails the render rather than emptying the line" {
	tmp=$(fixture)
	sed -i '/^PLANE_TIMER_DELAY=/d' "$tmp/edge.env"
	run python3 "$tmp/render-units.py" --facts "$tmp/edge.env" \
		--templates "$tmp/units" --out "$tmp/out"
	assert_failure 2
	assert_output --partial 'no PLANE_TIMER_DELAY in the host'
}

# The laptop renders only the sysext templates from the shared set, so the
# property is keyed on the facts alone: no PLANE, no units -- whatever the rest of
# the file says.
@test "a host with no plane renders nothing" {
	sed '/^PLANE=/d' infra/lib/hosts.d/laptop.env >"$BATS_TEST_TMPDIR/no-plane.env"
	run python3 infra/lib/systemd/render-units.py --facts "$BATS_TEST_TMPDIR/no-plane.env" \
		--templates infra/lib/systemd/units --out "$BATS_TEST_TMPDIR/none"
	assert_success
	assert [ -z "$(ls -A "$BATS_TEST_TMPDIR/none" 2>/dev/null)" ]
}

# A host that pages nothing has no page lines to render: the laptop runs the sysext
# updater and the daily update with no deploy-page and no declared check, and an
# empty fact is neither a value nor a check.
@test "a host that pages nothing renders its units without the page" {
	render_host laptop "$BATS_TEST_TMPDIR/pageless"
	unit=$BATS_TEST_TMPDIR/pageless/sysext-update.service
	assert [ -f "$unit" ]
	assert [ -f "$BATS_TEST_TMPDIR/pageless/image-update.service" ]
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
	python3 infra/lib/systemd/render-units.py --facts infra/lib/hosts.d/edge.env \
		--templates infra/lib/systemd/units --out "$BATS_TEST_TMPDIR/paged"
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
	python3 infra/lib/systemd/render-units.py --facts infra/lib/hosts.d/edge.env \
		--templates infra/lib/systemd/units --out "$BATS_TEST_TMPDIR/units"
	for unit in sysext-update.service sysext-boot.service; do
		run grep -E '^(PrivateTmp|PrivateDevices|PrivateMounts|PrivateUsers|Protect[A-Z][A-Za-z]*|ReadWritePaths|ReadOnlyPaths|InaccessiblePaths|BindPaths|BindReadOnlyPaths|TemporaryFileSystem|RootDirectory|RootImage|MountFlags)=' \
			"$BATS_TEST_TMPDIR/units/$unit"
		assert_failure || fail "$unit runs in a private mount namespace, so its merge is discarded"
	done
}
