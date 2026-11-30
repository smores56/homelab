#!/usr/bin/env bats
# bats file_tags=core
# Serve reconciles one route set: every port, path, static directory and Service
# the script's tables declare is declared exactly once, lands in the Serve state,
# and survives the prunes; every route no table names is retired whole. The rule
# is the same for every entry, so this is one suite and a new Service is a row in
# the table below, not a new file.
#
# It also holds the refusals: a plan the verifier rejects applies nothing, and a
# port or Service the tailnet refuses stops the reconcile and fails the run.
#
# The fake, the Serve state, the drivers and the case helpers are in
# tests/core/tailscale-serve-lib.bash.
#
#   bats tests/core/tailscale-serve-reconcile.bats
load ../helpers
load ./tailscale-serve-lib

setup_file() { ts_setup_file; }
setup() { ts_setup; }

# --- the sources of truth ----------------------------------------------------
#
# The script's own tables decide the host routes, so these read them rather than
# repeat them: core_routes, core_path_routes and one `--service=` declaration per
# Service. The reviewed table below is the one thing the script cannot tell us --
# which loopback port each Service name stands for -- so it is where a Service is
# reviewed, and the prune index (declared_services) is reconciled against it.

declared_core_routes() { # the script's core_routes: "port backend" per line
    sed -n '/^declare -A core_routes=(/,/^)/p' "$script" |
        sed -nE 's/^ *\[([0-9]+)\]=([0-9]+)$/\1 \2/p'
}

declared_core_paths() { # the script's core_path_routes: "path backend" per line
    sed -n '/^declare -A core_path_routes=(/,/^)/p' "$script" |
        sed -nE 's/^ *\["([^"]+)"\]=([0-9]+)$/\1 \2/p'
}

declared_service_pairs() { # the script's --service= declarations, in order
    grep -oE -- '--service=svc:[A-Za-z0-9._-]+ --https=443 http://127\.0\.0\.1:[0-9]+' "$script" |
        sed -E 's/--service=(svc:[A-Za-z0-9._-]+) --https=443 http:\/\/127\.0\.0\.1:([0-9]+)/\1 \2/'
}

declared_services_index() { # the prune index: declared_services=(...)
    sed -n 's/^declared_services=(\(.*\))$/\1/p' "$script" |
        tr -s ' ' '\n' | sed '/^$/d' | sort | paste -sd' ' -
}

service_block() { # <resource-name>: one tailscale_service body
    sed -n "/^resource \"tailscale_service\" \"$1\" {/,/^}/p" tofu/tailscale.tf
}

# The Service set, reviewed: the tailnet name and the loopback port behind it.
# Every one answers over https/443 and every one is advertised on its own name
# rather than on a host port.
expect_services() { # "name backend", one Service per line
    cat <<'EOF'
svc:opds 8083
svc:immich 2283
svc:navidrome 4533
svc:assistant 18008
svc:agent 18007
svc:sync 8385
svc:recovery 9898
svc:terminal 8082
EOF
}

# A test collects every failure it finds and reports them together: one broken
# entry must not hide the next, and the report names each.
bad=()
report_bad() {
    ((${#bad[@]} == 0)) && return 0
    printf '%s\n' "${bad[@]}" >&2
    return 1
}

# The Serve state's handler on a host port, as the target it publishes.
host_handler() { # port path -> Proxy or Path
    jq -r --arg key "host:$1" --arg path "$2" \
        '.Web[$key].Handlers[$path] | (.Proxy // .Path // empty)' "$status" 2>/dev/null
}

# Every host route the tables declare is in the state with its backend, and the
# wallpaper directory is the only static one. Used by the refusals below, where
# the claim is that core ingress held whatever the tenant plan cost.
core_ingress_holds() {
    while IFS=' ' read -r port backend; do
        [[ -n $port ]] || continue
        [[ $(host_handler "$port" /) == "http://127.0.0.1:$backend" ]] ||
            bad+=("host:$port / -> '$(host_handler "$port" /)'")
    done < <(declared_core_routes)
    while IFS=' ' read -r path backend; do
        [[ -n $path ]] || continue
        [[ $(host_handler 443 "$path") == "http://127.0.0.1:$backend" ]] ||
            bad+=("host:443 $path -> '$(host_handler 443 "$path")'")
    done < <(declared_core_paths)
}

# --- the declared host routes ------------------------------------------------

@test "every host route in the script's tables is declared exactly once" {
    core_run
    bad=()
    while IFS=' ' read -r port backend; do
        [[ -n $port ]] || continue
        got=$(grep -cF -- "serve --bg --https=$port http://127.0.0.1:$backend" "$log" || true)
        [[ $got == 1 ]] || bad+=("https/$port declared $got times, want 1")
    done < <(declared_core_routes)
    while IFS=' ' read -r path backend; do
        [[ -n $path ]] || continue
        got=$(grep -cF -- "serve --bg --https=443 --set-path=$path http://127.0.0.1:$backend" "$log" || true)
        [[ $got == 1 ]] || bad+=("$path declared $got times, want 1")
    done < <(declared_core_paths)
    report_bad
}

@test "every host route in the tables is in the Serve state with its backend" {
    core_run
    bad=()
    core_ingress_holds
    report_bad
}

# The wallpaper library is the only route with no application behind it: Serve
# publishes the directory as static files, so it lands in `Path` and never in
# `Proxy`, and Serve appends the trailing slash itself.
@test "the wallpaper library is the one static route, declared once from its directory" {
    core_run
    assert_equal "$(grep -cF -- "serve --bg --https=443 --set-path=/wallpapers $wallpapers" "$log" || true)" 1
    assert_equal "$(static_served host:443 /wallpapers/)" "$wallpapers"
    assert_equal "$(jq -r '.Web["host:443"].Handlers["/wallpapers/"].Proxy // empty' "$status")" ''
}

# The complete handler set of the host's own 443: the core root, the two gateway
# paths and the wallpaper tree, and nothing else. A Service declaration lands in
# `Services`, never here -- recorded as a host handler it would take a path, and
# on 443 that path is Immich's.
@test "host:443 carries exactly the declared host handlers" {
    core_run
    want=$(
        printf '/\n'
        declared_core_paths | cut -d' ' -f1
        printf '/wallpapers/\n'
    )
    assert_equal "$(jq -r '.Web["host:443"].Handlers | keys[]' "$status" | sort)" "$(printf '%s\n' "$want" | sort)"
    assert_equal "$(jq -r '.Web | keys | join(" ")' "$status")" 'host:443'
}

# --- the declared Services ---------------------------------------------------

@test "the script, its prune index and the reviewed table name the same Services" {
    core_run
    bad=()
    declared=$(declared_service_pairs | sort | paste -sd' ' -)
    reviewed=$(expect_services | sort | paste -sd' ' -)
    [[ $declared == "$reviewed" ]] || bad+=("declared: '$declared'; reviewed: '$reviewed'")
    index=$(declared_services_index)
    [[ -n $index ]] || bad+=("declared_services is empty")
    # The prune clears every Service the index does not name, so a declaration
    # missing from it is cleared on the next run.
    [[ $index == "$(declared_service_pairs | cut -d' ' -f1 | sort | paste -sd' ' -)" ]] ||
        bad+=("declared_services: '$index'; declared: '$declared'")
    report_bad
}

@test "every Service is declared exactly once, over https/443, to its table target" {
    core_run
    bad=()
    while IFS=' ' read -r name port; do
        [[ -n $name ]] || continue
        got=$(grep -cF -- "serve --bg --service=$name --https=443 http://127.0.0.1:$port" "$log" || true)
        [[ $got == 1 ]] || bad+=("$name declared $got times, want 1")
    done < <(expect_services)
    report_bad
}

@test "every declared Service is advertised in the Serve state on its own name" {
    core_run
    bad=()
    while IFS=' ' read -r name port; do
        [[ -n $name ]] || continue
        got=$(service_served "$name:443")
        [[ $got == "http://127.0.0.1:$port" ]] || bad+=("$name:443 -> '$got'")
    done < <(expect_services)
    report_bad
}

# The zone half of the same set: a Service the host advertises answers only if
# the tailnet has it, and the resource pins the advertised name and port. Driven
# from the script, so a Service added there is one the zone must pin too. A
# drifted name or port makes the plan an update, not a failure, which is what
# this catches.
@test "every Service the host advertises is a tailscale_service pinned in the zone" {
    bad=()
    while IFS=' ' read -r name _; do
        [[ -n $name ]] || continue
        pinned=${name//./\\.}
        block=$(service_block "${name#svc:}")
        [[ -n $block ]] || bad+=("$name has no tailscale_service resource")
        grep -qE "name[[:space:]]*=[[:space:]]*\"$pinned\"" <<<"$block" ||
            bad+=("$name: the resource does not pin name = $name")
        grep -qF 'ports = ["tcp:443"]' <<<"$block" ||
            bad+=("$name: the resource does not pin tcp:443")
    done < <(declared_service_pairs)
    report_bad
}

# The advertisement is the host's own, so the tag it runs as must approve it:
# without the auto-approver every re-advertise waits for the owner by hand and
# the VIP stays dark until someone notices.
@test "every Service the host advertises is auto-approved by its own tag" {
    bad=()
    while IFS=' ' read -r name _; do
        [[ -n $name ]] || continue
        pinned=${name//./\\.}
        grep -qE "\"$pinned\"[[:space:]]*=[[:space:]]*\[\"tag:smortress\"\]" tofu/tailscale.tf ||
            bad+=("$name is not auto-approved for tag:smortress")
    done < <(declared_service_pairs)
    report_bad
}

@test "no public DNS record answers from a tailnet Service VIP" {
    found=$(grep -nE 'content[[:space:]]*=.*tailscale_service' tofu/*.tf || true)
    [[ -z $found ]] || {
        printf 'a public record resolves to a Service VIP:\n%s\n' "$found" >&2
        return 1
    }
}

# --- ordering the reconcile depends on --------------------------------------
#
# Core ingress is declared before anything a plan or a tailnet can refuse, and
# the terminal last: `fail()` aborts the script, so a refused route must cost
# only the routes declared after it.

@test "every host route is declared before the first Service" {
    core_run
    last_host=$(grep -nE -- 'serve --bg --https=' "$log" | tail -n1 | cut -d: -f1)
    first_service=$(grep -nE -- 'serve --bg --service=' "$log" | head -n1 | cut -d: -f1)
    if [[ -z $last_host || -z $first_service ]] || ((last_host >= first_service)); then
        printf 'last host route at %s, first Service at %s\n' "${last_host:-none}" "${first_service:-none}" >&2
        return 1
    fi
}

# The status read exists only to prune; no advertisement but the terminal (which
# is last on purpose) may wait on it.
@test "every Service but the terminal is declared before the Serve status read" {
    core_run
    last_service=$(grep -nE -- 'serve --bg --service=' "$log" | grep -vF -- 'svc:terminal' |
        tail -n1 | cut -d: -f1)
    status_line=$(grep -nF -- 'serve status --json' "$log" | head -n1 | cut -d: -f1)
    if [[ -z $last_service || -z $status_line ]] || ((last_service >= status_line)); then
        printf 'last Service at %s, status read at %s\n' "${last_service:-none}" "${status_line:-none}" >&2
        return 1
    fi
}

@test "the terminal is declared last, so a refused terminal costs no other route" {
    core_run
    terminal_line=$(grep -nF -- '--service=svc:terminal' "$log" | cut -d: -f1 | head -n1)
    last_other=$(grep -nF -- 'serve --bg' "$log" | grep -vF -- 'svc:terminal' |
        cut -d: -f1 | sort -n | tail -n1)
    if [[ -z $terminal_line || -z $last_other ]] || ((last_other >= terminal_line)); then
        printf 'terminal at %q, last other route at %q\n' "$terminal_line" "$last_other" >&2
        return 1
    fi
}

# --- the tenant plan ---------------------------------------------------------

plan_run() { # a valid plan of two apps
    reset_case
    plan_with "$(jq -cn --argjson a "$(app_entry alpha 21234 4001 1G internet)" \
        --argjson b "$(app_entry beta 22999 4002 1G internet)" '{alpha: $a, beta: $b}')" >"$plan"
    drive
}

@test "a valid plan applies and every app gets one declaration and one route" {
    plan_run
    assert_equal "$rc" 0
    bad=()
    while IFS=$'\t' read -r path port; do
        [[ -n $path && -n $port ]] || continue
        got=$(grep -cF -- "serve --bg --https=443 --set-path=$path http://127.0.0.1:$port" "$log" || true)
        [[ $got == 1 ]] || bad+=("$path declared $got times, want 1")
        state=$(served host:443 | grep -E -- "^$path " || true)
        [[ $state == "$path http://127.0.0.1:$port" ]] || bad+=("$path -> '$state'")
    done < <(jq -r '(.apps // {}) | to_entries[]
        | [.value.basePath, (.value.loopbackPort | tostring)] | @tsv' "$plan")
    report_bad
}

# The state of a host that carried two app routes the plan no longer names.
prune_run() {
    reset_case
    jq '.Web["host:443"].Handlers["/apps/removed"] = {"Proxy": "http://127.0.0.1:21000"}
        | .Web["host:443"].Handlers["/apps/gamma"] = {"Proxy": "http://127.0.0.1:21555"}' \
        "$status" >"$tmp/s" && mv "$tmp/s" "$status"
    plan_with "$(jq -cn --argjson a "$(app_entry alpha 21234 4001 1G internet)" '{alpha: $a}')" >"$plan"
    drive
}

@test "an app that left the plan loses its route and every declared route survives" {
    prune_run
    assert_equal "$rc" 0
    bad=()
    gone=$(served host:443 | grep -E -- '^/apps/(removed|gamma) ' || true)
    [[ -z $gone ]] || bad+=("still served: $gone")
    core_ingress_holds
    [[ $(static_served host:443 /wallpapers/) == "$wallpapers" ]] || bad+=("the wallpaper route lost")
    while IFS=$'\t' read -r path port; do
        [[ -n $path ]] || continue
        [[ $(served host:443) == *"$path http://127.0.0.1:$port"* ]] || bad+=("$path was not applied")
    done < <(jq -r '(.apps // {}) | to_entries[]
        | [.value.basePath, (.value.loopbackPort | tostring)] | @tsv' "$plan")
    report_bad
}

@test "a prune removes /apps/ handlers and declares no inbound forward" {
    prune_run
    offs=$(grep -E -- ' off$' "$log" || true)
    if grep -qv -- '--set-path=/apps/' <<<"$offs"; then
        printf '%s\n' "$offs" >&2
        return 1
    fi
    refute grep -qF -- '--tcp=' "$log"
}

# The hosted proxy spends the provider key, so no tailnet path may reach it.
@test "the hosted proxy is never a Serve route" {
    core_run
    refute grep -qF -- 'http://127.0.0.1:18003' "$log"
}

# --- the host ports no table names ------------------------------------------
#
# A handler whose declaration is gone keeps answering until something turns it
# off: Serve state is not declarative. So every Web port no table names is
# retired on the next run, and every port a table still names is left alone.

stale_port_run() { # a host that still answers one Web port the tables do not name
    reset_case
    jq '.Web["host:9999"] = {"Handlers": {"/": {"Proxy": "http://127.0.0.1:2283"}}}' "$status" \
        >"$tmp/s" && mv "$tmp/s" "$status"
    drive
}

@test "a port no table names is turned off once, and no declared port is" {
    stale_port_run
    assert_equal "$rc" 0
    assert_equal "$(grep -cF -- 'serve --https=9999 off' "$log" || true)" 1
    if ! jq -e '.Web | has("host:9999") | not' "$status" >/dev/null 2>&1; then
        jq -r '.Web | keys | join(" ")' "$status" >&2 || true
        return 1
    fi
    declared=$(declared_ports | paste -sd'|' -)
    [[ -n $declared ]] || {
        printf 'core_routes is not readable\n' >&2
        return 1
    }
    if grep -qE -- "--https=($declared) off$" "$log"; then
        grep -E -- ' off$' "$log" >&2
        return 1
    fi
}

# The host ports the fleet no longer declares, and a box that still carries them
# must lose them: the two the public edge used before it proxied the Services
# (design #725) and the per-port routes the core applications left when their
# `svc:` names became the interface (task #1030).
@test "the retired host ports are turned off once each and leave the config" {
    reset_case
    jq '.Web["host:8446"] = {"Handlers": {"/": {"Proxy": "http://127.0.0.1:2283"}}}
        | .Web["host:8447"] = {"Handlers": {"/": {"Proxy": "http://127.0.0.1:8083"}}}
        | .Web["host:8448"] = {"Handlers": {"/": {"Proxy": "http://127.0.0.1:4533"}}}
        | .Web["host:8445"] = {"Handlers": {"/": {"Proxy": "http://127.0.0.1:18007"}}}
        | .Web["host:8444"] = {"Handlers": {"/": {"Proxy": "http://127.0.0.1:18008"}}}
        | .Web["host:8443"] = {"Handlers": {"/": {"Proxy": "http://127.0.0.1:8083"}}}' \
        "$status" >"$tmp/s" && mv "$tmp/s" "$status"
    drive
    assert_equal "$rc" 0
    bad=()
    for port in 8446 8447 8448 8445 8444 8443; do
        got=$(grep -cF -- "serve --https=$port off" "$log" || true)
        [[ $got == 1 ]] || bad+=("https/$port turned off $got times, want 1")
    done
    left=$(jq -r '.Web | keys[] | select(test("^host:844[3-8]$"))' "$status" 2>/dev/null || true)
    [[ -z $left ]] || bad+=("left in the config: $left")
    report_bad
}

@test "the reconcile turns off Web ports only and keeps the Services in place" {
    stale_port_run
    if grep -E -- ' off$' "$log" | grep -qE -- '(--tcp=|--service=)'; then
        grep -E -- ' off$' "$log" >&2
        return 1
    fi
    assert_equal "$(service_served svc:opds:443)" 'http://127.0.0.1:8083'
}

off_fail_run() { # a port the tailnet refuses to retire
    reset_case
    jq '.Web["host:9999"] = {"Handlers": {"/": {"Proxy": "http://127.0.0.1:2283"}}}' "$status" \
        >"$tmp/s" && mv "$tmp/s" "$status"
    off_fail=1
    drive
}

# A refused removal is reported and stops the prunes: the run fails rather than
# leaving the rest of the config half-reconciled without saying so.
@test "a port Serve refuses to turn off fails the run, names it, and stops the prunes" {
    off_fail_run
    expect_failure
    assert_contains "$(cat "$tmp/stderr")" 'could not turn off the stale route https/9999'
    if grep -qE -- '--set-path=/apps/.* off$' "$log"; then
        grep -E -- ' off$' "$log" >&2
        return 1
    fi
}

# --- the Services no declaration makes --------------------------------------
#
# The same decay in the other map: `svc:agent-ui` was deleted from the tailnet
# and its handler kept answering a name nothing advertises. `clear` retires the
# whole Service, which the per-path `off` cannot do.

stale_service_run() {
    reset_case
    jq '.Services["svc:agent-ui"] = {"Proxy": "http://127.0.0.1:9443"}' "$status" \
        >"$tmp/s" && mv "$tmp/s" "$status"
    drive
}

@test "a Service no declaration makes is cleared whole, and only that one" {
    stale_service_run
    assert_equal "$rc" 0
    assert_equal "$(grep -cF -- 'serve clear svc:agent-ui' "$log" || true)" 1
    assert_equal "$(grep -cE -- 'serve clear' "$log" || true)" 1
    bad=()
    if ! jq -e '.Services // {} | has("svc:agent-ui") | not' "$status" >/dev/null 2>&1; then
        bad+=("svc:agent-ui is still in the config: $(jq -r '.Services // {} | keys | join(" ")' "$status")")
    fi
    while IFS=' ' read -r name port; do
        [[ -n $name ]] || continue
        [[ $(service_served "$name:443") == "http://127.0.0.1:$port" ]] ||
            bad+=("$name:443 lost its advertisement")
    done < <(expect_services)
    report_bad
}

@test "a Service the script declares is never cleared" {
    stale_service_run
    declared_service_re=$(declared_services_index | tr ' ' '\n' | paste -sd'|' -)
    if grep -qE -- "serve clear ($declared_service_re)$" "$log"; then
        grep -E -- 'serve clear' "$log" >&2
        return 1
    fi
}

clear_fail_run() { # a Service the tailnet refuses to clear
    reset_case
    jq '.Services["svc:agent-ui"] = {"Proxy": "http://127.0.0.1:9443"}' "$status" \
        >"$tmp/s" && mv "$tmp/s" "$status"
    clear_fail=1
    drive
}

@test "a Service Serve refuses to clear fails the run, names it, and stops the prunes" {
    clear_fail_run
    expect_failure
    assert_contains "$(cat "$tmp/stderr")" 'could not clear the stale Service svc:agent-ui'
    if grep -qE -- '--set-path=/apps/.* off$' "$log"; then
        grep -E -- ' off$' "$log" >&2
        return 1
    fi
}

# --- the wallpaper route's own refusals --------------------------------------
#
# The directory has to exist when Serve is asked for it, which is what makes a
# missing dataset a failed unit rather than an empty listing.

@test "a refused wallpaper route fails the run and still leaves the core routes" {
    reset_case
    path_fail=1
    drive
    bad=()
    ((rc != 0)) || bad+=('a refused wallpaper route did not fail the run')
    stderr=$(cat "$tmp/stderr")
    [[ $stderr == *'could not serve'* ]] || bad+=("the failure does not name the route: $stderr")
    core_ingress_holds
    report_bad
}

@test "a missing wallpaper directory fails the run and still leaves the core routes" {
    reset_case
    wallpapers_dir=$tmp/absent
    drive
    bad=()
    ((rc != 0)) || bad+=('a missing wallpaper directory did not fail the run')
    core_ingress_holds
    [[ -z $(host_handler 443 /wallpapers/) ]] || bad+=("the wallpaper route was declared anyway")
    report_bad
}

# --- a plan the verifier refuses ---------------------------------------------
#
# Every malformed plan fails closed: nothing of it is applied, and the core
# ingress the declarations above it made is still there. The bodies are the
# verifier's contract, driven through the script so the refusal is the script's.

@test "a plan the verifier refuses applies nothing and leaves the core ingress" {
    bad=()
    while IFS= read -r body; do
        [[ -n $body ]] || continue
        reset_case
        printf '%s\n' "$body" >"$plan"
        drive
        ((rc != 0)) || bad+=("applied a plan: $body")
        tenant=$(grep -E -- '(--set-path=/apps/| off)' "$log" |
            grep -vE -- '--set-path=/apps/agent-(local|general) ' || true)
        [[ -z $tenant ]] || bad+=("$body changed an app route: $tenant")
        core_ingress_holds
        [[ $(static_served host:443 /wallpapers/) == "$wallpapers" ]] ||
            bad+=("$body cost the wallpaper route")
    done <<'EOF'
[]
{"apps": {"alpha": {"basePath": "/elsewhere", "loopbackPort": 21234, "projectId": 4001, "quota": "1G"}}}
{"apps": {"alpha": {"basePath": "/apps/beta", "loopbackPort": 21234, "projectId": 4001, "quota": "1G"}}}
{"apps": {"alpha": {"basePath": "/apps/alpha", "loopbackPort": 2283, "projectId": 4001, "quota": "1G"}}}
{"apps": {"alpha": {"basePath": "/apps/alpha", "loopbackPort": "21234", "projectId": 4001, "quota": "1G"}}}
{"apps": {"../etc": {"basePath": "/apps/../etc", "loopbackPort": 21234, "projectId": 4001, "quota": "1G"}}}
{"apps": {"alpha": "x"}}
not json
EOF
    report_bad
}

# A tenant app that claims a core path would be declared by two loops, so the
# whole plan is refused rather than letting the last writer win.
@test "a plan that claims a core path is refused whole, and says which path" {
    reset_case
    plan_with "$(jq -cn --argjson a "$(app_entry agent-local 21234 4001 1G internet)" \
        --argjson b "$(app_entry alpha 21235 4002 1G internet)" '{"agent-local": $a, alpha: $b}')" >"$plan"
    drive
    expect_failure
    assert_contains "$(cat "$tmp/stderr")" 'which a core route owns'
    if served host:443 | grep -qx -- '/apps/alpha http://127.0.0.1:21235'; then
        served host:443 >&2
        return 1
    fi
    serves host:443 /apps/agent-local http://127.0.0.1:18001
}

@test "a refused terminal Service fails the run and costs no other route" {
    reset_case
    plan_with "$(jq -cn --argjson a "$(app_entry alpha 21234 4001 1G internet)" '{alpha: $a}')" >"$plan"
    service_name_fail=svc:terminal
    drive
    assert_equal "$rc" 1
    serves host:443 /apps/alpha http://127.0.0.1:21234
    if [[ -n $(service_served svc:terminal:443) ]]; then
        service_served svc:terminal:443 >&2
        return 1
    fi
}
