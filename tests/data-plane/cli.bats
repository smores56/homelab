#!/usr/bin/env bats
# bats file_tags=data-plane
# The package's entry point: two offline commands and no others. The backup,
# memory and github subcommands went with the app they served; their imports
# left `import data_plane.cli` broken and `python3 -m data_plane` dead.
load ../helpers

setup() {
    export PYTHONPATH="$repo_root/libs${PYTHONPATH:+:$PYTHONPATH}"
    export PYTHONDONTWRITEBYTECODE=1
    catalog=$BATS_TEST_TMPDIR/catalog.json
    operation=$BATS_TEST_TMPDIR/operation.json
    cat >"$catalog" <<'JSON'
{"sources": [{"source_id": "notes", "visibility": "personal", "recovery_group": "notes", "stable_id_fields": ["id"],
  "capabilities": [{"name": "read", "effect": "read"}],
  "authority": [{"field": "title", "authority": "human"}]}]}
JSON
    cat >"$operation" <<'JSON'
{"intent_id": "i1", "source_id": "notes", "capability": "update", "targets": ["n1"],
 "base_revision": 3, "field_diff": [["title", "old", "new"]], "affected_count": 1, "epoch": 1}
JSON
}

@test "the module imports again" {
    run python3 -c 'import data_plane.cli'
    assert_success
}

@test "validate-catalog prints the ids it accepted" {
    run python3 -m data_plane validate-catalog "$catalog"
    assert_success
    assert_output '{"sources": 1, "ids": ["notes"]}'
}

@test "a catalog with two entries for one source is refused" {
    python3 - "$catalog" <<'PY'
import json, sys
doc = json.load(open(sys.argv[1]))
doc["sources"].append(dict(doc["sources"][0]))
json.dump(doc, open(sys.argv[1], "w"))
PY
    run python3 -m data_plane validate-catalog "$catalog"
    assert_failure 2
    assert_output --partial "error:"
}

@test "render-confirmation prints the hash and the text" {
    run python3 -m data_plane render-confirmation "$operation"
    assert_success
    assert_line --regexp '^hash: [0-9a-f]{64}$'
    assert_output --partial "notes"
}

@test "the parser offers the two live commands and none of the deleted ones" {
    run python3 -m data_plane --help
    assert_success
    assert_output --partial "validate-catalog"
    assert_output --partial "render-confirmation"
    refute_output --partial "backup-"
    refute_output --partial "memory-search"
    refute_output --partial "github-plan"
}
