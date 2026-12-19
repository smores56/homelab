#!/usr/bin/env bats
# bats file_tags=tofu
# The Cloudflare OpenTofu invariants that no `tofu` run can state for itself:
# the fetch set the config may name (the provider boundary), the CAA pins, that
# no credential is authored anywhere in it, that the tailnet ACL admits no host
# port (#1111 T5), and how the apply job can bypass its own safety (the #1123
# review).
#
# Everything else the config proves is not restated here. The `plan` job calls
# `.github/workflows/tofu-plan-pr.yml`, which runs `tofu init` and `tofu plan` on
# a pull request that touches infra/tofu/ whenever its own guard lets it run (a fork PR
# without the environment's credentials is a skip, not a pass), so the
# configuration's own validity is that job's; the retired objects and the workflow
# shapes those assertions used to pin were prose about history.
# infra/tests/lint.bats runs the PR secret boundary, the checked-in Pants BUILD
# target graph holds the selector, and infra/scripts/tests/check.bats resolves
# the names live.
#
#   bats infra/tofu/tests/check.bats
load ../../../tests/helpers

load ../../../tests/helpers-register
backend=infra/tofu/backend.tf
providers=infra/scripts/check/tofu-providers.py

setup_file() {
    # Marker comment lines are file boundaries; a match is reported with its file.
    for f in infra/tofu/*.tf; do
        printf '# %s\n' "$f"
        cat "$f"
    done >"$BATS_FILE_TMPDIR/all.tf"
    # Comment lines are dropped for the assertions: a comment naming a retired
    # resource or a deprecated argument must not read as one being present.
    grep -Ev '^[[:space:]]*#' "$BATS_FILE_TMPDIR/all.tf" >"$BATS_FILE_TMPDIR/code.tf"
}

# has <pattern>: the pattern must appear in the whole config.
has() {
    grep -Eq -- "$1" "$BATS_FILE_TMPDIR/code.tf" && return 0
    printf 'no match for /%s/ in infra/tofu/*.tf\n' "$1" >&2
    return 1
}

# hasnt <pattern>: the pattern must not appear in the whole config.
hasnt() {
    grep -Eq -- "$1" "$BATS_FILE_TMPDIR/code.tf" || return 0
    printf 'matched /%s/ in infra/tofu/*.tf\n' "$1" >&2
    return 1
}

# count <pattern>: how many lines of the config match.
count() { grep -cE -- "$1" "$BATS_FILE_TMPDIR/code.tf" || :; }

# eq <actual> <expected>: the two strings, reported when they differ.
eq() {
    [ "$1" = "$2" ] && return 0
    printf "got '%s' want '%s'\n" "$1" "$2" >&2
    return 1
}

# extract <type.name>: prints the resource block with that address.
extract() {
    awk -v want="$1" '
    /^resource "/ {
      n = split($0, parts, "\"")
      inblock = (n >= 4 && parts[2] "." parts[4] == want)
    }
    inblock { print }
    inblock && /^}/ { inblock = 0 }
  ' "$BATS_FILE_TMPDIR/code.tf"
}

# bats resolves a registered description with `eval`, so a value carrying a
# quote, a backslash or a backtick has to survive that round trip to keep the
# assertion text the shell suite printed.
registered() { # description command...
    local escaped=${1//\\/\\\\}
    escaped=${escaped//\"/\\\"}
    escaped=${escaped//\`/\\\`}
    escaped=${escaped//\$/\\\$}
    register "$escaped" "${@:2}"
}

# --- the pre-merge plan guard ------------------------------------------------
# The plan runs the head's workflow with the read-only plan credentials. A CI
# change is allowed only from the owner, matching the actor check ci.yml applies
# to its own definition.
@test "the plan guard admits a CI change only from the owner" {
    local workflow=.github/workflows/tofu-plan-pr.yml
    grep -qF 'ACTOR: ${{ github.actor }}' "$workflow" &&
        grep -qF 'OWNER: ${{ github.repository_owner }}' "$workflow" &&
        grep -qF 'if [[ $ACTOR != "$OWNER" ]]; then' "$workflow" &&
        grep -qF 'only the owner may plan a CI change' "$workflow" &&
        grep -qF '# guard: ci-change-owner-only' "$workflow"
}

# --- CAA ---------------------------------------------------------------------
# Two unpinned records (design #842 T4): the policy names the CA and the account
# is deliberately absent, because the edge's Caddy account is disposable and a
# pin expires with it. The proxied names' CA set is Cloudflare's and is not this
# repository's to declare (hosts/edge/runbook.md, "The zone, when it changes").
@test "exactly two CAA records (issue and issuewild)" {
    eq "$(count '^[[:space:]]*type[[:space:]]*=[[:space:]]*"CAA"')" 2
}

caa_block() { extract "cloudflare_dns_record.caa_$1"; }
caa_declared() { [ -n "$(caa_block "$1")" ]; }
caa_carries_tag() { grep -qF "tag   = \"$1\"" <<<"$(caa_block "$1")"; }
caa_names_ca() { grep -qF 'value = "letsencrypt.org"' <<<"$(caa_block "$1")"; }
caa_noncritical() { grep -qF 'flags = 0' <<<"$(caa_block "$1")"; }
caa_ttl() { grep -qE '^[[:space:]]*ttl[[:space:]]*=[[:space:]]*3600' <<<"$(caa_block "$1")"; }
caa_apex() { grep -qE '^[[:space:]]*name[[:space:]]*=[[:space:]]*var\.domain' <<<"$(caa_block "$1")"; }
caa_unconditional() { ! grep -qE '^[[:space:]]*count[[:space:]]*=' <<<"$(caa_block "$1")"; }

# `register` owns a global named `tag` (helpers-register.bash), so this loop borrows no
# such name.
for caa_tag in issue issuewild; do
    registered "CAA $caa_tag record is declared" caa_declared "$caa_tag"
    registered "CAA $caa_tag carries tag = \"$caa_tag\"" caa_carries_tag "$caa_tag"
    registered "CAA $caa_tag names letsencrypt.org" caa_names_ca "$caa_tag"
    registered "CAA $caa_tag is a non-critical record" caa_noncritical "$caa_tag"
    registered "CAA $caa_tag sets ttl 3600" caa_ttl "$caa_tag"
    registered "CAA $caa_tag sits at the zone apex" caa_apex "$caa_tag"
    registered "CAA $caa_tag is unconditional" caa_unconditional "$caa_tag"
done

@test "no CAA value pins an ACME account" {
    hasnt 'accounturi='
}

@test "acme_account_id is not a variable" {
    hasnt 'variable "acme_account_id"'
}

@test "acme_account_uri is not a local" {
    hasnt 'acme_account_uri'
}

# --- the provider boundary ---------------------------------------------------
# The fetch set, asserted statically (task #886). `tofu init` downloads every
# provider the config names and runs it at plan time with the plan's credentials,
# so the committed lock file is the allowlist and no `module` may name a remote
# source. The fixtures are what keep the checker from passing everything. The
# checker being executable is part of the same assertion: a run of a file without
# the bit fails the check it is asked to make.

@test "the committed config declares only locked providers and local modules" {
    "$providers" infra/tofu >"$BATS_TEST_TMPDIR/providers.log" 2>&1 && return 0
    cat "$BATS_TEST_TMPDIR/providers.log" >&2
    return 1
}

# fixture <name>: an empty config directory carrying the committed lock file.
fixture() {
    mkdir -p "$BATS_TEST_TMPDIR/$1"
    cp infra/tofu/.terraform.lock.hcl "$BATS_TEST_TMPDIR/$1/"
}

@test "the checker refuses a provider the lock file does not name" {
    fixture added
    cat >"$BATS_TEST_TMPDIR/added/main.tf" <<'EOF'
terraform {
  required_providers {
    cloudflare = { source = "cloudflare/cloudflare" }
    aws        = { source = "hashicorp/aws" }
  }
}
EOF
    ! "$providers" "$BATS_TEST_TMPDIR/added" >"$BATS_TEST_TMPDIR/added.log" 2>&1
}

@test "the refusal names the added provider" {
    fixture added
    cat >"$BATS_TEST_TMPDIR/added/main.tf" <<'EOF'
terraform {
  required_providers {
    cloudflare = { source = "cloudflare/cloudflare" }
    aws        = { source = "hashicorp/aws" }
  }
}
EOF
    "$providers" "$BATS_TEST_TMPDIR/added" >"$BATS_TEST_TMPDIR/added.log" 2>&1 || :
    grep -q 'hashicorp/aws' "$BATS_TEST_TMPDIR/added.log"
}

@test "the checker refuses a remote module source" {
    fixture remote
    cat >"$BATS_TEST_TMPDIR/remote/main.tf" <<'EOF'
module "vpc" {
  source = "registry.opentofu.org/terraform-aws-modules/vpc/aws"
}
EOF
    ! "$providers" "$BATS_TEST_TMPDIR/remote" >"$BATS_TEST_TMPDIR/remote.log" 2>&1
}

@test "the refusal names the remote module" {
    fixture remote
    cat >"$BATS_TEST_TMPDIR/remote/main.tf" <<'EOF'
module "vpc" {
  source = "registry.opentofu.org/terraform-aws-modules/vpc/aws"
}
EOF
    "$providers" "$BATS_TEST_TMPDIR/remote" >"$BATS_TEST_TMPDIR/remote.log" 2>&1 || :
    grep -q 'terraform-aws-modules/vpc/aws' "$BATS_TEST_TMPDIR/remote.log"
}

@test "the checker allows a local module source" {
    fixture local
    cat >"$BATS_TEST_TMPDIR/local/main.tf" <<'EOF'
module "x" {
  source = "./modules/x"
}
EOF
    mkdir -p "$BATS_TEST_TMPDIR/local/modules/x"
    "$providers" "$BATS_TEST_TMPDIR/local" >"$BATS_TEST_TMPDIR/local.log" 2>&1 && return 0
    cat "$BATS_TEST_TMPDIR/local.log" >&2
    return 1
}

# A missing lock file is not an empty allowlist: it fails closed rather than
# passing every declaration.
@test "the checker fails closed without a lock file" {
    fixture nolock
    rm -f "$BATS_TEST_TMPDIR/nolock/.terraform.lock.hcl"
    ! "$providers" "$BATS_TEST_TMPDIR/nolock" >"$BATS_TEST_TMPDIR/nolock.log" 2>&1
}

# The lock file is the allowlist above, so both of its entries are asserted; a
# missing file fails them rather than passing on an absent list.
locked_provider() {
    local provider=$1
    [ -f infra/tofu/.terraform.lock.hcl ] || {
        printf 'the provider lock file is committed\n' >&2
        return 1
    }
    grep -qF "provider \"$provider\"" infra/tofu/.terraform.lock.hcl
}

for provider in registry.opentofu.org/cloudflare/cloudflare registry.opentofu.org/tailscale/tailscale; do
    register "$provider is locked" locked_provider "$provider"
done

# The constraint the config asks for is part of the same boundary as the lock:
# a major bump is a different provider than the one reviewed, and it re-locks.
@test "provider is pinned to v5" {
    has 'version = "~> 5\.0"'
}

@test "the tailscale provider is pinned to the 0.29 line" {
    has 'version[[:space:]]*=[[:space:]]*"~> 0\.29'
}

# --- the read-only provider scope set ---------------------------------------
# The provider is declared with an explicit scope list (design #841 T1): a plan
# asks its read-only client for exactly the four read scopes, so the token it
# mints cannot save a policy, delete a device or rewrite a Service, and a client
# granted less fails the plan at configure time instead of widening it.

@test "the tailscale provider declares explicit scopes" {
    has 'scopes[[:space:]]*=[[:space:]]*var\.tailscale_readonly \? local\.tailscale_plan_scopes : null'
}

@test "the read-only switch is a variable" {
    has 'variable "tailscale_readonly"'
}

plan_scope() { has "\"$1\""; }

for scope in 'policy_file:read' 'devices:core:read' 'devices:posture_attributes:read' 'services:read'; do
    register "the plan scope set names $scope" plan_scope "$scope"
done

@test "the plan scope set asks for no write scope" {
    hasnt '"(policy_file|services|devices:core|devices:posture_attributes)",'
}

# --- no credential is authored ----------------------------------------------
# None of these can be proved by a plan: an authored credential is committed
# whether or not the run reads it, so the whole tree is asserted instead.

@test "no service-token credential is authored in the config" {
    ! grep -qE '^[[:space:]]*(client_secret|client_id)[[:space:]]*=' "$BATS_FILE_TMPDIR/code.tf"
}

@test "no OAuth client is authored in the config" {
    ! grep -qE 'oauth_client_(id|secret)[[:space:]]*=[[:space:]]*"[^"]' "$BATS_FILE_TMPDIR/code.tf"
}

@test "no Tailscale credential is authored in the config" {
    ! grep -qE '^(api_key|oauth_client_id|oauth_client_secret|identity_token)[[:space:]]*=[[:space:]]*"[^"]' "$BATS_FILE_TMPDIR/code.tf"
}

@test "no Tailscale OAuth client is authored under infra/tofu/" {
    local leaked='' f
    while IFS= read -r f; do
        if grep -qE '^(oauth_client_id|oauth_client_secret|api_key|identity_token)[[:space:]]*=[[:space:]]*"[^"]' "$f"; then
            leaked="$leaked $f"
        fi
    done < <(git ls-files 'infra/tofu/*')
    [ -z "$leaked" ] && return 0
    printf '%s\n' "$leaked" >&2
    return 1
}

@test "tfvars carries no credential" {
    ! grep -qiE 'token|secret|password' infra/tofu/terraform.tfvars
}

@test "the backend block carries no credential" {
    ! grep -qE '(access_key|secret_key|token)[[:space:]]*=' "$backend"
}

@test "no state file is tracked" {
    ! git ls-files | grep -q '\.tfstate'
}

@test "no token variable" {
    hasnt 'variable "[^"]*token'
}

@test "no API token attribute" {
    hasnt '(api_token|api-key|apikey)[[:space:]]*='
}

@test "no bearer secret literal" {
    hasnt 'Bearer [A-Za-z0-9]'
}

# The cluster tree that carried these manifests is retired, so the trees that
# remain are what the assertion covers. A grep over a path that no longer exists
# exits 2 and asserts nothing, which reads as a pass.
@test "no shipped tree carries a Cloudflare token" {
    ! grep -rniE --exclude='*.md' 'cloudflare[_-]?(api[_-])?token' \
        apps hosts/server/units image ignition provision deploy images | grep -q .
}

# --- the ACL admits no host port --------------------------------------------
# The tailnet policy (design #767, T1). sshd on smortress answers the tailnet
# only, so the rules that decide who may open port 22 are code, gated on the
# tailnet name the owner supplies at cutover, with the API's own policy tests
# refusing a widening rule before an apply. What stays here is the widening that
# matters: no tagged node is handed a port on either host, and the two aggregate
# accept lists are the reviewed admitted set.

@test "the tailnet policy is a tailscale_acl resource" {
    has 'resource "tailscale_acl" "this"'
}

@test "the policy carries tests" {
    has 'tests[[:space:]]*=[[:space:]]*\['
}

# The edge had a rule of its own for the two host Serve ports; it proxies the two
# Services now, and a Service destination cannot appear in an `acl`, so a rule
# that gave tag:vps a host port is a widening nobody decided.
@test "no acl rule gives the edge a host port" {
    hasnt 'tag:smortress:844[67]'
}

# No rule admits a port on either host to a tagged node: the receiver's 8484
# grants and the deny entries that pinned them left with it (#1018), so nothing
# reaches in any more.
@test "the policy admits no inbound deploy port" {
    hasnt ':8484'
}

# The edge login is the one host port on the public box, so it staying in this
# list is what keeps the probe a reader of Services rather than the first of
# several ports a tagged node could open.
@test "a test proves the probe reaches no host port" {
    has 'deny[[:space:]]*=[[:space:]]*\["tag:smortress:22", "tag:smortress:443", "tag:smortress:8443", "tag:smortress:8444", "tag:smortress:8445", "tag:smortress:8448", "tag:smortress:22000", "tag:vps:22", "tag:pi:22"\]'
}

@test "a test proves every admitted port reaches the owner" {
    has 'accept[[:space:]]*=[[:space:]]*\["tag:smortress:22", "tag:smortress:443", "tag:smortress:8443", "tag:smortress:8444", "tag:smortress:8445", "tag:smortress:8448", "tag:smortress:22000", "tag:vps:22", "tag:pi:22", "svc:opds:443", "svc:immich:443", "svc:navidrome:443", "svc:assistant:443", "svc:sync:443", "svc:terminal:443", "svc:agent:443", "svc:dashboard:443"\]'
}

# Two entries for the edge: one accepting exactly the Services its grants admit,
# one denying every host port and edge login. A grant above without a matching
# line in one of them is a destination the policy never decides.
@test "the edge has two tests, an accept of its Services and a deny of every host port" {
    eq "$(count 'src[[:space:]]*=[[:space:]]*"tag:vps"')" 2
}

@test "a test proves a tagged device reaches none of them" {
    has 'deny[[:space:]]*=[[:space:]]*\["tag:smortress:22", "tag:smortress:443", "tag:smortress:8443", "tag:smortress:8444", "tag:smortress:8445", "tag:smortress:8448", "tag:smortress:22000", "tag:vps:22", "tag:pi:22", "svc:opds:443", "svc:immich:443", "svc:navidrome:443", "svc:assistant:443", "svc:sync:443", "svc:terminal:443", "svc:agent:443", "svc:dashboard:443", "svc:builder-pr-ca:443", "svc:builder-main-ca:443", "svc:builder-pr-cache:443", "svc:builder-main-cache:443", "svc:builder-pr-exec:443", "svc:builder-main-exec:443"\]'
}

@test "the edge is admitted to the six builder Services" {
    has 'accept[[:space:]]*=[[:space:]]*\["svc:opds:443", "svc:immich:443", "svc:builder-pr-ca:443", "svc:builder-main-ca:443", "svc:builder-pr-cache:443", "svc:builder-main-cache:443", "svc:builder-pr-exec:443", "svc:builder-main-exec:443"\]'
}

# The Tang Pi (hosts/tang/runbook.md §9): the owner reaches its sshd and nothing
# else, and the tag is owned by the group that mints its auth key. Tang stays on
# the LAN, so no rule names 7654 and the tailnet zone carries none.
@test "the policy admits the owner to the Tang Pi's sshd only" {
    has 'dst[[:space:]]*=[[:space:]]*\["tag:pi:22"\]'
    hasnt 'tag:pi:(443|7654)'
}

@test "tag:pi is owned by the owner group" {
    has '"tag:pi"[[:space:]]*=[[:space:]]*\["group:owner"\]'
}

@test "the LAN reservation names the Tang address" {
    has 'hostname[[:space:]]*=[[:space:]]*"smorespi"'
    has 'address[[:space:]]*=[[:space:]]*"10\.0\.0\.193"'
}

# --- the write path ----------------------------------------------------------
#
# The `cloudflare` environment has no approver, so what guards the write token is
# the shape of the apply job: it applies the plan it saved in the same run. That
# is the slip a review can miss; the rest of the workflow's shape is the review's,
# not a test's.
apply_workflow=.github/workflows/tofu-apply.yml

# Comments explain the guards; only the code enforces them. A header that says
# "an auto-approve flag is never used" must not satisfy the test that looks for one.
apply_code() { grep -Ev '^[[:space:]]*#' "$apply_workflow"; }

@test "the apply runs the plan it saved and never auto-approves" {
    code=$(apply_code)
    grep -q -- '-detailed-exitcode' <<<"$code" ||
        fail "the apply does not plan with -detailed-exitcode"
    grep -qE 'apply .*-no-color tfplan' <<<"$code" ||
        fail "the apply does not apply the saved tfplan"
    if grep -q -- '-auto-approve' <<<"$code"; then
        fail "the apply auto-approves instead of applying the saved plan"
    fi
}

# --- mail for the apex -------------------------------------------------------
# Fastmail receives every address at sammohr.dev, so this set is the whole
# delivery path. What a plan cannot state is that the names are the ones a
# client queries, that no second record answers at them (two apex TXTs are a
# permerror, and two v=DMARC1 records are no policy at all), and that the
# provider the DKIM CNAMEs delegate to is the one the runbook verifies, and that
# the MTA-STS pointer names a document this repository serves. A provider datum
# that is internally consistent but unreachable is green here, which is why the
# runbook, not this file, fetches it.
# Blocks are whitespace-collapsed so `tofu fmt`'s alignment is not measured.

mail_block() {
    extract "cloudflare_dns_record.mail_$1" | sed 's/[[:space:]]\{1,\}/ /g'
}
# A renamed resource must fail the assertion, not pass it on an empty block.
mail_present() {
    local block
    block=$(mail_block "$1")
    if [ -z "$block" ]; then
        printf 'no cloudflare_dns_record.mail_%s in infra/tofu/*.tf\n' "$1" >&2
        return 1
    fi
    printf '%s\n' "$block"
}
mail_has() { mail_present "$1" | grep -qF -- "$2"; }
mail_lacks() { ! mail_present "$1" | grep -qF -- "$2"; }

@test "the apex MX set is Fastmail's two regional hosts" {
    mail_has mx 'for_each = local.mail_mx'
    mail_has mx 'name = var.domain'
    mail_has mx 'type = "MX"'
    mail_has mx 'content = each.value.host'
    mail_has mx 'priority = each.value.priority'
    has 'us1-smtp\.messagingengine\.com'
    has 'us2-smtp\.messagingengine\.com'
    has 'us1[[:space:]]*=[[:space:]]*\{ host = "us1-smtp\.messagingengine\.com", priority = 10 \}'
    has 'us2[[:space:]]*=[[:space:]]*\{ host = "us2-smtp\.messagingengine\.com", priority = 20 \}'
}

@test "the wildcard MX set routes subdomain mail to Fastmail" {
    mail_has mx_wildcard 'for_each = local.mail_mx'
    mail_has mx_wildcard 'name = "*.${var.domain}"'
    mail_has mx_wildcard 'type = "MX"'
    mail_has mx_wildcard 'content = each.value.host'
    mail_has mx_wildcard 'priority = each.value.priority'
}

@test "the SPF record names Fastmail and stays neutral" {
    mail_has spf 'name = var.domain'
    mail_has spf 'type = "TXT"'
    mail_has spf 'v=spf1 include:spf.messagingengine.com ?all'
}

# The apex and wildcard MX resources each carry the same two for_each records;
# one SPF TXT. A duplicate MX at the same name and priority would split
# delivery, and a second v=spf1 is a permerror.
@test "the config declares the apex and wildcard MX sets and one SPF record" {
    eq "$(count '^[[:space:]]*type[[:space:]]*=[[:space:]]*"MX"')" 2
    eq "$(count 'v=spf1')" 1
}

@test "DMARC is declared once, relaxed, and reports to postmaster" {
    mail_has dmarc 'name = "_dmarc.${var.domain}"'
    mail_has dmarc 'type = "TXT"'
    mail_has dmarc 'v=DMARC1; p=none; rua=mailto:postmaster@${var.domain}'
    eq "$(count 'v=DMARC1')" 1
}

# The edge serves the policy, because Fastmail's setup flow stops at MX, DKIM
# and SPF. This TXT is the pointer, and the id it carries is the version a
# cached sender compares.
@test "MTA-STS points at this repository's policy version" {
    mail_has mta_sts 'name = "_mta-sts.${var.domain}"'
    mail_has mta_sts 'v=STSv1; id=${local.mail_mta_sts_id}'
    has 'mail_mta_sts_id = "2026121201"'
    # The policy host is an edge name, never a CNAME to the provider.
    hasnt 'name[[:space:]]*=[[:space:]]*"mta-sts\.'
}

@test "TLS reports go to postmaster at the apex" {
    mail_has tls_rpt 'name = "_smtp._tls.${var.domain}"'
    mail_has tls_rpt 'v=TLSRPTv1; rua=mailto:postmaster@${var.domain}'
}

@test "the three DKIM selectors are CNAMEs under domainkey" {
    mail_has dkim 'for_each = toset(local.mail_dkim_selectors)'
    mail_has dkim 'name = "${each.value}._domainkey.${var.domain}"'
    mail_has dkim 'content = "${each.value}.${var.domain}.dkim.fmhosted.com"'
    mail_has dkim 'proxied = false'
}

@test "the DKIM selector list is Fastmail's three" {
    has 'mail_dkim_selectors = \["fm1", "fm2", "fm3"\]'
}

@test "no record is proxied, so no DKIM selector answers with Cloudflare's addresses" {
    hasnt 'proxied[[:space:]]*=[[:space:]]*true'
}

@test "no record type that cannot be proxied sets it anyway" {
    local type
    for type in mx spf dmarc mta_sts tls_rpt srv; do
        mail_lacks "$type" 'proxied' ||
            fail "the $type record sets proxied"
    done
}

@test "no mail record still names Thundermail" {
    local record
    for record in mx mx_wildcard spf dmarc mta_sts tls_rpt dkim srv; do
        mail_lacks "$record" 'thundermail' ||
            fail "the $record record still names Thundermail"
        mail_lacks "$record" 'thunderhosted' ||
            fail "the $record record still names thunderhosted"
    done
}

@test "the SRV set covers every Fastmail autoconfig service on its own port" {
    local want
    for want in \
        '_jmap[[:space:]]*=.*port = 443.*target = "api\.fastmail\.com"' \
        '_caldavs[[:space:]]*=.*port = 443.*target = "caldav\.fastmail\.com"' \
        '_carddavs[[:space:]]*=.*port = 443.*target = "carddav\.fastmail\.com"' \
        '_imaps[[:space:]]*=.*port = 993.*target = "imap\.fastmail\.com"' \
        '_submissions[[:space:]]*=.*port = 465.*target = "smtp\.fastmail\.com"'; do
        has "$want" || fail "the SRV map does not carry $want"
    done
    # Fastmail publishes `_submissions` on 465; it does not advertise the old
    # provider's STARTTLS `_submission` service on 587.
    hasnt '_submission[[:space:]]*='
}

@test "the SRV records are services under the domain and prefer Fastmail" {
    mail_has srv 'for_each = local.mail_srv'
    mail_has srv 'name = "${each.key}._tcp.${var.domain}"'
    mail_has srv 'type = "SRV"'
    mail_has srv 'priority = 0'
    mail_has srv 'weight = 1'
    mail_has srv 'target = each.value.target'
    mail_has srv 'port = each.value.port'
}
