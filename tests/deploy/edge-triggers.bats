#!/usr/bin/env bats
# bats file_tags=deploy
# The edge's one deploy trigger, its absent inbound units, and the pre-join
# window that makes a fresh box reachable.
#
# #1018 deleted the receiver, listener and Serve forward; #1010 kept the absence.
# Since #1115 the edge has one trigger: smoresnet-platform-update.timer at 03:30,
# which runs the shared deploy-update platform role. The poll, queue, drain and
# edge boot gate are gone.
#
#   bats tests/deploy/edge-triggers.bats
load ../helpers

rootfs=hosts/edge/rootfs
units=$rootfs/usr/lib/systemd/system
containerfile=hosts/edge/Containerfile

@test "the daily platform update ships and is enabled" {
	# the plane is rendered into the image, so the build's own render is what
	# this asserts on
	local out=$BATS_TEST_TMPDIR/plane
	render_plane edge "$out"
	local service=$out/smoresnet-platform-update.service
	local timer=$out/smoresnet-platform-update.timer
	[[ -f $service ]] || fail "$service is missing"
	[[ -f $timer ]] || fail "$timer is missing"
	want=$(
		cat <<'EOF'
ExecStart=/bin/sh -c 'digest=$(skopeo inspect --format "{{.Digest}}" docker://ghcr.io/smores56/homelab-platform/edge:latest) && exec /usr/bin/bootc switch --enforce-container-sigpolicy --apply "ghcr.io/smores56/homelab-platform/edge@$${digest}"'
EOF
	)
	assert grep -qxF "$want" "$service"
	assert grep -qxF 'OnFailure=smoresnet-page@%n.service' "$service"
	assert grep -qxF 'OnCalendar=*-*-* 03:30:00 America/New_York' "$timer"
	assert grep -qxF 'Unit=smoresnet-platform-update.service' "$timer"
	assert grep -qE '^[[:space:]]+smoresnet-platform-update\.timer \\$' "$containerfile"
}

# The OnFailure target used to name a unit the edge image never shipped: the page
# role existed in the runbook and in the design, not in the tree. The plane is
# rendered now, so the target is rendered with it, and this renders what the build
# installs instead of grepping a copy the tree does not hold.
@test "the edge renders the page unit its update unit fails into" {
	out=$BATS_TEST_TMPDIR/units
	render_plane edge "$out"
	local page=$out/'smoresnet-page@.service'
	[[ -f $page ]] || fail "$page is not rendered: OnFailure=smoresnet-page@%n.service names nothing"
	assert grep -qxF 'ExecStart=/usr/libexec/deploy-page %i' "$page"
	assert grep -qxF 'Environment=DEPLOY_PING_SECRET=/etc/smoresnet/notifications.yaml' "$page"
	assert grep -qxF 'ReadOnlyPaths=-/etc/smoresnet' "$page"
	assert grep -qF '/etc/smoresnet/notifications.yaml' hosts/edge/runbook.md
}

# A key the runbook does not stage is a silent lost page: the document would
# have no line for it, notify_url would return nothing, and the page would be a
# journal warning on a box nobody is reading.
@test "the page reads the key the edge runbook stages" {
	out=$BATS_TEST_TMPDIR/key
	render_plane edge "$out"
	local page=$out/'smoresnet-page@.service'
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
	local service=$out/smoresnet-platform-update.service
	assert grep -qxF 'ExecStartPost=-/usr/libexec/deploy-page --ok %n' "$service"
	assert grep -qxF 'Environment=DEPLOY_PING_KEY=edge-boot' "$service"
	assert grep -qxF 'Environment=DEPLOY_PING_SECRET=/etc/smoresnet/notifications.yaml' "$service"
	assert grep -qxF 'ReadOnlyPaths=-/etc/smoresnet' "$service"
}

@test "the edge has no poll, queue, drain, or boot-gate unit" {
	refute test -e "$units/smoresnet-deploy-poll.service"
	refute test -e "$units/smoresnet-deploy-poll.timer"
	refute test -e "$units/smoresnet-deploy.path"
	refute test -e "$units/smoresnet-deploy.service"
	refute test -e "$units/smoresnet-edge-boot-gate.service"
	refute test -e "$rootfs/usr/libexec/deploy-poll"
	refute test -e "$rootfs/usr/libexec/deploy-drain-edge"
	refute test -e "$rootfs/usr/libexec/edge-boot-gate"
}

# --- nothing reaches in -----------------------------------------------------
#
# #1018 deleted the receiver, its listener unit and the Serve TCP forward. The
# image states the absence, and the ACL states that no tagged node holds a port on
# this box, so neither can come back without a failing assertion.

@test "no inbound deploy unit ships" {
	refute test -e "$units/smoresnet-deploy-forward.service"
	refute test -e "$units/smoresnet-deploy-listener.service"
	refute grep -qE '^[[:space:]]+smoresnet-deploy-(forward|listener)' "$containerfile"
}

@test "the image ships no receiver" {
	refute test -e "$rootfs/usr/libexec/deploy-receiver.py"
	refute grep -qF 'lib/deploy/deploy-receiver.py' "$containerfile"
}

@test "no ACL grant gives a tagged node a port on either host" {
	refute grep -qF ':8484' tofu/tailscale.tf
	refute grep -qF 'tag:deploy' tofu/tailscale.tf
}

@test "no workflow still joins as the retired deploy tag" {
	# #1018 deleted the grant; the fleet probe kept asking for the tag, which no
	# policy admits any more, so the daily run could not mint it and failed
	# without ever reaching a host. A workflow is the one place the policy cannot
	# refuse the name at apply time, so the tree is what has to forbid it.
	run git grep -n 'tag:deploy' -- .github tofu
	assert_failure
}

# --- the public ssh window before the join ----------------------------------
#
# The image admits no ssh on the public zone, and that is right for a host with a
# tailnet. It is wrong for one without: before the join there is no other way in,
# and the key the join needs can only arrive over ssh. Design #939 section 3 step
# 5 states the window; the unit is its implementation.

@test "the pre-join window ships, runs the helper, and is decided by the marker" {
	local unit=$units/smoresnet-firewall-prejoin.service
	local helper=$rootfs/usr/libexec/smoresnet-firewall-prejoin
	[[ -f $unit ]] || fail 'smoresnet-firewall-prejoin.service is missing'
	[[ -x $helper ]] || fail 'smoresnet-firewall-prejoin is missing or not executable'
	assert grep -qxF 'ExecStart=/usr/libexec/smoresnet-firewall-prejoin' "$unit"
	assert grep -qxF '      smoresnet-firewall-prejoin.service \' "$containerfile"
	# The marker is the helper's own decision, so the unit carries no condition:
	# both states have work to do, and only one of them is "do nothing".
	refute grep -qE '^ConditionPathExists' "$unit"
	assert grep -qF '/var/lib/smoresnet/tailscale-enrolled' "$helper"
}

@test "the pre-join helper opens ssh on the public zone and closes it after" {
	local helper=$rootfs/usr/libexec/smoresnet-firewall-prejoin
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
	local public=$rootfs/usr/share/smoresnet/firewalld/zones/public.xml
	local tailnet=$rootfs/usr/share/smoresnet/firewalld/zones/tailscale.xml
	refute grep -qE '<service name="ssh"/>|<port port="22"' "$public"
	assert grep -qxF '  <port port="22" protocol="tcp"/>' "$tailnet"
}
