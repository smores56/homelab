#!/usr/bin/env bats
# bats file_tags=image
# The `server-image` area checks, as bats (SDLC #907, T13).
#
# The group was a chain of commands; the first is the image's own driver:
#
#   hosts/server/check.sh
#   PYTHONPATH=units/tooling/src python3 -m homelab.tooling.cli render-ignition --synthetic --check
#   tests/core/ignition-boundary.sh            -> hosts/server/tests/ignition-boundary.bats
#   PYTHONPATH=units/tooling/src python3 -m homelab.tooling.cli render-ignition --synthetic --stock --check
#
# The Ignition boundary suite is its own file; this one holds the two commands
# that are assertions by exiting 0. The server driver prints its own ~770
# per-check `ok` lines and its verdict, so the file does not restate them: what
# the group proved about the image is that command's exit status, and a failure
# here is reproduced with `bash hosts/server/check.sh`.
#
# The edge artifact (design #939, T3 and T4) is asserted here as well, because
# both Containerfiles are the same doctrine and the group claims hosts/edge/*:
# what this file proves about the edge is the base tag, the recorded digest, the
# workflow that publishes it, and the rootfs it ships -- the Caddyfile's path, the
# emptied public zone, the sshd policy and the credential-based tailnet join.
# The runtime half (firewalld's state, the zone bindings, 22 unreachable on the
# public interface) is a boot on the box and belongs to hosts/edge/check.sh
# in T5.
#
#   bats hosts/server/tests/server-image.bats
load ../../../tests/helpers

load ../../../tests/helpers-systemd
static_checks=hosts/server/check.sh
renderer_cli() {
	env PYTHONPATH="$BATS_TEST_DIRNAME/../../../units/tooling/src" \
		python3 -m homelab.tooling.cli render-ignition "$@"
}
server_containerfile=hosts/server/Containerfile
runtime_containerfile=apps/images/agent-runtime/Containerfile
edge_containerfile=hosts/edge/Containerfile
edge_workflow=.github/workflows/publish-edge-image.yml
# The reusable definition the edge's caller invokes: the build, the push, the
# signature and the environment are shared with the server since the two hosts
# differ only in their trigger and their facts.
bootc_publish=.github/workflows/publish-bootc.yml
sign_action=.github/actions/sign-image/action.yml
edge_rootfs=hosts/edge/rootfs

# contains <text> <file>: a failure names the line that went missing instead of a
# bare status, because these assertions read files rather than run commands.
contains() {
	grep -qF -- "$1" "$2" || fail "missing '$1' in $2"
}

@test "server image static checks passed" {
	run "$static_checks"
	assert_success
}

# --check only validates the Butane source with the pinned binary; the two forms
# differ in whether the autorebase units survive, so both are the group's claim.
@test "the synthetic render passes --check, stock and FCOS media" {
	run renderer_cli --synthetic --check
	assert_success
	run renderer_cli --synthetic --stock --check
	assert_success
}

# The moving-tag/digest-label doctrine, restated as an assertion: the base arrives
# as BASE_IMAGE, the digest the build resolved arrives as BASE_DIGEST, and the
# label is the only durable record of what the image was built on.
@test "the edge Containerfile takes the base tag and records the resolved digest" {
	contains 'FROM ${BASE_IMAGE}' "$edge_containerfile"
	contains 'ARG BASE_DIGEST' "$edge_containerfile"
	contains 'org.opencontainers.image.base.name="${BASE_IMAGE}"' "$edge_containerfile"
	contains 'org.opencontainers.image.base.digest="${BASE_DIGEST}"' "$edge_containerfile"
}

# A digest-pinned base rots when upstream garbage-collects it and `:latest` is no
# stream, so the build refuses both rather than shipping an image that cannot be
# rebuilt, and it refuses an empty digest rather than one that cannot say what it
# ran on.
@test "the edge build refuses a floating, pinned or unrecorded base" {
	contains '*:latest) echo "BASE_IMAGE must be a stream tag, not :latest' "$edge_containerfile"
	contains 'BASE_IMAGE must be a stream tag, not a digest' "$edge_containerfile"
	contains 'BASE_IMAGE must be a tagged reference' "$edge_containerfile"
	contains 'BASE_DIGEST is empty' "$edge_containerfile"
}

@test "the edge base is a uCore stream tag and the image has its own repository" {
	run bash -c '. units/platform/state/pins.env
        . units/platform/state/hosts.d/edge.env
        printf "%s\n%s\n" "$EDGE_IMAGE" "$IMAGE_REPO"'
	assert_success
	assert_regex "${lines[0]}" '^ghcr\.io/ublue-os/ucore-minimal:[A-Za-z0-9._-]+$'
	assert_equal "${lines[1]}" ghcr.io/smores56/homelab/edge
}

# The repository a host publishes to is that host's own fact, not an external
# reference. units/platform/state/pins.env holds what the build consumes from outside, so the
# push target sat there under a header it contradicted and under a second name
# for the edge. Each host now names it IMAGE_REPO in its own facts file, which
# the builder, the publish workflow and the checker read as one source.
@test "the published repository is a host fact, not a pin" {
	contains 'IMAGE_REPO=ghcr.io/smores56/homelab/server' units/platform/state/hosts.d/server.env
	contains 'IMAGE_REPO=ghcr.io/smores56/homelab/edge' units/platform/state/hosts.d/edge.env
	refute grep -qE '^(EDGE_)?IMAGE_REPO=' units/platform/state/pins.env
	contains 'units/platform/state/hosts.d' units/tooling/src/homelab/tooling/images.py
	contains 'units/platform/state/hosts.d/edge.env' "$bootc_publish"
	run env PYTHONPATH="$repo_root/units/tooling/src" python3 -m homelab.tooling.cli publish-scope --sets --host edge
	assert_success
	assert_output --partial "boot"$'\t'"units/platform/state/hosts.d/edge.env"
}

# build-image takes the host as its argument, so one program builds every
# artifact and one set of guarantees covers all three. `--help` and an unknown
# host are its dry path: neither reaches a container engine, which is why they
# run here.
@test "build-image takes a host and names every Containerfile" {
	run env PYTHONPATH="$repo_root/units/tooling/src" python3 -m homelab.tooling.cli build-image --help
	assert_success
	assert_output --partial 'homelab-tooling build-image [server|edge|laptop|tang]'
	run env PYTHONPATH="$repo_root/units/tooling/src" python3 -m homelab.tooling.cli build-image nosuch
	assert_failure 2
	assert_output --partial 'unknown host nosuch'
	contains 'hosts/edge/Containerfile' units/tooling/src/homelab/tooling/images.py
	contains 'hosts/server/Containerfile' units/tooling/src/homelab/tooling/images.py
	contains 'hosts/laptop/Containerfile' units/tooling/src/homelab/tooling/images.py
}

# The same dry path for the refresh: the host argument is the only thing that
# selects a pins file, and the flags mean one thing whichever host is named.
@test "refresh-pins takes a host and one mode at a time" {
	run env PYTHONPATH="$repo_root/units/tooling/src" python3 -m homelab.tooling.cli refresh-pins --help
	assert_success
	assert_output --partial 'homelab-tooling refresh-pins [server|edge|laptop]'
	assert_output --partial '--check'
	assert_output --partial '--write'
	run env PYTHONPATH="$repo_root/units/tooling/src" python3 -m homelab.tooling.cli refresh-pins nosuch
	assert_failure 2
	assert_output --partial 'usage: homelab-tooling refresh-pins'
	run env PYTHONPATH="$repo_root/units/tooling/src" python3 -m homelab.tooling.cli refresh-pins server laptop
	assert_failure 2
	assert_output --partial 'one host at a time'
	run env PYTHONPATH="$repo_root/units/tooling/src" python3 -m homelab.tooling.cli refresh-pins --check --write
	assert_failure 2
	assert_output --partial '--check and --write are one at a time'
	contains 'hosts/laptop/pins.env' units/tooling/src/homelab/tooling/pins.py
	contains 'units/platform/state/pins.env' units/tooling/src/homelab/tooling/pins.py
}

# The publish side of the same doctrine, split across the two files the split now
# needs: the caller owns the edge's own tree and the pins it reads, and the
# definition it invokes builds the artifact through the one build script and
# signs the digest it pushed plus the legacy `.sig` tag bootc actually reads.
@test "the edge publish workflow triggers on its tree and signs the digest" {
	run test -s "$edge_workflow"
	assert_success
	contains 'image: edge' "$edge_workflow"
	contains 'uses: ./.github/workflows/classify-push.yml' "$edge_workflow"
	run env PYTHONPATH="$repo_root/units/tooling/src" python3 -m homelab.tooling.cli publish-scope --sets --host edge
	assert_success
	assert_output --partial "boot"$'\t'"hosts/edge/rootfs/**"
	assert_output --partial "boot"$'\t'"units/platform/state/pins.env"
	contains 'run: PYTHONPATH="$GITHUB_WORKSPACE/units/tooling/src" python3 -m homelab.tooling.cli build-image "$IMAGE"' "$bootc_publish"
	# One environment holds the signing key for every artifact in this
	# repository, so the shared workflow names it rather than deriving an
	# `edge-image` that would hold none.
	contains 'environment: server-image' "$bootc_publish"
	contains 'uses: ./.github/actions/sign-image' "$bootc_publish"
	contains 'cosign sign --key env://COSIGN_PRIVATE_KEY --yes \' "$sign_action"
	contains ':${digest/:/-}.sig' "$sign_action"
	contains 'cosign verify --key units/platform/state/containers/cosign.pub' "$sign_action"
}

# The Caddyfile is native Materia component state and the unit is told so. The
# rule it encodes is the one that bites on a bootc host: /etc is merged once from
# the image and then kept, so a Caddyfile under /etc/caddy would be frozen at the
# install's version and no deploy could change a route. `--config` on the unit is
# what makes the component's copy the one Caddy reads.
@test "the edge Caddyfile is native Materia component state outside /etc" {
	run test -s apps/materia/components/gateway/Caddyfile
	assert_success
	contains '--config /var/lib/materia/components/gateway/Caddyfile' \
		"$edge_rootfs/usr/lib/systemd/system/caddy.service.d/10-homelab.conf"
	# The packaged unit's own lines name /etc/caddy/Caddyfile, which the build
	# deletes: a drop-in that resets only ExecStart would leave ExecStartPre
	# validating a file that is not there.
	contains 'ExecStartPre=' "$edge_rootfs/usr/lib/systemd/system/caddy.service.d/10-homelab.conf"
	# The packaged unit's directory goes whole, so no config of its own can shadow
	# the component the first Materia sync installs.
	contains 'rm -rf /etc/caddy' "$edge_containerfile"
	run test -e "$edge_rootfs/etc/caddy/Caddyfile"
	assert_failure
}

# The reader is local to the edge (SDLC #1134); the box still holds no
# plaintext repository credential. The route must be the loopback reader, not
# another tailnet proxy.
@test "the edge serves the reader locally and holds no repository credential" {
	contains 'forward_auth 127.0.0.1:9898' apps/materia/components/gateway/Caddyfile
	if grep -qF 'RECOVERY_UPSTREAM' apps/materia/components/gateway/Caddyfile; then
		fail "the edge Caddyfile still proxies to a tailnet recovery reader"
	fi
	hits=$(grep -rInE 'RESTIC_PASSWORD|R2_(ACCESS|SECRET)_ACCESS_KEY|AWS_(ACCESS|SECRET)_ACCESS_KEY|restic-password|r2-credentials' \
		"$edge_rootfs" "$edge_containerfile" || true)
	if [[ -n $hits ]]; then
		printf '%s\n' "$hits" >&2
		fail "the edge image carries a reader or a credential"
	fi
}

# The design's load-bearing firewall claim, as a file: stock `public` ships ssh,
# mdns and dhcpv6-client, so an image that kept that list would publish sshd on
# the internet the moment the NIC was bound to it. The three entries below are the
# whole of what the edge accepts, and ICMP is stated by inversion because that is
# the only way firewalld can name an accepted ICMP type.
@test "the edge public zone is emptied and carries only 443, 41641 and ICMP echo" {
	zone=$edge_rootfs/usr/share/homelab/firewalld/zones/public.xml
	run test -s "$zone"
	assert_success
	if grep -q '<service' "$zone"; then
		fail "the public zone carries a service list: stock public includes ssh"
	fi
	contains '<port port="443" protocol="tcp"/>' "$zone"
	contains '<port port="41641" protocol="udp"/>' "$zone"
	contains '<icmp-block-inversion/>' "$zone"
	contains '<icmp-block name="echo-request"/>' "$zone"
	# The public NIC's name is not knowable at build time, so the binding is the
	# boot unit's; a static <interface> here would be a guess that silently
	# publishes nothing (or the wrong interface).
	if grep -q '<interface' "$zone"; then
		fail "the public zone names an interface: its binding is firewall-public.service"
	fi
}

# 22 exists on the tailnet and nowhere else. The deploy receiver's 8484 left the
# zone with the receiver (#1018): nothing reaches in, so nothing but the operator's
# shell may be open on the only route in.
@test "the edge tailscale zone binds tailscale0 and opens 22 only" {
	zone=$edge_rootfs/usr/share/homelab/firewalld/zones/tailscale.xml
	run test -s "$zone"
	assert_success
	contains '<interface name="tailscale0"/>' "$zone"
	contains '<port port="22" protocol="tcp"/>' "$zone"
	# Pinned whole rather than one port at a time, exactly as the server's zone is
	# (hosts/server/check/deploy.sh): a port added to this zone is a port open on
	# the only route in, and nothing else would notice.
	ports=$(grep -oE '<port port="[0-9]+" protocol="[a-z]+"/>' "$zone" | tr '\n' ' ')
	[[ $ports == '<port port="22" protocol="tcp"/> ' ]] ||
		fail "the tailscale zone opens more than 22: $ports"
}

# The zones unit runs before firewalld because the alternative is firewalld
# coming up holding the stock public zone; the two bindings are units because
# firewalld cannot know the interface names at build time. The tailnet one is
# ordered after tailscaled and gated on the enrollment marker, or it would wait
# for an interface that a box with no auth key never creates.
@test "the edge firewall is reasserted by units, before firewalld and after tailscaled" {
	contains 'Before=firewalld.service' \
		units/platform/state/systemd/units/firewall-zones.service.in
	contains 'ExecStart=/usr/libexec/firewall-zones' \
		units/platform/state/systemd/units/firewall-zones.service.in
	contains '/etc/firewalld/zones/' "$edge_rootfs/usr/libexec/firewall-zones"
	contains 'DefaultZone=drop' "$edge_rootfs/usr/libexec/firewall-zones"
	# NetworkManager re-asserts the zone it reads from the connection profile, so
	# the public binding has to be written there as well as on the interface: a
	# firewalld-only binding is undone by the next activation, which is how
	# smortress's first bring-up lost SSH.
	contains 'connection.zone public' "$edge_rootfs/usr/libexec/firewall-bind"
	contains 'nmcli device reapply' "$edge_rootfs/usr/libexec/firewall-bind"
	# The bind unit is the plane's (units/platform/state/systemd/units/firewall-tailscale.service.in)
	# because the Pi runs the same one, so the body the edge ships is the rendered
	# text, not a file under the tree.
	edge_plane=$BATS_TEST_TMPDIR/edge-plane
	python3 units/platform/src/homelab/platform/render_units.py --facts units/platform/state/hosts.d/edge.env \
		--templates units/platform/state/systemd/units --out "$edge_plane"
	contains 'After=firewalld.service tailscaled.service tailscale-up.service' \
		"$edge_plane/firewall-tailscale.service"
	contains 'ConditionPathExists=/var/lib/homelab/tailscale-enrolled' \
		"$edge_plane/firewall-tailscale.service"
	contains 'ExecStart=/usr/libexec/firewall-bind tailscale' \
		"$edge_plane/firewall-tailscale.service"
	for unit in firewall-zones firewall-public firewall-tailscale \
		tailscale-up; do
		contains "$unit.service" "$edge_containerfile"
	done
}

# keys only, root by key, no password route even on loopback. The last one is the
# one that is easy to lose: the base ships 90-enable-localhost-passwords.conf, and
# sshd keeps the first value it obtains for a directive re-read in a Match block,
# which is why this file sorts at 05-.
@test "the edge sshd policy is the provisioned one and adds no password route" {
	dropin=$edge_rootfs/etc/ssh/sshd_config.d/05-edge-hardening.conf
	contains 'PasswordAuthentication no' "$dropin"
	contains 'KbdInteractiveAuthentication no' "$dropin"
	contains 'PermitRootLogin prohibit-password' "$dropin"
	contains 'PermitEmptyPasswords no' "$dropin"
	contains 'X11Forwarding no' "$dropin"
	contains 'AllowAgentForwarding no' "$dropin"
	contains 'Match Address 127.0.0.1,::1' "$dropin"
	# No ListenAddress: the interface, not the listener, is the gate, and a
	# tailnet address is per node.
	if grep -qE '^[[:space:]]*ListenAddress' "$dropin"; then
		fail "the edge sshd drop-in names a ListenAddress"
	fi
	# The provider's template sets PermitRootLogin yes and PasswordAuthentication
	# yes; nothing in the image may reproduce either.
	if grep -rlE '^[[:space:]]*PasswordAuthentication[[:space:]]+yes' \
		"$edge_rootfs/etc/ssh" 2>/dev/null | grep -q .; then
		fail "an edge sshd drop-in accepts passwords"
	fi
}

# The join reads a credential, never an argument or an environment variable, and
# turns Tailscale SSH off in the same command so a restored node state cannot
# resurrect it.
@test "the edge joins the tailnet from a credential with Tailscale SSH off" {
	local out=$BATS_TEST_TMPDIR/join
	render_plane edge "$out"
	unit=$out/tailscale-up.service
	contains 'LoadCredential=tailscale-authkey:/etc/homelab/tailscale-authkey' "$unit"
	contains '--auth-key=file:${CREDENTIALS_DIRECTORY}/tailscale-authkey' "$unit"
	contains '--ssh=false' "$unit"
	contains 'ConditionPathExists=/etc/homelab/tailscale-authkey' "$unit"
	# The key is the operator's: the unit reads it, the image must not carry it.
	run test -e "$edge_rootfs/etc/homelab/tailscale-authkey"
	assert_failure
	# The marker is what makes the boot after a failed join try again, and what
	# the tailscale0 binding is conditioned on.
	contains 'ConditionPathExists=!/var/lib/homelab/tailscale-enrolled' "$unit"
	contains 'touch /var/lib/homelab/tailscale-enrolled' "$unit"
}

# COPY preserves the mode, so a helper committed 0644 is a unit that fails
# 203/EXEC at boot rather than at review time -- the failure the server's rootfs
# programs are checked for.
@test "the edge rootfs programs are committed executable" {
	for program in "$edge_rootfs/usr/libexec/firewall-zones" \
		"$edge_rootfs/usr/libexec/firewall-bind" \
		"$edge_rootfs/usr/libexec/firewall-prejoin"; do
		mode=$(git ls-files -s "$program" | cut -d' ' -f1)
		[[ $mode == 100755 ]] || fail "$program is committed as ${mode:-untracked}, not 100755"
	done
	contains 'chmod 0755 /usr/libexec/firewall-zones /usr/libexec/firewall-bind' \
		"$edge_containerfile"
	contains 'chmod 0755 /usr/libexec/firewall-prejoin' "$edge_containerfile"
	contains 'chmod 0755 /usr/libexec/deploy-page' "$edge_containerfile"
}

# The daily update is enabled like every other unit in the image, and it reads the
# shared state library and the Python tooling source the Containerfile copies in.
@test "the edge image enables the daily image update and ships what it reads" {
	contains '      image-update.timer \' "$edge_containerfile"
	contains 'COPY units/tooling/src/ /usr/lib/homelab/tooling-src/' "$edge_containerfile"
	contains 'COPY units/tooling/shims/deploy-page.sh /usr/libexec/deploy-page' "$edge_containerfile"
	local out=$BATS_TEST_TMPDIR/units
	render_plane edge "$out"
	contains 'ExecStart=/usr/bin/bootc upgrade --apply --soft-reboot=auto' "$out/image-update.service"
	refute grep -qE 'skopeo|bootc switch' "$out/image-update.service"
	# The counter is re-armed at rest by a unit the image enables.
	contains '      boot-counter-arm.service \' "$edge_containerfile"
}

@test "the edge Containerfile copies the whole rootfs and gates the build on it" {
	contains 'COPY hosts/edge/rootfs/ /' "$edge_containerfile"
	contains 'dnf5 -y --setopt=install_weak_deps=False install caddy' "$edge_containerfile"
	# firewalld's own validator is the only thing that proves the shipped zones
	# parse; the copies it checks are removed so the image leaves no zone in /etc
	# for bootc to freeze.
	contains 'firewall-offline-cmd --set-default-zone=drop' "$edge_containerfile"
	contains 'firewall-offline-cmd --check-config' "$edge_containerfile"
	contains 'rm -f /etc/firewalld/zones/public.xml /etc/firewalld/zones/tailscale.xml' \
		"$edge_containerfile"
	# sshd's drop-in is parsed at build time, the same way the server's is.
	contains 'sshd -t -o HostKey="$tmp/hostkey"' "$edge_containerfile"
}

# The build hash is the classifier's boot set, derived from the Containerfile's
# own COPY lines. A tree the image copies and the classifier does not call boot
# would leave the image stale; test_publish_scope.py owns that derivation, and this
# holds the edge's concrete inputs to it.
@test "the edge build hashes every path its Containerfile copies" {
	run env PYTHONPATH="$repo_root/units/tooling/src" python3 -m homelab.tooling.cli boot-inputs --host edge --list
	assert_success
	assert_output --partial 'hosts/edge/Containerfile'
	assert_output --partial 'hosts/edge/rootfs/'
	assert_output --partial 'units/platform/state/pins.env'
}

# The Syncthing GUI's route goes through a loopback proxy and nothing else (design
# #897, T1/T2). Serve forwards the client's Host unchanged, so the route reaches the
# GUI through a proxy that rewrites that header; the GUI's own check is on, enforced
# at every boot. What makes it true is four shipped pieces -- the Caddyfile and the
# port label this image's, the proxy the Materia component's, the enforcement the
# runtime image's (SDLC #1241) -- and this pins all of them plus the build gate that
# proves the config parses: a Caddyfile that does not would be a crash-loop on the
# box, not a failed review.
@test "the server image ships a loopback proxy in front of the Syncthing GUI" {
	contains 'dnf5 -y --setopt=install_weak_deps=False install caddy' "$server_containerfile"
	contains 'caddy validate --config /usr/share/homelab/syncthing-gui.Caddyfile' \
		"$server_containerfile"
	# The proxy is a Materia component unit: the image's enable list cannot name it.
	if grep -qF 'syncthing-gui-proxy.service' "$server_containerfile"; then
		fail "the server image still enables the GUI proxy: it is a Materia component"
	fi
	run test -s apps/materia/components/syncthing/syncthing-gui-proxy.service
	assert_success
	contains '      selinux-caddy-proxy.service \' "$server_containerfile"
	# The enforcement is the runtime image's: the proxy's Requires= names a unit a
	# Quadlet of that image generates, and the bootc image ships neither the program
	# nor the unit it ran (SDLC #1241).
	contains 'COPY units/tooling/src/homelab/tooling/ /usr/lib/homelab/tooling-src/homelab/tooling/' \
		"$runtime_containerfile"
	contains 'for command in source-watch syncthing-hostcheck agent-config-seed; do' \
		"$runtime_containerfile"
	if grep -qF 'syncthing-hostcheck' "$server_containerfile"; then
		fail "the server image still ships the host check: it is the runtime image's"
	fi

	# One listener, on loopback, rewriting the one header the GUI checks. The site
	# address must be hostless: Caddy matches it against the request Host, and
	# Serve forwards `sync.<tailnet>`, so a `127.0.0.1` address answers an empty
	# 200 to every Serve request before the reverse_proxy runs. `bind` is what
	# keeps the listener loopback-only; a bind on 0.0.0.0 would publish the GUI
	# past the firewall.
	cfg=hosts/server/rootfs/usr/share/homelab/syncthing-gui.Caddyfile
	run test -s "$cfg"
	assert_success
	contains 'admin off' "$cfg"
	contains 'auto_https off' "$cfg"
	contains 'http://:8385 {' "$cfg"
	contains 'bind 127.0.0.1' "$cfg"
	contains 'reverse_proxy 127.0.0.1:8384 {' "$cfg"
	contains 'header_up Host 127.0.0.1:8384' "$cfg"
	run grep -qxF 'http://127.0.0.1:8385 {' "$cfg"
	assert_failure

	# The unit runs the package's account, restarts a dead proxy, passes the
	# shipped config, and grants no capability: 8385 is above 1024 and
	# loopback-only, so there is nothing for a capability to buy.
	unit=apps/materia/components/syncthing/syncthing-gui-proxy.service
	contains 'User=caddy' "$unit"
	contains 'Restart=on-failure' "$unit"
	contains '--config /usr/share/homelab/syncthing-gui.Caddyfile' "$unit"
	# `syncthing.service` is the Quadlet unit of apps/materia/components/syncthing/syncthing.container;
	# ContainerName=syncthing names the container, not the unit.
	grep -qE '^After=(\S+ )*syncthing\.service( |$)' "$unit" ||
		fail "the proxy is not ordered after the GUI's unit"
	# Both assignments empty: a capability here is a privilege a loopback bind on
	# a port above 1024 does not need.
	if grep -qE '^(AmbientCapabilities|CapabilityBoundingSet)=[[:space:]]*[^[:space:]]' "$unit"; then
		fail "$unit grants a capability the loopback bind does not need"
	fi

	# The port label ships as its own unit and is installed by the directory COPY,
	# enabled with its siblings. The image bakes the labels into its store (SDLC
	# #1374); the unit only converges a host whose store lost one, through the
	# shared helper, so a healthy boot performs no write.
	label=hosts/server/units/systemd/selinux-caddy-proxy.service
	run test -s "$label"
	assert_success
	contains 'COPY hosts/server/units/systemd/ /usr/lib/systemd/system/' "$server_containerfile"
	contains 'ExecStart=/usr/libexec/selinux-policy-converge ports' "$label"
	# Both halves of the path: Caddy binds 8385 (name_bind) and forwards to the
	# GUI's 8384 (name_connect), and each is denied without the http_port_t label.
	helper=units/tooling/src/homelab/tooling/server_services.py
	contains 'PROXY_PORTS = (8385, 8384)' "$helper"
	contains '"semanage", "port", "-a", "-t", "http_port_t", "-p", "tcp", str(port)' "$helper"
	# The write is the helper's; the unit may not run it directly.
	if grep -qE 'semanage port -[am]' "$label"; then
		fail "$label writes a port label directly: the converge helper owns the write"
	fi
	# The label is written by a binary the base must carry; the image asserts it at
	# build time rather than finding out at a boot that cannot bind.
	contains 'test -x /usr/bin/semanage' "$server_containerfile"
	if grep -qxF 'selinux-caddy-proxy.service' \
		hosts/server/rootfs/usr/share/homelab/deploy-units.txt; then
		fail "the port label is a deploy unit: a label it could not write must not roll an image back"
	fi

	# Not a deploy unit: a proxy that is down is a broken route, not a host that
	# rolled back onto an image that deployed cleanly. There is no host route left
	# to fall back to, which is why the enforcement unit is required by the proxy.
	if grep -qxF 'syncthing-gui-proxy.service' \
		hosts/server/rootfs/usr/share/homelab/deploy-units.txt; then
		fail "the GUI proxy is a deploy unit: it would roll back a healthy host"
	fi
	if grep -qxF 'syncthing-hostcheck.service' \
		hosts/server/rootfs/usr/share/homelab/deploy-units.txt; then
		fail "the host-check unit is a deploy unit: a config it cannot read must not roll an image back"
	fi

	# The bypass the GUI used to run with is gone from every shipped route: no host
	# port 10000, and the Serve table names the Service only.
	if grep -qF '[10000]=' apps/materia/components/host-jobs/tailscale-serve.sh; then
		fail "the Serve script still declares a host route on 10000"
	fi
}

# The agent runtime carries its own todo interface (SDLC #1000). The tarball is
# pinned by checksum instead of Debian's todotxt-cli 2.11.0-2, which sources
# ./VERSION-FILE from the CWD the agent can write (GHSA-pm3w-5f88-pwpq).
agent_containerfile=apps/images/agent-runtime/Containerfile
agent_todo_cfg=apps/images/agent-runtime/todo.cfg
agent_todo=apps/images/agent-runtime/todo

@test "the agent runtime installs the pinned todo.txt-cli release" {
	contains 'ARG TODOTXT_VERSION=2.14.0' "$agent_containerfile"
	contains 'ARG TODOTXT_SHA256=71a703ecbf79a163f1aa9b831e7ea0e6036cdbb06fdfc6b5c3502b627efb873d' "$agent_containerfile"
	contains 'sha256sum -c -' "$agent_containerfile"
	contains 'COPY apps/images/agent-runtime/todo.cfg /etc/todo/config' "$agent_containerfile"
	contains 'COPY apps/images/agent-runtime/todo /usr/local/bin/todo' "$agent_containerfile"
}

@test "the agent todo config writes the shared list" {
	contains 'TODO_DIR=/srv/files/todos' "$agent_todo_cfg"
	contains 'TODOTXT_AUTO_ARCHIVE=0' "$agent_todo_cfg"
	contains 'TODOTXT_DATE_ON_ADD=1' "$agent_todo_cfg"
	run grep -qE '^export TODOTXT_SED_COMMAND' "$agent_todo_cfg"
	assert_failure
}

@test "the agent todo wrapper pins the config and serializes writers" {
	contains 'flock -x 9' "$agent_todo"
	contains 'todo.sh -d /etc/todo/config' "$agent_todo"
	run shellcheck "$agent_todo"
	assert_success
}
