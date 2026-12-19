#!/usr/bin/env bats
# bats file_tags=image
# The edge image's checker, and the mutations it must refuse (SDLC #939, T5).
#
# hosts/edge/check.sh carries the edge's static invariants onto the image, its
# check/<subject>.sh sections sourced by that one driver:
# the Caddyfile's shape, the firewalld zones, the sshd policy, the units, plus the
# Caddyfile's path, the absent secret, the base-tag doctrine and
# `bootc container lint`. The suite is selected through tests/tags.tsv, so the
# one `check` job of .github/workflows/ci.yml runs it on every pull request that
# touches the edge tree; the checker asserts that wiring itself, and the mutation
# below reverts it.
#
# A check that cannot fail for the reason it exists is worse than no check, so
# every assertion has at least one mutation here: the fixture is a copy of the
# tree the checker reads, one thing is reverted, and the run must fail naming the
# invariant that owned it.
#
#   bats hosts/edge/tests/edge-image.bats
load ../../../tests/helpers

load ../../../tests/helpers-register
load ../../../tests/helpers-systemd
checker=hosts/edge/check.sh

# fixture <dir>: the tree the checker derives from its own location (repo,
# Containerfile, pins, build script, this host's caller and the reusable
# definition it calls) and nothing else. The unit-path section ships inside
# hosts/edge/check/, so it arrives with the `cp -a hosts/edge/.` below; it reads
# the table, the bootstrap script and the runbook the table's reasons name, and
# the last two are not part of the fixture.
fixture() {
    local dir=$1
    mkdir -p "$dir/hosts/edge" "$dir/apps" "$dir/infra/lib" "$dir/infra/scripts" "$dir/infra/scripts/check" "$dir/docs" "$dir/.github/workflows"
    cp -a hosts/edge/. "$dir/hosts/edge/"
    cp -a apps/gateway apps/materia "$dir/apps/"
    cp infra/lib/pins.env "$dir/infra/lib/"
    # the plane is rendered from these at check time, so a mutation of either
    # has to reach the checker; the payload rows read the table through this
    # checkout's reader
    cp -a infra/lib/hosts.d infra/lib/systemd infra/lib/shell "$dir/infra/lib/"
    cp -a infra/lib/greenboot "$dir/infra/lib/"
    cp infra/scripts/build-image.sh infra/scripts/edge-bootstrap.sh "$dir/infra/scripts/"
    cp -a infra/scripts/check/. "$dir/infra/scripts/check/"
    cp infra/scripts/lib "$dir/infra/scripts/" 2>/dev/null || true
    cp .github/workflows/publish-edge-image.yml "$dir/.github/workflows/"
    cp .github/workflows/publish-bootc.yml "$dir/.github/workflows/"
    cp .github/workflows/ci.yml "$dir/.github/workflows/"
}

@test "the edge checker passes on the tree as committed" {
    run bash "$checker"
    assert_success
    refute_output --partial 'FAIL'
    # The lint is the image's own analysis: outside the image the run proves the
    # assertions and says so, rather than skipping silently.
    assert_output --partial 'skip bootc container lint'
    assert_output --partial '0 failed'
    # CI invokes it by path, so the mode is part of the contract.
    run git ls-files -s "$checker"
    assert_output --partial '100755'
}

@test "the edge checker skips the lint on request" {
    run bash "$checker" --no-lint
    assert_success
    assert_output --partial 'skip bootc container lint (disabled by --no-lint)'
}

# The same checker runs inside the built image, where there is no repository
# checkout above it: the content rows assert the shipped rootfs, the build-side
# rows say they skipped instead of failing, and the lint is what that run adds.
@test "the edge checker runs against a shipped rootfs with no repository" {
    local img=$BATS_TEST_TMPDIR/image bin=$BATS_TEST_TMPDIR/bin
    mkdir -p "$img" "$bin"
    cp -a hosts/edge/rootfs/. "$img/"
    # the plane is rendered at build time, so an image root holds what the build
    # installed; this fixture stands in for that
    render_plane edge "$img/usr/lib/systemd/system"
    cp "$checker" "$bin/check.sh"
    run bash "$bin/check.sh" --root "$img" --no-lint
    assert_success
    assert_output --partial 'skip the base is a stream tag'
    assert_output --partial 'skip no secret, key or operator file is in the image'
    assert_output --partial 'skip the shipped zones are parsed by firewalld at build'
}

# mutation_fails <fragment> <path> <op> [arg]: copy the tree, apply one mutation,
# and require the run to fail naming <fragment>. `sed` takes a GNU sed -E script,
# `append` a line, `touch` creates an empty file (its parent too). Other invariants
# may fail too when they share the mutated fact; what matters is that the one
# owning this fact is among them.
mutation_fails() {
    local fragment=$1 path=$2 op=$3 arg=${4:-}
    local dir=$BATS_TEST_TMPDIR/repo file
    rm -rf "$dir"
    fixture "$dir"
    file=$dir/$path
    case $op in
        sed) sed -i -E -- "$arg" "$file" || fail "mutation sed failed: $arg" ;;
        append) printf '%s\n' "$arg" >>"$file" || fail "mutation append failed: $arg" ;;
        touch) mkdir -p "$(dirname "$file")" && : >"$file" || fail "mutation touch failed: $path" ;;
        *) fail "unknown mutation op $op" ;;
    esac
    run bash "$dir/hosts/edge/check.sh" --no-lint
    assert_failure
    assert_output --partial "FAIL $fragment"
}

mutations() {
    while IFS='|' read -r description fragment path op arg; do
        [[ -n $description ]] || continue
        case $description in '#'*) continue ;; esac
        register "a mutation is refused: $description" mutation_fails "$fragment" "$path" "$op" "$arg"
    done <<'EOF'
the unit stops validating the Caddyfile|the Caddyfile validates at build and before every start|hosts/edge/rootfs/usr/lib/systemd/system/caddy.service.d/10-homelab.conf|sed|\#^ExecStartPre=/usr/bin/caddy validate#d
the P-384 key type is dropped|every public name requests a P-384 certificate|apps/materia/components/gateway/Caddyfile|sed|\#^[[:space:]]*key_type p384$#d
the TLS floor is dropped|every public name requests a P-384 certificate|apps/materia/components/gateway/Caddyfile|sed|\#^[[:space:]]*protocols tls1\.2 tls1\.3$#d
the photos name is renamed|Caddy serves photos.sammohr.dev|apps/materia/components/gateway/Caddyfile|sed|s#^photos\.sammohr\.dev#photos.example.dev#
the opds name is renamed|Caddy serves opds.sammohr.dev|apps/materia/components/gateway/Caddyfile|sed|s#^opds\.sammohr\.dev#opds.example.dev#
the MTA-STS name is renamed|Caddy serves mta-sts.sammohr.dev|apps/materia/components/gateway/Caddyfile|sed|s#^mta-sts\.sammohr\.dev#mta-sts.example.dev#
the MTA-STS policy names the wrong MX|the MTA-STS name serves the edge policy and nothing else|apps/materia/components/gateway/Caddyfile|sed|s#^mx: us1-smtp\.messagingengine\.com$#mx: mail.example.com#
the MTA-STS name answers every path|the MTA-STS name serves the edge policy and nothing else|apps/materia/components/gateway/Caddyfile|sed|s#^[[:space:]]*respond 404$##
the MTA-STS document answers a status a sender discards|the MTA-STS name serves the edge policy and nothing else|apps/materia/components/gateway/Caddyfile|sed|s#^POLICY$#POLICY 500#
the MTA-STS policy names a second MX|the MTA-STS name serves the edge policy and nothing else|apps/materia/components/gateway/Caddyfile|sed|s#^mx: us1-smtp\.messagingengine\.com$#mx: us1-smtp.messagingengine.com\nmx: mail.example.com#
the recovery name is renamed|Caddy serves recovery.sammohr.dev|apps/materia/components/gateway/Caddyfile|sed|s#^recovery\.sammohr\.dev#recovery.example.dev#
the bootstrap name is renamed|Caddy serves bootstrap.sammohr.dev|apps/materia/components/gateway/Caddyfile|sed|s#^bootstrap\.sammohr\.dev#bootstrap.example.dev#
the bootstrap redirect stops pointing at the script|the bootstrap name redirects to the user bootstrap script|apps/materia/components/gateway/Caddyfile|sed|s#user/scripts/bootstrap\.sh 302#user/scripts/other.sh 302#
the apex name is renamed|Caddy serves sammohr.dev|apps/materia/components/gateway/Caddyfile|sed|s#^sammohr\.dev \{#sammohr.example.dev {#
the apex serves the wrong root|the apex serves the personal-site bytes|apps/materia/components/gateway/Caddyfile|sed|s#root \* /var/lib/materia/components/gateway/site#root * /srv/public#
the apex stops serving files|the apex serves the personal-site bytes|apps/materia/components/gateway/Caddyfile|sed|\#^[[:space:]]*file_server$#d
the apex drops its Content-Security-Policy|the apex serves the personal-site bytes|apps/materia/components/gateway/Caddyfile|sed|\#Content-Security-Policy#d
the resume name is renamed|Caddy serves resume.sammohr.dev|apps/materia/components/gateway/Caddyfile|sed|s#^resume\.sammohr\.dev#resume.example.dev#
the resume redirect answers a permanent code|the resume name redirects to the release asset|apps/materia/components/gateway/Caddyfile|sed|s#samuel-mohr-resume\.pdf 302#samuel-mohr-resume.pdf 301#
the resume redirect points at another asset|the resume name redirects to the release asset|apps/materia/components/gateway/Caddyfile|sed|s#releases/latest/download/samuel-mohr-resume\.pdf#releases/latest/download/other.pdf#
the keyboards name is renamed|Caddy serves keyboards.sammohr.dev|apps/materia/components/gateway/Caddyfile|sed|s#^keyboards\.sammohr\.dev#keyboards.example.dev#
the www name is renamed|Caddy serves www.sammohr.dev|apps/materia/components/gateway/Caddyfile|sed|s#^www\.sammohr\.dev#www.example.dev#
the keyboards redirect answers a temporary code|the keyboards name redirects to the repository|apps/materia/components/gateway/Caddyfile|sed|s#smores56/keyboards 301#smores56/keyboards 302#
the keyboards redirect points at another repository|the keyboards name redirects to the repository|apps/materia/components/gateway/Caddyfile|sed|s#smores56/keyboards#smores56/other#
the www redirect answers a temporary code|the www name redirects to the apex, path preserved|apps/materia/components/gateway/Caddyfile|sed|s#sammohr\.dev\{uri\} 301#sammohr.dev{uri} 302#
the www redirect points at another host|the www name redirects to the apex, path preserved|apps/materia/components/gateway/Caddyfile|sed|s#https://sammohr\.dev\{uri\}#https://example.dev{uri}#
Immich proxies the host instead of its Service|Caddy proxies Immich to the Service upstream|apps/materia/components/gateway/Caddyfile|sed|s#reverse_proxy \{\$IMMICH_UPSTREAM\}#reverse_proxy https://smortress.example#
OPDShelf proxies the host instead of its Service|Caddy proxies OPDShelf to the Service upstream|apps/materia/components/gateway/Caddyfile|sed|s#reverse_proxy \{\$OPDS_UPSTREAM\}#reverse_proxy https://smortress.example#
the recovery reader leaves loopback|Caddy serves the recovery view from the local file server|apps/materia/components/gateway/Caddyfile|sed|s#forward_auth 127.0.0.1:9898#forward_auth 127.0.0.1:9999#
the recovery view is proxied to the reader instead of the file server|Caddy serves the recovery view from the local file server|apps/materia/components/gateway/Caddyfile|sed|s#reverse_proxy 127\.0\.0\.1:3923#reverse_proxy 127.0.0.1:9898#
the lock endpoint stops reaching the reader|Caddy serves the recovery view from the local file server|apps/materia/components/gateway/Caddyfile|sed|s#reverse_proxy 127\.0\.0\.1:9898#reverse_proxy 127.0.0.1:9999#
Caddy reads the view with file_server again|Caddy serves the recovery view from the local file server|apps/materia/components/gateway/Caddyfile|sed|s#handle /lock \{#file_server\n\thandle /lock {#
the /raw handler comes back|Caddy serves the recovery view from the local file server|apps/materia/components/gateway/Caddyfile|sed|s#/lock#/raw#g
the /tar handler comes back|Caddy serves the recovery view from the local file server|apps/materia/components/gateway/Caddyfile|sed|s#/lock#/tar#g
the recovery name is indexable again|Caddy serves the recovery view from the local file server|apps/materia/components/gateway/Caddyfile|sed|\#X-Robots-Tag noindex#d
the HTTP-01 challenge comes back|Caddy never answers the HTTP-01 challenge|apps/materia/components/gateway/Caddyfile|sed|\#disable_http_challenge#d
the admin API comes back|Caddy has no admin API|apps/materia/components/gateway/Caddyfile|sed|\#admin off#d
the builder name is renamed|Caddy serves builder.sammohr.dev with separate PR/main mTLS and no private API|apps/materia/components/gateway/Caddyfile|sed|s#^builder\.sammohr\.dev#builder.example.dev#
the builder stops allowing CA requests without a client certificate|Caddy serves builder.sammohr.dev with separate PR/main mTLS and no private API|apps/materia/components/gateway/Caddyfile|sed|s#mode verify_if_given#mode require_and_verify#
the builder trusts the PR root for both tiers|Caddy serves builder.sammohr.dev with separate PR/main mTLS and no private API|apps/materia/components/gateway/Caddyfile|sed|s#pem_file /etc/caddy/builder/main-root\.crt#pem_file /etc/caddy/builder/pr-root.crt#g
the builder stops re-originating the PR bridge certificate|Caddy serves builder.sammohr.dev with separate PR/main mTLS and no private API|apps/materia/components/gateway/Caddyfile|sed|\#tls_client_auth /etc/caddy/builder/pr-bridge.crt /etc/caddy/builder/pr-bridge.key#d
the builder CA path stops stripping its prefix|Caddy serves builder.sammohr.dev with separate PR/main mTLS and no private API|apps/materia/components/gateway/Caddyfile|sed|s#handle_path /ca/pr/\*#handle /ca/pr/*#
the builder exposes the private health API|Caddy serves builder.sammohr.dev with separate PR/main mTLS and no private API|apps/materia/components/gateway/Caddyfile|sed|s#respond 403#reverse_proxy 127.0.0.1:50061#
the builder sends PR execution to the cache upstream|Caddy serves builder.sammohr.dev with separate PR/main mTLS and no private API|apps/materia/components/gateway/Caddyfile|sed|s#reverse_proxy \{\$BUILDER_PR_EXEC_UPSTREAM\}#reverse_proxy {$BUILDER_PR_CACHE_UPSTREAM}#
the builder stops routing PR capabilities to the execution listener|Caddy serves builder.sammohr.dev with separate PR/main mTLS and no private API|apps/materia/components/gateway/Caddyfile|sed|s# /build\.bazel\.remote\.execution\.v2\.Capabilities/\*##g
the builder stops routing main operations to the execution listener|Caddy serves builder.sammohr.dev with separate PR/main mTLS and no private API|apps/materia/components/gateway/Caddyfile|sed|s# /google\.longrunning\.Operations/\*##g
an eleventh public name is added|Caddy serves exactly the ten public names|apps/materia/components/gateway/Caddyfile|append|extra.sammohr.dev {
a site proxies 443|no site proxies 443|apps/materia/components/gateway/Caddyfile|append|:443 {
a site answers plain HTTP|no site answers plain HTTP|apps/materia/components/gateway/Caddyfile|append|http://photos.sammohr.dev {
Caddy redirects from 80 again|Caddy never binds port 80|apps/materia/components/gateway/Caddyfile|sed|\#auto_https disable_redirects#d
the operator env file ships in the image|the Caddy environment file is the operator's, at /etc/caddy/site.env|hosts/edge/rootfs/etc/caddy/site.env|touch|
the unit stops reading the env file|the Caddy environment file is the operator's, at /etc/caddy/site.env|hosts/edge/rootfs/usr/lib/systemd/system/caddy.service.d/10-homelab.conf|sed|\#^EnvironmentFile=/etc/caddy/site.env#d
a Caddyfile is shipped under /etc|the Caddyfile ships outside /etc|hosts/edge/rootfs/etc/caddy/Caddyfile|touch|
the default zone becomes public|the default firewalld zone is drop|hosts/edge/rootfs/usr/libexec/firewall-zones|sed|s#DefaultZone=drop#DefaultZone=public#g
the public zone gains the stock ssh service|the public zone carries no service|hosts/edge/rootfs/usr/share/homelab/firewalld/zones/public.xml|append|<service name="ssh"/>
the public zone opens 80|443 is the only public service|hosts/edge/rootfs/usr/share/homelab/firewalld/zones/public.xml|append|<port port="80" protocol="tcp"/>
41641 is opened over tcp|41641/udp is open for a direct WireGuard path|hosts/edge/rootfs/usr/share/homelab/firewalld/zones/public.xml|sed|s#port="41641" protocol="udp"#port="41641" protocol="tcp"#
the public zone opens 22|22 is never accepted from a public interface|hosts/edge/rootfs/usr/share/homelab/firewalld/zones/public.xml|append|<port port="22" protocol="tcp"/>
tailscale0 is no longer bound|the tailnet interface is the only interface accepted|hosts/edge/rootfs/usr/share/homelab/firewalld/zones/tailscale.xml|sed|\#<interface name="tailscale0"/>#d
ICMP echo is blocked again|the public zone accepts ICMP echo, by block inversion|hosts/edge/rootfs/usr/share/homelab/firewalld/zones/public.xml|sed|\#<icmp-block name="echo-request"/>#d
the build stops parsing the zones|the shipped zones are parsed by firewalld at build|hosts/edge/Containerfile|sed|\#firewall-offline-cmd --check-config#d
sshd accepts a password|sshd refuses passwords|hosts/edge/rootfs/etc/ssh/sshd_config.d/05-edge-hardening.conf|sed|s#^PasswordAuthentication no#PasswordAuthentication yes#
root logs in with a password|sshd refuses a root password login|hosts/edge/rootfs/etc/ssh/sshd_config.d/05-edge-hardening.conf|sed|s#^PermitRootLogin prohibit-password#PermitRootLogin yes#
a firewall unit is no longer enabled|every unit the edge needs is enabled|hosts/edge/Containerfile|sed|\#^[[:space:]]*firewall-public\.service#d
an auth key enters the image|no secret, key or operator file is in the image|hosts/edge/rootfs/etc/ssh/sshd_config.d/05-edge-hardening.conf|append|tskey-auth-k123CNTRL-0123456789abcdef
the base becomes :latest|the base is a stream tag and the build records its digest|infra/lib/pins.env|sed|s#^EDGE_TAG=stable#EDGE_TAG=latest#
the base becomes a pinned digest|the base is a stream tag and the build records its digest|infra/lib/pins.env|sed|s#^EDGE_TAG=stable#stable@sha256:0000000000000000000000000000000000000000000000000000000000000000#
no pull_request workflow runs the image area|a pull_request workflow runs this checker on the edge tree|.github/workflows/ci.yml|sed|\#^  pull_request:$#d
the image update timer is no longer enabled|the daily image update ships|hosts/edge/Containerfile|sed|\#^[[:space:]]*image-update\.timer#d
the image update timer goes back to a quarter-hour poll|the daily image update ships|infra/lib/hosts.d/edge.env|sed|s#^PLANE_ONCALENDAR=.*#PLANE_ONCALENDAR="*-*-* *:0/15:00"#
the edge stops applying its update|the daily image update ships|infra/lib/hosts.d/edge.env|sed|s#^PLANE_UPGRADE_ARGS=" --apply --soft-reboot=auto"#PLANE_UPGRADE_ARGS=""#
the window demands a soft reboot it may not be able to take|the daily image update ships|infra/lib/hosts.d/edge.env|sed|s#--soft-reboot=auto#--soft-reboot=required#
the expected restart is a failure again|the daily image update ships|infra/lib/systemd/units/image-update.service.in|sed|\#^SuccessExitStatus=SIGTERM#d
the vendor update timer is not masked|the daily image update ships|hosts/edge/Containerfile|sed|s#bootc-fetch-apply-updates\.timer##
the Caddy storage directory is not created|every path the units name is created before boot|hosts/edge/rootfs/etc/tmpfiles.d/homelab.conf|sed|\#^d /var/lib/caddy #d
a unit names a path nothing creates|every path the units name is created before boot|infra/lib/systemd/units/image-update.service.in|append|ReadWritePaths=/var/lib/nothere
the caddy unit stops naming its storage directory|every path the units name is created before boot|hosts/edge/rootfs/usr/lib/systemd/system/caddy.service.d/10-homelab.conf|sed|\#^ReadWritePaths=/var/lib/caddy#d
the recovery view is mounted writable|the copyparty unit serves the view read-only from loopback|apps/materia/components/gateway/copyparty.service|sed|s#/run/recovery/view::r#/run/recovery/view::rw#
copyparty reads the forwarded credentials|the copyparty unit serves the view read-only from loopback|apps/materia/components/gateway/copyparty.service|sed|s# --no-bauth##
copyparty indexes the view|the copyparty unit serves the view read-only from loopback|apps/materia/components/gateway/copyparty.service|sed|s# -v /run/recovery/view::r# -e2dsa -v /run/recovery/view::r#
copyparty writes thumbnails into the view|the copyparty unit serves the view read-only from loopback|apps/materia/components/gateway/copyparty.service|sed|s# --no-thumb##
copyparty keeps its history inside the view|the copyparty unit serves the view read-only from loopback|apps/materia/components/gateway/copyparty.service|sed|s#--hist /var/lib/copyparty/hist#--hist /run/recovery/view/.hist#
the file server renders the corpus HTML inline|the copyparty unit serves the view read-only from loopback|apps/materia/components/gateway/copyparty.service|sed|s# --no-html##
the gate forwards the family password to the file server|Caddy serves the recovery view from the local file server|apps/materia/components/gateway/Caddyfile|sed|\#header_up -Authorization#d
the reader gets a private mount namespace again|the reader mounts the view where the file server can see it|apps/materia/components/gateway/recovery.service|append|ProtectSystem=strict
a line falls out of a RUN chain|the Containerfile RUN chains are intact|hosts/edge/Containerfile|append|    echo orphaned
the file server leaves loopback|the copyparty unit serves the view read-only from loopback|apps/materia/components/gateway/copyparty.service|sed|s#-i 127.0.0.1#-i 0.0.0.0#
the component manifest drops the apply script|the generated gateway component owns the runtime state|apps/materia/components/gateway/MANIFEST.toml|sed|\#^Scripts = \["caddy-apply.sh"\]#d
the component manifest drops a service|the generated gateway component owns the runtime state|apps/materia/components/gateway/MANIFEST.toml|sed|\#^Service = "recovery.service"#d
the image copies the generated component|the generated gateway component owns the runtime state|hosts/edge/Containerfile|append|COPY apps/materia/components/gateway/ /usr/share/homelab/edge/
the edge payload manifest comes back|the edge sysext and its baseline DDI are absent|hosts/edge/sysext/payload.tsv|touch|
the edge sysext publish caller comes back|the edge sysext and its baseline DDI are absent|.github/workflows/publish-edge-sysext.yml|touch|
the edge sysext facts come back|the edge sysext and its baseline DDI are absent|infra/lib/hosts.d/edge.env|append|SYSEXT_NAME=edge
the signed-sysext drop-in comes back|the edge sysext and its baseline DDI are absent|hosts/edge/rootfs/usr/lib/systemd/system/systemd-sysext.service.d/10-signed.conf|touch|
the boot image ships a baseline DDI|the edge sysext and its baseline DDI are absent|hosts/edge/Containerfile|append|COPY build/baseline/ /run/build/baseline/
the controller stops touching the first-sync marker|greenboot waits for the first successful Materia sync|hosts/edge/units/systemd/gateway-update.service|sed|\#^ExecStartPost=/usr/bin/touch /var/lib/materia/first-sync.complete#d
greenboot is no longer ordered after the controller|greenboot waits for the first successful Materia sync|hosts/edge/rootfs/usr/lib/systemd/system/greenboot-healthcheck.service.d/10-materia.conf|sed|\#^After=gateway-update.service#d
the controller timer is no longer enabled|the image keeps the boot contract and delegates component units|hosts/edge/Containerfile|sed|\#^[[:space:]]*gateway-update\.timer#d
the image enables a component unit|the image keeps the boot contract and delegates component units|hosts/edge/Containerfile|sed|s#^      firewall-zones\.service#      copyparty.service \\\n      firewall-zones.service#
the tmpfiles fragment writes component wants links|the file server and reader units start from the Materia component|hosts/edge/rootfs/etc/tmpfiles.d/homelab.conf|append|L /etc/systemd/system/multi-user.target.wants/recovery.service - - - - /usr/lib/systemd/system/recovery.service
the Materia scripts directory loses its label|the file server and reader units start from the Materia component|hosts/edge/rootfs/etc/tmpfiles.d/homelab.conf|sed|\#^Z /var/lib/materia/scripts#d
the controller names another hostname|the image keeps the boot contract and delegates component units|hosts/edge/units/systemd/gateway-update.service|sed|s#^  --env MATERIA_HOSTNAME=smoresnet#  --env MATERIA_HOSTNAME=elsewhere#
the build stops proving the file server serves the view|the build proves the shipped copyparty serves the view|hosts/edge/Containerfile|sed|\#copyparty-smoke#d
the smoke step mounts the view writable|the build proves the shipped copyparty serves the view|hosts/edge/Containerfile|sed|s#::r"#::rw"#
the smoke step stops disabling thumbnails|the build proves the shipped copyparty serves the view|hosts/edge/Containerfile|sed|s#--no-thumb ##
EOF
}

mutations
