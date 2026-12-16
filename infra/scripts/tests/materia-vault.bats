#!/usr/bin/env bats
# bats file_tags=secrets
# The runtime secrets vault: the keyless isolation check rejects a secret read
# outside its owning component and a vault/manifest mismatch, and the operator
# migration round-trips the retired bundles into the canonical encrypted vault.
#
#   bats infra/scripts/tests/materia-vault.bats
load ../../../tests/helpers

tool=infra/scripts/materia-vault.py

@test "check passes on the tracked tree" {
    run python3 "$tool" check
    assert_success
    assert_output --partial "component(s)"
    assert_output --partial "declared secret(s)"
}

component_fixture() {
    work=$BATS_TEST_TMPDIR/repo
    mkdir -p "$work/apps/materia/components/demo" "$work/hosts/server/scripts"
    cat >"$work/apps/materia/components/demo/MANIFEST.toml" <<'TOML'
Secrets = ["demo-secret"]

[[Services]]
Service = "demo.service"
RestartedBy = []
TOML
    printf 'Secret=materia-demo-secret,type=mount,target=/run/secrets/demo\n' \
        >"$work/apps/materia/components/demo/demo.container"
    printf 'ok\n' >"$work/hosts/server/scripts/good.sh"
}

@test "a component secret consumed only inside its component passes" {
    component_fixture
    run python3 "$tool" check --repo "$work"
    assert_success
    assert_output --partial "1 component(s), 1 declared secret(s)"
}

@test "a secret read outside its component fails" {
    component_fixture
    printf 'Secret=materia-demo-secret,type=mount\n' >"$work/hosts/server/scripts/bad.sh"
    run python3 "$tool" check --repo "$work"
    assert_failure
    assert_output --partial "outside demo references materia-demo-secret"
}

@test "a declared secret with no component consumer fails" {
    component_fixture
    printf 'no secret here\n' >"$work/apps/materia/components/demo/demo.container"
    run python3 "$tool" check --repo "$work"
    assert_failure
    assert_output --partial "declares demo-secret but no component resource consumes"
}

@test "a vault key that disagrees with the component declarations fails" {
    component_fixture
    mkdir -p "$work/apps/materia/secrets"
    cat >"$work/apps/materia/secrets/vault.yml" <<'YAML'
components:
  demo:
    demo-secret: ENC[AES256_GCM,data:x,type:str]
  other:
    orphan: ENC[AES256_GCM,data:y,type:str]
sops:
YAML
    run python3 "$tool" check --repo "$work"
    assert_failure
    assert_output --partial "orphan components.other.orphan"
}

@test "a vault in the indentation sops writes matches the component declarations" {
    component_fixture
    mkdir -p "$work/apps/materia/secrets"
    cat >"$work/apps/materia/secrets/vault.yml" <<'YAML'
components:
    demo:
        demo-secret: ENC[AES256_GCM,data:x,type:str]
sops:
    age: []
YAML
    run python3 "$tool" check --repo "$work"
    assert_success
    assert_output --partial "1 component(s), 1 declared secret(s)"
}

@test "the migration round-trips the retired bundles and prints no value" {
    work=$BATS_TEST_TMPDIR/migrate
    export SOPS_AGE_KEY_FILE=$work/key.txt
    mkdir -p "$work/secrets" "$work/apps/materia/components" "$work/infra/scripts"
    age-keygen -o "$SOPS_AGE_KEY_FILE" >/dev/null 2>&1
    recipient=$(grep '^# public key:' "$SOPS_AGE_KEY_FILE" | awk '{print $NF}')
    cat >"$work/.sops.yaml" <<YAML
keys:
  - &test $recipient
creation_rules:
  - path_regex: .*
    key_groups:
      - age:
          - *test
YAML

    value_immich=immich-db-value-fixture
    value_opdshelf=opdshelf-value-fixture
    value_bkey=beszel-key-value-fixture
    value_btoken=beszel-token-value-fixture
    value_immich_key=agent-immich-key-fixture
    value_mail=agent-mail-password-fixture
    value_ui=assistant-password-fixture
    value_simplefin=simplefin-url-fixture
    value_tinyfish=tinyfish-key-fixture
    value_github=github-token-fixture

    jq -n \
        --arg immich "$value_immich" --arg opdshelf "$value_opdshelf" \
        --arg bkey "$value_bkey" --arg btoken "$value_btoken" \
        --arg ikey "$value_immich_key" --arg mail "$value_mail" \
        '{immich:{db_password:$immich},opdshelf:{admin_password:$opdshelf},
          beszel:{agent_key:$bkey,agent_token:$btoken},
          agent:{immich_api_key:$ikey,thundermail_app_password:$mail}}' \
        >"$work/apps.plain.json"
    jq -n \
        --arg ui "$value_ui" --arg simplefin "$value_simplefin" \
        --arg tinyfish "$value_tinyfish" --arg github "$value_github" \
        '{ui:{assistant_password:$ui},simplefin:{access_url:$simplefin},
          tinyfish:{api_key:$tinyfish},agent:{github_token:$github}}' \
        >"$work/agents.plain.json"
    sops --config "$work/.sops.yaml" --encrypt --input-type json --output-type json \
        --filename-override "$work/secrets/apps.json" "$work/apps.plain.json" \
        >"$work/secrets/apps.json"
    sops --config "$work/.sops.yaml" --encrypt --input-type json --output-type json \
        --filename-override "$work/secrets/agents.json" "$work/agents.plain.json" \
        >"$work/secrets/agents.json"
    rm -f "$work/apps.plain.json" "$work/agents.plain.json"

    vault=$work/apps/materia/secrets/vault.yml
    run python3 "$tool" migrate --repo "$work"
    assert_success
    assert_output --partial "wrote and verified"
    for value in "$value_immich" "$value_opdshelf" "$value_bkey" "$value_btoken" \
        "$value_immich_key" "$value_mail" "$value_ui" "$value_simplefin" \
        "$value_tinyfish" "$value_github"; do
        refute_output --partial "$value"
    done
    assert [ -s "$vault" ]
    run sops --decrypt --input-type yaml --output-type json "$vault"
    assert_success
    assert_equal "$(jq -r '.components.immich["immich-db-password"]' <<<"$output")" "$value_immich"
    assert_equal "$(jq -r '.components.agent["tinyfish-api-key"]' <<<"$output")" "$value_tinyfish"
    assert_equal "$(jq -r '.components["host-jobs"]["agent-github-token"]' <<<"$output")" "$value_github"

    run python3 "$tool" migrate --repo "$work"
    assert_failure
    assert_output --partial "already" || assert_output --partial "exists"
}

@test "the migration refuses a missing identity before writing the vault" {
    work=$BATS_TEST_TMPDIR/no-key
    mkdir -p "$work/secrets"
    printf 'keys: []\n' >"$work/.sops.yaml"
    run env -u SOPS_AGE_KEY_FILE -u SOPS_AGE_KEY -u SOPS_AGE_KEY_CMD \
        python3 "$tool" migrate --repo "$work"
    assert_failure
    assert_output --partial "SOPS_AGE_KEY"
    assert [ ! -e "$work/apps/materia/secrets/vault.yml" ]
}
