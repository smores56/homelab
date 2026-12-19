#!/usr/bin/env bats
# bats file_tags=deploy
# The edge's one deploy trigger, its absent inbound units, and the pre-join
# window that makes a fresh box reachable.
#
# #1018 deleted the receiver, listener and Serve forward; #1010 kept the absence.
# Since #1115 the edge has one trigger: image-update.timer at 03:30,
# which runs the shared deploy-update deploy-update role. The poll, queue, drain and
# edge boot gate are gone.
#
#   bats hosts/edge/tests/edge-triggers.bats
load ../../../tests/helpers

load ../../../tests/helpers-systemd
rootfs=hosts/edge/rootfs
units=$rootfs/usr/lib/systemd/system
containerfile=hosts/edge/Containerfile

@test "the daily image update ships and is enabled" {
	# the plane is rendered into the image, so the build's own render is what
	# this asserts on
	local out=$BATS_TEST_TMPDIR/plane
	render_plane edge "$out"
	local service=$out/image-update.service
	local timer=$out/image-update.timer
	[[ -f $service ]] || fail "$service is missing"
	[[ -f $timer ]] || fail "$timer is missing"
	assert grep -qxF 'ExecStart=/usr/bin/bootc upgrade --apply --soft-reboot=auto' "$service"
	refute grep -qE 'skopeo|bootc switch' "$service"
	assert grep -qxF 'OnFailure=deploy-page@%n.service' "$service"
	assert grep -qxF 'SuccessExitStatus=SIGTERM' "$service"
	assert grep -qxF 'OnCalendar=*-*-* 03:30:00 America/New_York' "$timer"
	assert grep -qxF 'Unit=image-update.service' "$timer"
	assert grep -qE '^[[:space:]]+image-update\.timer \\$' "$containerfile"
}

# The OnFailure target used to name a unit the edge image never shipped: the page
# role existed in the runbook and in the design, not in the tree. The plane is
# rendered now, so the target is rendered with it, and this renders what the build
# installs instead of grepping a copy the tree does not hold.
@test "the edge renders the page unit its update unit fails into" {
	out=$BATS_TEST_TMPDIR/units
	render_plane edge "$out"
	local page=$out/'deploy-page@.service'
	[[ -f $page ]] || fail "$page is not rendered: OnFailure=deploy-page@%n.service names nothing"
	assert grep -qxF 'ExecStart=/usr/libexec/deploy-page %i' "$page"
	assert grep -qxF 'Environment=DEPLOY_PING_SECRET=/etc/homelab/notifications.yaml' "$page"
	assert grep -qxF 'ReadOnlyPaths=-/etc/homelab' "$page"
	assert grep -qF '/etc/homelab/notifications.yaml' hosts/edge/runbook.md
}

# A key the runbook does not stage is a silent lost page: the document would
# have no line for it, notify_url would return nothing, and the page would be a
# journal warning on a box nobody is reading.
@test "the page reads the key the edge runbook stages" {
	out=$BATS_TEST_TMPDIR/key
	render_plane edge "$out"
	local page=$out/'deploy-page@.service'
	local key
	key=$(sed -n 's/^Environment=DEPLOY_PING_KEY=//p' "$page")
	[[ -n $key ]] || fail "the page names no check key"
	grep -qE "^[[:space:]]*(printf|echo) \"$key: " hosts/edge/runbook.md ||
		grep -qF "\"$key: " hosts/edge/runbook.md ||
		fail "the edge runbook never stages a '$key:' line"
}

# A quiet night stages nothing and may not reboot, so the update answers the
# check itself; the green boot that follows a real switch answers it again.
@test "a night with nothing to switch still answers the check" {
	out=$BATS_TEST_TMPDIR/quiet
	render_plane edge "$out"
	local service=$out/image-update.service
	assert grep -qxF 'ExecStartPost=-/usr/libexec/deploy-page --ok %n' "$service"
	assert grep -qxF 'Environment=DEPLOY_PING_KEY=smoresnet-boot' "$service"
	assert grep -qxF 'Environment=DEPLOY_PING_SECRET=/etc/homelab/notifications.yaml' "$service"
	assert grep -qxF 'ReadOnlyPaths=-/etc/homelab' "$service"
}

@test "the edge has no poll, queue, drain, or boot-gate unit" {
	refute test -e "$units/deploy-poll.service"
	refute test -e "$units/deploy-poll.timer"
	refute test -e "$units/deploy.path"
	refute test -e "$units/deploy.service"
	refute test -e "$units/edge-boot-gate.service"
	refute test -e "$rootfs/usr/libexec/deploy-poll"
	refute test -e "$rootfs/usr/libexec/deploy-drain-edge"
	refute test -e "$rootfs/usr/libexec/edge-boot-gate"
}


# The edge's runtime state comes from Materia on first sync and on the daily
# timer. The controller is an image-owned boot contract unit: without it a fresh
# or reinstalled edge has no Caddyfile, site, caddy-apply, copyparty or recovery
# unit, and the old sysext units are gone.
@test "the Materia controller ships, is enabled, and replaces the edge sysext" {
	local units_dir=hosts/edge/units/systemd
	local service=$units_dir/gateway-update.service
	local timer=$units_dir/gateway-update.timer
	[[ -f $service ]] || fail "$service is missing"
	[[ -f $timer ]] || fail "$timer is missing"
	assert grep -qF 'MATERIA_HOSTNAME=smoresnet' "$service"
	assert grep -qF 'MATERIA_SOURCE_SUBPATH=apps/materia' "$service"
	assert grep -qF 'MATERIA_SCRIPTS_DIR=/var/lib/materia/scripts' "$service"
	assert grep -qF 'OnFailure=deploy-page@%n.service' "$service"
	assert grep -qF 'Requires=podman.socket' "$service"
	assert grep -qF 'ExecStartPost=/usr/bin/touch /var/lib/materia/first-sync.complete' "$service"
	assert grep -qxF 'WantedBy=multi-user.target' "$service"
	assert grep -qxF 'Unit=gateway-update.service' "$timer"
	assert grep -qF 'OnCalendar=*-*-* 04:30:00 America/New_York' "$timer"
	assert grep -qE '^[[:space:]]+gateway-update\.service \\$' "$containerfile"
	assert grep -qE '^[[:space:]]+gateway-update\.timer \\$' "$containerfile"
	assert grep -qE '^[[:space:]]+podman\.socket \\$' "$containerfile"
	assert grep -qF 'COPY hosts/edge/units/systemd/ /usr/lib/systemd/system/' "$containerfile"
	# No edge runtime sysext units render or ship any more.
	local out=$BATS_TEST_TMPDIR/edge-plane
	render_plane edge "$out"
	refute test -e "$out/sysext-update.service"
	refute test -e "$out/sysext-boot.service"
	refute test -e "$out/sysext-first-boot.service"
	refute test -e "$out/sysext-update.timer"
	refute test -e hosts/edge/sysext/payload.tsv
	refute test -e .github/workflows/publish-edge-sysext.yml
	assert grep -qxF 'd /var/lib/materia 0755 root root -' "$rootfs/etc/tmpfiles.d/homelab.conf"
	assert grep -qxF 'd /var/lib/materia/scripts 0755 root root -' "$rootfs/etc/tmpfiles.d/homelab.conf"
	assert grep -qxF 'Z /var/lib/materia/scripts - - - -' "$rootfs/etc/tmpfiles.d/homelab.conf"
}

# --- nothing reaches in -----------------------------------------------------
#
# #1018 deleted the receiver, its listener unit and the Serve TCP forward. The
# image states the absence, and the ACL states that no tagged node holds a port on
# this box, so neither can come back without a failing assertion.

@test "no inbound deploy unit ships" {
	refute test -e "$units/deploy-forward.service"
	refute test -e "$units/deploy-listener.service"
	refute grep -qE '^[[:space:]]+deploy-(forward|listener)' "$containerfile"
}

@test "the image ships no receiver" {
	refute test -e "$rootfs/usr/libexec/deploy-receiver.py"
	refute grep -qF 'infra/lib/deploy/deploy-receiver.py' "$containerfile"
}

@test "no ACL grant gives a tagged node a port on either host" {
	refute grep -qF ':8484' units/tofu/state/tailscale.tf
	refute grep -qF 'tag:deploy' units/tofu/state/tailscale.tf
}

@test "no workflow still joins as the retired deploy tag" {
	# #1018 deleted the grant; the fleet probe kept asking for the tag, which no
	# policy admits any more, so the daily run could not mint it and failed
	# without ever reaching a host. A workflow is the one place the policy cannot
	# refuse the name at apply time, so the tree is what has to forbid it.
	run git grep -n 'tag:deploy' -- .github units/tofu/state
	assert_failure
}

# --- the public ssh window before the join ----------------------------------
#
# The image admits no ssh on the public zone, and that is right for a host with a
# tailnet. It is wrong for one without: before the join there is no other way in,
# and the key the join needs can only arrive over ssh. Design #939 section 3 step
# 5 states the window; the unit is its implementation.

@test "the pre-join window ships, runs the helper, and is decided by the marker" {
	local unit=$units/firewall-prejoin.service
	local helper=$rootfs/usr/libexec/firewall-prejoin
	[[ -f $unit ]] || fail 'firewall-prejoin.service is missing'
	[[ -x $helper ]] || fail 'firewall-prejoin is missing or not executable'
	assert grep -qxF 'ExecStart=/usr/libexec/firewall-prejoin' "$unit"
	assert grep -qxF '      firewall-prejoin.service \' "$containerfile"
	# The marker is the helper's own decision, so the unit carries no condition:
	# both states have work to do, and only one of them is "do nothing".
	refute grep -qE '^ConditionPathExists' "$unit"
	assert grep -qF '/var/lib/homelab/tailscale-enrolled' "$helper"
}

@test "the pre-join helper opens ssh on the public zone and closes it after" {
	local helper=$rootfs/usr/libexec/firewall-prejoin
	assert grep -qF -- '--add-service=ssh' "$helper"
	assert grep -qF -- '--remove-service=ssh' "$helper"
	# Runtime rules only: the shipped zone is the reviewed answer, and a second
	# copy of "which ports does the edge accept" is how the two drift apart.
	refute grep -qF 'firewall-cmd --permanent' "$helper"
	refute grep -qF -- '--permanent' "$helper"
}

@test "the pre-join window is the only place 22 reaches the public zone" {
	# The shipped zones are unchanged: ssh is in the tailscale zone and nowhere
	# else, so the runtime rule is the whole of the difference.
	local public=$rootfs/usr/share/homelab/firewalld/zones/public.xml
	local tailnet=$rootfs/usr/share/homelab/firewalld/zones/tailscale.xml
	refute grep -qE '<service name="ssh"/>|<port port="22"' "$public"
	assert grep -qxF '  <port port="22" protocol="tcp"/>' "$tailnet"
}
