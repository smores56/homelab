#!/usr/bin/env bats
# bats file_tags=secrets
# The tracked ciphertext under secrets/ is read keyless, and the SOPS policy
# checker passes that same tree and fails each drift shape.
#
#   bats infra/scripts/tests/policy.bats
#
# The keyless tests read the real checkout: every tracked ciphertext reports
# encrypted, carries a complete sops block, holds no plaintext leaf, and every
# secrets/index.json output resolves in its bundle. Each drift shape is then
# rebuilt in its own scratch repository under $BATS_TEST_TMPDIR, so a failure
# names the drift it found.
#
# The two tests that decrypt need an identity in $SOPS_AGE_KEY_FILE; with none
# they report a skip, never a silent pass.
load ../../../tests/helpers

load ../../../tests/helpers-register
policy=infra/scripts/sops-policy.py

# scratch_repo <profile>: a git repository holding nothing but the policy
# rendered for that profile. The recipients it grants land in $repo_age, which is
# where every ciphertext below takes its keys from.
scratch_repo() {
    local profile=$1 line
    scratch=$BATS_TEST_TMPDIR/repo
    mkdir -p "$scratch/secrets"
    git -C "$scratch" init -q
    python3 "$policy" render --profile "$profile" --out "$scratch/.sops.yaml"
    repo_age=()
    while IFS= read -r line; do repo_age+=("$line"); done < <(
        awk '/^keys:/{f=1} /^creation_rules:/{f=0} f && /age1/{print $NF}' "$scratch/.sops.yaml"
    )
}

# yaml_cipher <file> [<recipient>...]: what sops writes for a YAML document, with
# the recipients given and no data key anyone can open.
yaml_cipher() {
    local file=$1 r
    shift
    {
        printf 'secret: ENC[AES256_GCM,data:x]\n'
        printf 'sops:\n    age:\n'
        for r in "$@"; do
            printf '        - recipient: %s\n          enc: |\n            fake\n' "$r"
        done
    } >"$file"
}

# json_cipher <file> [<recipient>...]: the same shape for a JSON bundle.
json_cipher() {
    local file=$1 r first=true
    shift
    {
        printf '{"apps":{},"sops":{"age":['
        for r in "$@"; do
            $first || printf ','
            first=false
            printf '{"recipient":"%s","enc":"fake"}' "$r"
        done
        printf ']}}'
    } >"$file"
}

# check_repo <dir>: the checker's exit status is the whole assertion.
check_repo() { python3 "$policy" check --repo "$1" >/dev/null 2>&1; }

# --- the drift shapes --------------------------------------------------------
# Valid platform-shaped repo.
@test "a canonical ciphertext passes" {
    scratch_repo platform
    json_cipher "$scratch/secrets/a.json" "${repo_age[@]}"
    git -C "$scratch" add -A
    run check_repo "$scratch"
    assert_success
}

# Missing recipient.
@test "a missing recipient fails" {
    scratch_repo platform
    json_cipher "$scratch/secrets/a.json" "${repo_age[@]:0:4}"
    git -C "$scratch" add -A
    run check_repo "$scratch"
    assert_failure
}

# Reordered recipients.
@test "a reordered recipient list fails" {
    scratch_repo platform
    json_cipher "$scratch/secrets/a.json" "${repo_age[1]}" "${repo_age[0]}" "${repo_age[@]:2}"
    git -C "$scratch" add -A
    run check_repo "$scratch"
    assert_failure
}

# A plaintext file under a matching rule.
@test "a plaintext ciphertext path fails" {
    scratch_repo platform
    json_cipher "$scratch/secrets/a.json" "${repo_age[@]}"
    printf '{"token":"hunter2"}\n' >"$scratch/secrets/plain.json"
    git -C "$scratch" add -A
    run check_repo "$scratch"
    assert_failure
}

# A ciphertext matched by no rule.
@test "an unmatched ciphertext fails" {
    scratch_repo platform
    json_cipher "$scratch/secrets/a.json" "${repo_age[@]}"
    json_cipher "$scratch/elsewhere.json" "${repo_age[@]}"
    git -C "$scratch" add -A
    run check_repo "$scratch"
    assert_failure
}

# The Materia SOPS vault rides the platform rule with the canonical recipients.
@test "a Materia vault YAML passes" {
    scratch_repo platform
    mkdir -p "$scratch/apps/materia/secrets"
    yaml_cipher "$scratch/apps/materia/secrets/vault.yml" "${repo_age[@]}"
    git -C "$scratch" add -A
    run check_repo "$scratch"
    assert_success
}

@test "an unencrypted Materia vault fails" {
    scratch_repo platform
    mkdir -p "$scratch/apps/materia/secrets"
    printf 'components: {}\n' >"$scratch/apps/materia/secrets/vault.yml"
    git -C "$scratch" add -A
    run check_repo "$scratch"
    assert_failure
}

# Tenant JSON is covered by the apps profile.
@test "the tenant JSON passes" {
    scratch_repo apps
    json_cipher "$scratch/secrets/apps.json" "${repo_age[@]}"
    git -C "$scratch" add -A
    run check_repo "$scratch"
    assert_success
}

@test "the tenant JSON missing a recipient fails" {
    scratch_repo apps
    json_cipher "$scratch/secrets/apps.json" "${repo_age[@]:0:4}"
    git -C "$scratch" add -A
    run check_repo "$scratch"
    assert_failure
}

# --- the tracked corpus ------------------------------------------------------
# The fixtures above prove the checker's rules against shapes built here; these
# read the checkout, which the checked-in Pants suite targets already cover. All
# of it is keyless: `sops filestatus` and the checker parse metadata, never a value.

# ciphertexts: every tracked file the encryption rule must encrypt. Derived from
# the tree rather than listed here, so a bundle added by a later commit is
# covered by that same commit. secrets/index.json is plaintext by design and the
# policy names it as such (infra/scripts/sops-policy.py:40).
ciphertexts() {
    git ls-files 'secrets/*.yaml' 'secrets/*.json' 'apps/materia/secrets/*.yml' |
        grep -Ev '^secrets/index(\.bundles)?\.json$'
}

# sops_block_problem <file>: empty when the metadata a decrypt needs is present,
# else what is missing. `sops filestatus` only asks whether the file carries the
# metadata it can parse, so a block whose age payload or mac was edited still
# reports encrypted. YAML is read with regexes because neither CI nor the host
# installs a YAML parser for shell, and these files are sops output, not
# hand-written.
sops_block_problem() {
    case $1 in
        *.json)
            jq -r '
                def enced: type == "string" and startswith("ENC[");
                def armored: type == "string"
                    and test("^-----BEGIN AGE ENCRYPTED FILE-----\n([A-Za-z0-9+/=\n]+)-----END AGE ENCRYPTED FILE-----$")
                    and test("\n[A-Za-z0-9+/=]{40,}\n");
                .sops as $s
                | if ($s | type) != "object" then "no sops block"
                  elif ($s.age | type) != "array" or ($s.age | length) == 0 then "no age recipient"
                  elif ([$s.age[] | select((.recipient // "" | test("^age1[0-9a-z]+$")) and (.enc | armored))] | length) != ($s.age | length)
                    then "an age entry has no recipient or armored enc"
                  elif ($s.mac | enced | not) then "no mac"
                  elif ($s.version | type) != "string" or ($s.version | length) == 0 then "no version"
                  elif (($s.lastmodified | type) != "string"
                    or ($s.lastmodified | test("^[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T") | not))
                    then "no lastmodified"
                  else "" end' "$1" 2>/dev/null ||
                printf 'not readable as a JSON bundle\n'
            ;;
        *.yaml)
            awk '
                /^sops:[[:space:]]*$/ { inblock = 1; found = 1; next }
                inblock && /^[^[:space:]]/ { inblock = 0 }
                # Each enc entry is one armor block: every recipient needs its
                # own payload, so the count and each block are checked apart.
                inblock && /^[[:space:]]+(-[[:space:]]+)?enc:[[:space:]]*\|/ {
                    entries++; inside = 1; payload = 0; next
                }
                inblock && inside && /BEGIN AGE ENCRYPTED FILE/ { next }
                inblock && inside && /END AGE ENCRYPTED FILE/ {
                    inside = 0; if (!payload) empty++; next
                }
                inblock && inside && /^[[:space:]]+[A-Za-z0-9+\/=]+$/ && length($0) > 40 { payload++ }
                inblock && /^[[:space:]]+-?[[:space:]]*recipient:[[:space:]]*age1[0-9a-z]+[[:space:]]*$/ { recipients++ }
                inblock && /^[[:space:]]+mac:[[:space:]]*ENC\[/ { mac++ }
                inblock && /^[[:space:]]+version:[[:space:]]*"?[0-9][0-9.]*"?[[:space:]]*$/ { version++ }
                inblock && /^[[:space:]]+lastmodified:[[:space:]]*"?[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T/ { lastmod++ }
                END {
                    if (!found) print "no sops block"
                    else if (recipients == 0) print "no age recipient"
                    else if (entries != recipients) print "an age recipient has no enc entry"
                    else if (inside || empty) print "an age entry has no armored payload"
                    else if (mac != 1) print "no mac"
                    else if (version != 1) print "no version"
                    else if (lastmod != 1) print "no lastmodified"
                }' "$1"
            ;;
    esac
}

# plaintext_problem <file>: empty when every leaf outside the sops block is an
# ENC[ ciphertext, else the first line that is not. A JSON leaf is walked with
# jq; sops leaves keys and structure in plaintext, so an unsealed value shows up
# as a string that is not ciphertext, or as a number or boolean.
plaintext_problem() {
    case $1 in
        *.json)
            if ! jq -e . "$1" >/dev/null 2>&1; then
                printf 'not readable as a JSON bundle\n'
            elif ! jq -e 'del(.sops)
                | [paths(type != "object" and type != "array") as $p | getpath($p)]
                | map(type == "string" and startswith("ENC["))
                | all' "$1" >/dev/null 2>&1; then
                printf 'a leaf outside sops is not ciphertext\n'
            fi
            ;;
        *.yaml)
            awk '
                /^sops:[[:space:]]*$/ { exit }
                /^[[:space:]]*$/ { next }
                /^#/ { next }
                /^[^:]+:[[:space:]]*ENC\[/ { next }
                { printf "line %d is plaintext: %s\n", NR, $0; exit }' "$1"
            ;;
    esac
}

@test "every tracked ciphertext reports encrypted" {
    bad=''
    while IFS= read -r file; do
        encrypted=$(sops filestatus "$file" 2>/dev/null | jq -r '.encrypted' 2>/dev/null)
        [[ $encrypted == true ]] || bad="$bad $file"
    done < <(ciphertexts)
    assert_equal "$bad" ""
}

# The test this file's header promised before it had one: the policy checker,
# with no key, against the checkout the tests live in.
@test "the policy checker passes the tracked corpus" {
    run python3 "$policy" check --repo "$repo_root"
    assert_success
}

@test "every tracked ciphertext carries a complete sops block" {
    bad=''
    while IFS= read -r file; do
        problem=$(sops_block_problem "$file")
        [[ -z $problem ]] || bad="$bad $file($problem)"
    done < <(ciphertexts)
    assert_equal "$bad" ""
}

@test "no plaintext leaf survives outside the sops block" {
    bad=''
    while IFS= read -r file; do
        problem=$(plaintext_problem "$file")
        [[ -z $problem ]] || bad="$bad $file($problem)"
    done < <(ciphertexts)
    assert_equal "$bad" ""
}

# A bundle key the index names and the ciphertext does not hold is an output the
# boot decrypt cannot extract: every consumer of it starts with no secret.
@test "every indexed output resolves in its bundle" {
    bad=''
    while IFS=$'\t' read -r name bundle key; do
        if [[ ! -s secrets/$bundle ]]; then
            bad="$bad $name($bundle is missing)"
            continue
        fi
        jq -e --arg key "$key" 'getpath($key | split(".")) != null' "secrets/$bundle" >/dev/null 2>&1 ||
            bad="$bad $name($bundle:$key)"
    done < <(jq -r '.outputs[] | [.name, .bundle, .key] | @tsv' secrets/index.json)
    assert_equal "$bad" ""
}

# --- the keyed checks --------------------------------------------------------
# Decrypting is the only thing here that needs a key: an age identity that is a
# recipient of this corpus, staged by the operator in $SOPS_AGE_KEY_FILE. A
# fresh checkout and CI have none. The variable is the guard and not a probe --
# `sops --decrypt` with no identity blocks on a prompt instead of failing.
manifest=$repo_root/hosts/server/rootfs/usr/share/homelab/secrets.manifest

# corpus_copy: the ciphertext the manifest's bundle column names, copied into
# $BATS_TEST_TMPDIR beside a copy of the manifest. The decrypt's first check is
# that the ciphertext set is exactly the manifest's, and the operator files are
# not part of that set. Only the owner and group columns are rewritten, to the
# user running the test: they are the one thing a non-root run cannot satisfy
# and they decide no decryption. It fills $src, $run_dir and $copied for the
# test that calls it.
corpus_copy() {
    src=$BATS_TEST_TMPDIR/src
    run_dir=$BATS_TEST_TMPDIR/run
    copied=$BATS_TEST_TMPDIR/secrets.manifest
    current_user=$(id -un)
    current_group=$(id -gn)
    mkdir -p "$src"
    awk -v user="$current_user" -v group="$current_group" '
        !/^[[:space:]]*(#|$)/ {
            if (NF >= 7) { $4 = user; $5 = group } else { $2 = user; $3 = group }
            print
        }' "$manifest" >"$copied"
    while IFS= read -r bundle; do
        cp "secrets/$bundle" "$src/$bundle"
    done < <(awk '!/^[[:space:]]*(#|$)/ { print (NF >= 7 ? $2 : $1) }' "$copied" | sort -u)
}

# The committed manifest's names, bundles, keys and output shapes, against the
# committed ciphertext: a corpus re-encrypted to a recipient the operator does
# not hold, or a bundle whose key moved, fails here.
corpus_decrypts() {
    corpus_copy
    run env SMORTRESS_AGE_KEY="$SOPS_AGE_KEY_FILE" SMORTRESS_SECRETS_SRC="$src" \
        SMORTRESS_SECRETS_DST="$run_dir" HOMELAB_SECRETS_MANIFEST="$copied" \
        hosts/server/scripts/sops-decrypt.sh
    assert_success
    for name in canary.yaml restic-password.yaml r2-credentials.yaml; do
        assert [ -s "$run_dir/$name" ]
    done
    # The R2 credential is a dotenv output, never the raw SOPS document: only the
    # AWS names reach resticprofile's env-file. The values stay unread here.
    run grep -qE '^AWS_ACCESS_KEY_ID=.+$' "$run_dir/r2-credentials.yaml"
    assert_success
    run grep -qE '^AWS_SECRET_ACCESS_KEY=.+$' "$run_dir/r2-credentials.yaml"
    assert_success
    run grep -qE '^AWS_DEFAULT_REGION=(auto|[a-z0-9-]+)$' "$run_dir/r2-credentials.yaml"
    assert_success
    run grep -qE '^r2_' "$run_dir/r2-credentials.yaml"
    assert_failure
}

if [[ -n ${SOPS_AGE_KEY_FILE:-} && -r ${SOPS_AGE_KEY_FILE:-} ]]; then
    register 'the boot decrypt extracts every output the manifest names' corpus_decrypts
else
    # Reported as skipped, not omitted: a host with no identity must not look
    # like one that decrypted the corpus.
    why='no age identity: SOPS_AGE_KEY_FILE is unset or unreadable'
    register_skip 'the boot decrypt extracts every output the manifest names' "$why"
fi

# --- the profile the rendered config names -----------------------------------

@test "the rendered config reports the profile it was rendered for" {
    local profile
    for profile in platform apps dotfiles; do
        scratch_repo "$profile"
        run python3 "$policy" check --repo "$scratch"
        assert_success
        assert_output --partial "ok   $profile:"
    done
}

# --- the document the index renders ------------------------------------------
# docs/secrets.md's host table is a rendering, not a copy: the index is edited
# and the table regenerated, so an output added, removed or re-pointed fails here
# until the two agree. The second assertion is the tripwire against a hand-kept
# row creeping back beside the generated region, which is how the table drifted
# in the first place.

@test "the document's host table is what the index renders" {
    run python3 infra/scripts/secrets-index.py table --check
    assert_success
    assert_output --partial 'output(s) render'
}

@test "no secret row is hand-kept outside the generated table" {
    local outside
    outside=$(sed '/BEGIN GENERATED: secrets table/,/END GENERATED: secrets table/d' docs/secrets.md |
        grep -E '^\| `[a-z0-9-]+\.yaml`' || true)
    assert_equal "$outside" ""
    assert_equal "$(grep -c 'BEGIN GENERATED: secrets table' docs/secrets.md)" 1
}
