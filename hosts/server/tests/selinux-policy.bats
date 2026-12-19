#!/usr/bin/env bats
# bats file_tags=core
# The boot-time SELinux convergence helper (SDLC #1374, T3). The image bakes the
# homelab module at priority 400 and the two Caddy port labels, so the boot units
# must read the store and repair only a missing piece: a write on every boot
# rebuilds /etc/selinux and defeats bootc's soft-reboot check.
#
# semodule and semanage are stubs that record their argv and answer from a state
# file, so a case reads back the exact command a repair would run and proves the
# converged path issues none.
#
#   bats hosts/server/tests/selinux-policy.bats
load ../../../tests/helpers

load ../../../tests/helpers-assert
script=hosts/server/scripts/selinux-policy-converge.sh

setup() {
    [ -x "$script" ]
    work=$BATS_TEST_TMPDIR
    bin=$work/bin
    log=$work/calls.log
    modules=$work/modules
    ports=$work/ports
    add_fail=''
    install -d "$bin"
    : >"$log"
    : >"$modules"
    : >"$ports"
    install_stubs
}

# semodule keeps its listing in $MODULE_LISTING and accepts the repair calls the
# helper makes; the invocation is what the case asserts.
install_stubs() {
    cat >"$bin/semodule" <<'STUB'
#!/usr/bin/env bash
set -u
printf 'semodule %s\n' "$*" >>"$STUB_LOG"
case ${1:-} in
    -lfull) cat "$MODULE_LISTING" ;;
    --refresh) exit 0 ;;
    -X)
        # -X <priority> -r <name> or -X <priority> -i <file>
        [[ $# -ge 4 ]] || exit 64
        ;;
    *) exit 64 ;;
esac
STUB
    cat >"$bin/semanage" <<'STUB'
#!/usr/bin/env bash
set -u
printf 'semanage %s\n' "$*" >>"$STUB_LOG"
[[ ${1:-} == port ]] || exit 64
case ${2:-} in
    -l) cat "$PORT_LISTING" ;;
    -a)
        # ADD_FAIL names a port whose add must fail because it is already
        # defined, which is how the helper reaches the modify half of the pair.
        if [[ -n ${ADD_FAIL:-} && " $* " == *" $ADD_FAIL "* ]]; then
            exit 1
        fi
        ;;
    -m) ;;
    *) exit 64 ;;
esac
STUB
    chmod 0755 "$bin/semodule" "$bin/semanage"
}

seed_modules() { printf '%s\n' "$@" >"$modules"; }
seed_ports() { printf '%s\n' "$@" >"$ports"; }

run_helper() { # <mode>
    rc=0
    out=$(env PATH="$bin:$PATH" \
        STUB_LOG="$log" MODULE_LISTING="$modules" PORT_LISTING="$ports" \
        ADD_FAIL="$add_fail" \
        bash "$script" "$1" 2>&1) || rc=$?
}

@test "a converged module store is read once and never written" {
    seed_modules $'400\thomelab\t1.0' $'100\tcontainer\t1.0'
    run_helper module
    assert_equal "$rc" 0
    assert_equal "$(cat "$log")" 'semodule -lfull'
    assert_equal "$out" ''
}

@test "a missing homelab is installed at 400 and the stale map is removed" {
    seed_modules $'100\thomelab\t1.0' $'400\tagent-nvidia-map\t1.0'
    run_helper module
    assert_equal "$rc" 0
    expected='semodule -lfull
semodule -X 100 -r homelab
semodule -X 400 -r agent-nvidia-map
semodule -X 400 -i /usr/share/selinux/homelab/homelab.cil
semodule --refresh'
    assert_equal "$(cat "$log")" "$expected"
    # A repair says why it wrote, so a recurrence names the image defect.
    assert_contains "$out" 'removing homelab at priority 100'
    assert_contains "$out" 'removing obsolete agent-nvidia-map at priority 400'
}

@test "an obsolete agent-nvidia-map is retired without reinstalling homelab" {
    seed_modules $'400\thomelab\t1.0' $'100\tagent-nvidia-map\t1.0'
    run_helper module
    assert_equal "$rc" 0
    expected='semodule -lfull
semodule -X 100 -r agent-nvidia-map
semodule --refresh'
    assert_equal "$(cat "$log")" "$expected"
}

@test "a converged port store is read once and never written" {
    seed_ports $'SELinux Port Type              Proto    Port Number' '' \
        $'http_port_t                    tcp      80, 443, 8385, 8384'
    run_helper ports
    assert_equal "$rc" 0
    assert_equal "$(cat "$log")" 'semanage port -l'
    assert_equal "$out" ''
}

@test "both missing port labels take the add half of the pair" {
    seed_ports $'http_port_t                    tcp      80, 443'
    run_helper ports
    assert_equal "$rc" 0
    expected='semanage port -l
semanage port -a -t http_port_t -p tcp 8385
semanage port -a -t http_port_t -p tcp 8384'
    assert_equal "$(cat "$log")" "$expected"
}

@test "a port defined under another type falls through to the modify half" {
    seed_ports $'http_port_t                    tcp      80, 443, 8384' \
        $'unreserved_port_t              tcp      8385'
    add_fail=8385
    run_helper ports
    assert_equal "$rc" 0
    expected='semanage port -l
semanage port -a -t http_port_t -p tcp 8385
semanage port -m -t http_port_t -p tcp 8385'
    assert_equal "$(cat "$log")" "$expected"
    run grep -q 8384 "$log"
    assert_failure
}

@test "an unknown mode is a usage error, not a write" {
    run env PATH="$bin:$PATH" STUB_LOG="$log" bash "$script" nope
    assert_failure 2
    assert_output --partial 'usage: selinux-policy-converge module|ports'
    assert_equal "$(cat "$log")" ''
}

@test "both boot units invoke the helper with their mode and keep their order" {
    grep -qxF 'ExecStart=/usr/libexec/selinux-policy-converge module' \
        hosts/server/units/systemd/selinux-nvidia-map.service &&
        grep -qxF 'Before=agent-model.service' \
        hosts/server/units/systemd/selinux-nvidia-map.service &&
        grep -qxF 'ExecStart=/usr/libexec/selinux-policy-converge ports' \
        hosts/server/units/systemd/selinux-caddy-proxy.service &&
        grep -qxF 'Before=syncthing-gui-proxy.service' \
        hosts/server/units/systemd/selinux-caddy-proxy.service &&
        grep -qxF 'After=selinux-nvidia-map.service' \
        hosts/server/units/systemd/selinux-caddy-proxy.service
}

@test "the image enables both boot units" {
    grep -qE '^[[:space:]]+selinux-nvidia-map\.service \\$' hosts/server/Containerfile &&
        grep -qE '^[[:space:]]+selinux-caddy-proxy\.service \\$' hosts/server/Containerfile
}

@test "the homelab policy allows the hub to dial the runtime-labeled agent socket" {
    grep -qF '(allow container_t container_runtime_t (unix_stream_socket (connectto)))' \
        hosts/server/rootfs/usr/share/selinux/homelab/homelab.cil
}

@test "the image labels the Materia scripts directory bin_t" {
    grep -qF "semanage fcontext -N -a -t bin_t '/var/lib/materia/scripts(/.*)?'" \
        hosts/server/Containerfile &&
        grep -qF "semanage fcontext -N -m -t bin_t '/var/lib/materia/scripts(/.*)?'" \
        hosts/server/Containerfile &&
        grep -qF 'semanage fcontext -l | awk' hosts/server/Containerfile
}

@test "tmpfiles creates and relabels the Materia scripts directory" {
    conf=hosts/server/rootfs/etc/tmpfiles.d/homelab.conf
    grep -qxF 'd /var/lib/materia 0700 root root -' "$conf" &&
        grep -qxF 'd /var/lib/materia/scripts 0755 root root -' "$conf" &&
        grep -qxF 'Z /var/lib/materia/scripts - - - -' "$conf"
}
