#!/usr/bin/env bats
# bats file_tags=image
# The publish split (SDLC #1234, T8): the bootc image rebuilds on the boot
# contract and the runtime extension rebuilds on its own content, and one checker
# decides which is which.
#
# The design's complaint was measurable: 492 commits in two weeks rebuilt and
# rebooted the host, and 451 of them touched no boot-critical file. The trigger
# used to be a path filter guessed at in two YAML files; it is now one classifier
# over the push range, and infra/scripts/check/publish-scope.sh derives both sets from
# the tree and refuses a caller that does not delegate to it.
# Everything below runs that checker: its verdicts on real paths, its refusals
# against fixture workflows, and the two triggers it holds together.
#
#   bats infra/scripts/tests/publish-scope.bats
load ../../../tests/helpers

checker=infra/scripts/check/publish-scope.sh
image_workflow=.github/workflows/publish-server-image.yml
sysext_workflow=.github/workflows/publish-server-sysext.yml
# Every host artifact answers to a caller of its own, so the split is an
# assertion per host and not one for the server.
hosts=(server edge laptop tang)

@test "the tree derives both sets, and every caller delegates its trigger" {
	run "$checker" --check
	assert_success
	# The counts are the tree's, so a failure names how many paths it read: a
	# checker that read nothing would otherwise pass on an empty tree.
	assert_regex "${lines[-1]}" '^publish-scope: [1-9][0-9]* boot, [1-9][0-9]* runtime, [0-9]+ both, [0-9]+ neither \([0-9]+ tracked paths\)$'
}

# SDLC #1335, T4: every server unit is the image's or the payload's, exactly once.
# `--check` refuses the tree otherwise; this names the two files the answer lives
# in, so a reader sees the partition and not only its verdict.
@test "every server unit is the image's or the payload's" {
	local units=$BATS_TEST_TMPDIR/units listed=$BATS_TEST_TMPDIR/listed rows=$BATS_TEST_TMPDIR/rows
	find hosts/server/units/systemd -maxdepth 1 -type f -printf '%f\n' | sort >"$units"
	awk '{ sub(/#.*/, ""); gsub(/[[:space:]]+$/, ""); if ($0 != "") print }' \
		hosts/server/boot-units.list | sort >"$listed"
	awk -F'\t' '$1 !~ /^[[:space:]]*(#|$)/ && $2 ~ /^\/usr\/lib\/systemd\/system\// {
		n = $2; sub(/.*\//, "", n); print n }' \
		hosts/server/sysext/payload.tsv | sort >"$rows"
	# Disjoint, and together they name every unit the host authors.
	assert_equal "$(comm -12 "$listed" "$rows")" ''
	assert_equal "$(comm -23 "$units" <(sort -u "$listed" "$rows"))" ''
}

# The refusals themselves. The check reads hosts/<host>/, so the fixture is a
# throwaway git repo holding one under a real host name -- the script refuses a
# name it does not know, and the name only selects paths inside the fixture.
scope_fixture() { # <name>: prints the fixture repo's path
	local repo=$BATS_TEST_TMPDIR/$1 artifact
	install -d "$repo/hosts/server/sysext" "$repo/hosts/server/units/systemd" \
		"$repo/.github/workflows"
	printf 'FROM scratch\n' >"$repo/hosts/server/Containerfile"
	: >"$repo/hosts/server/units/systemd/boot.service"
	: >"$repo/hosts/server/units/systemd/moved.service"
	printf 'boot.service\n' >"$repo/hosts/server/boot-units.list"
	# The owner loop reads the validated parse, never the manifest itself: the
	# leading-space comment carries a tab and a unit-like second field, and the
	# row ends in CRLF. A raw loop reads the comment as boot.service's owner and
	# loses moved.service to the trailing CR; both verdicts are unchanged here
	# (SDLC #21).
	printf 'hosts/server/units/systemd/moved.service\t/usr/lib/systemd/system/moved.service\r\n' \
		>"$repo/hosts/server/sysext/payload.tsv"
	printf '  # boot.service is the image\047s\t/usr/lib/systemd/system/boot.service\n' \
		>>"$repo/hosts/server/sysext/payload.tsv"
	printf 'FROM scratch\n' >"$repo/.github/workflows/publish-sysext.yml"
	for artifact in image sysext; do
		{
			printf 'uses: ./.github/workflows/classify-push.yml\n'
			printf "needs.classify.outputs.%s == 'true'\n" "$artifact"
		} >"$repo/.github/workflows/publish-server-$artifact.yml"
	done
	git -C "$repo" init -q && git -C "$repo" add -A
	printf '%s\n' "$repo"
}

run_scope() { # <fixture repo>
	local repo=$1 checker_abs=$PWD/$checker
	run bash -c 'cd "$1" && shift && "$@"' _ "$repo" "$checker_abs" --host server --check
}

@test "the classifier accepts a host whose units have one owner each" {
	repo=$(scope_fixture accepted)
	run_scope "$repo"
	assert_success
}

@test "the classifier refuses a unit in neither file" {
	repo=$(scope_fixture neither)
	: >"$repo/hosts/server/units/systemd/orphan.service"
	git -C "$repo" add -A
	run_scope "$repo"
	assert_failure
	assert_output --partial 'orphan.service is neither'
}

@test "the classifier refuses a unit in both files" {
	repo=$(scope_fixture both)
	printf 'hosts/server/units/systemd/boot.service\t/usr/lib/systemd/system/boot.service\n' \
		>>"$repo/hosts/server/sysext/payload.tsv"
	run_scope "$repo"
	assert_failure
	assert_output --partial 'boot.service is in'
}

@test "the scope of a path is the artifact it can change" {
	# boot: the image is built from it. runtime: the extension is. both: the
	# build reads it and the extension ships it. neither: it reaches the host
	# through no artifact at all.
	while IFS=$'\t' read -r want path; do
		run "$checker" "$path"
		assert_success
		assert_equal "${lines[0]}" "$want"$'\t'"$path"
	done <<'EOF'
boot	hosts/server/Containerfile
boot	hosts/server/rootfs/etc/pam.d/sudo
boot	hosts/server/units/systemd/sops-decrypt.service
neither	apps/materia/components/agent/agent-media.container
boot	secrets/boot.json
boot	infra/scripts/sysext-update.sh
boot	infra/scripts/build-image.sh
boot	.github/workflows/publish-bootc.yml
boot	infra/lib/pins.env
runtime	infra/lib/sysext/build.sh
both	hosts/server/sysext/payload.tsv
runtime	hosts/server/rootfs/usr/lib/systemd/user/agent-image-update.timer
runtime	hosts/server/rootfs/usr/lib/systemd/user/agent-image-update.service
both	infra/lib/sysext/prune-image.sh
neither	hosts/server/check/deploy.sh
neither	hosts/server/scripts/immich-media-split.sh
neither	infra/scripts/check/action-pins.sh
neither	infra/lib/python/data_plane/collectors/raw/browsing_sync.py
neither	apps/_shared/proxy_core.py
neither	secrets/cloudflare.json
neither	infra/scripts/tests/publish-scope.bats
EOF
}

@test "a payload row is the extension's, not the image's" {
	# The unit and the program a manifest row names are shipped by the extension
	# and pruned back out of the image, so the image must not rebuild for them --
	# and the image does not ship them, so the extension must.
	while IFS= read -r source; do
		[[ -n $source ]] || continue
		run "$checker" "$source"
		assert_success
		assert_equal "${lines[0]}" "runtime"$'\t'"$source"
	done < <(awk -F'\t' '$1 !~ /^[[:space:]]*(#|$)/ && $2 != "" { print $1 }' \
		hosts/server/sysext/payload.tsv)
}

@test "the two sets are printed for a human" {
	# The derived side, printed for a human. Nothing declared is left to compare:
	# the callers delegate their trigger to the classifier, and this only proves
	# --sets reports the two sets rather than one.
	run "$checker" --sets
	assert_success
	assert_output --partial "boot"$'\t'"hosts/server/Containerfile"
	assert_output --partial "runtime"$'\t'"infra/lib/sysext/stage.sh"
	assert_output --partial "boot"$'\t'"!hosts/server/rootfs/usr/lib/systemd/user/agent-image-update.timer"
}

@test "the two triggers are two files, and neither holds the other's content" {
	# The split's shape, which no classification can state: the image's caller
	# does not rebuild the extension, the extension's caller does not rebuild the
	# OS, and each names its own definition.
	run grep -cF 'publish-sysext' "$image_workflow"
	assert_output 0
	run grep -cF 'hosts/server/rootfs/**' "$sysext_workflow"
	assert_output 0
	assert grep -qF 'uses: ./.github/workflows/publish-bootc.yml' "$image_workflow"
	assert grep -qF 'uses: ./.github/workflows/publish-sysext.yml' "$sysext_workflow"
	assert grep -qF 'host: server' "$sysext_workflow"
}

# --- every host (SDLC #1234, T9) ---------------------------------------------

@test "each host's caller is the classifier, and the tree still derives its sets" {
	# The four hosts share one publish definition and differ only in what their
	# Containerfile copies. The caller no longer carries a filter to compare: it
	# delegates the trigger, and --check still proves the tree's derivation.
	for host in "${hosts[@]}"; do
		run "$checker" --check --host "$host"
		assert_success
		assert_regex "${lines[-1]}" \
			'^publish-scope: [0-9]+ boot, [0-9]+ runtime, [0-9]+ both, [0-9]+ neither \([0-9]+ tracked paths\)$'
	done
	# The Pi and the edge ship no extension, so their runtime sets are empty
	# rather than absent: nothing there can be the runtime plane's, and the
	# summary says so.
	for host in tang edge; do
		run "$checker" --check --host "$host"
		assert_success
		assert_output --partial ', 0 runtime, 0 both, '
	done
}

@test "every caller delegates its trigger and names its host and artifact" {
	# The cutover's static shape: no caller keeps a paths: list, every caller
	# calls the one classifier, and each names the host and artifact it builds.
	for host in "${hosts[@]}"; do
		caller=.github/workflows/publish-$host-image.yml
		grep -qF 'uses: ./.github/workflows/classify-push.yml' "$caller" ||
			fail "$caller does not call the classifier"
		if grep -q '^    paths:' "$caller"; then fail "$caller still carries a path list"; fi
		grep -qF "host: $host" "$caller" || fail "$caller does not name $host"
		grep -qF 'artifact: image' "$caller" || fail "$caller does not name the image"
		grep -qF "needs.classify.outputs.image == 'true'" "$caller" ||
			fail "$caller does not condition on the image output"
	done
	for host in server laptop; do
		caller=.github/workflows/publish-$host-sysext.yml
		grep -qF 'uses: ./.github/workflows/classify-push.yml' "$caller" ||
			fail "$caller does not call the classifier"
		if grep -q '^    paths:' "$caller"; then fail "$caller still carries a path list"; fi
		grep -qF "host: $host" "$caller" || fail "$caller does not name $host"
		grep -qF 'artifact: sysext' "$caller" || fail "$caller does not name the sysext"
		grep -qF "needs.classify.outputs.sysext == 'true'" "$caller" ||
			fail "$caller does not condition on the sysext output"
	done
}
@test "an unknown host is refused rather than derived" {
	# The host selects the Containerfile, the manifest and the facts, so a typo
	# has to stop before it reads another host's tree and calls the result this
	# one's.
	run "$checker" --check --host nas
	assert_failure 2
	assert_output --partial 'publish-scope: unknown host: nas'
}

@test "--paths classifies an explicit list, and --json carries the same scopes" {
	# The push classifier reads the diff, not the tree: a file list is the
	# input, and the answer has to be the same four scopes the tree walk gives.
	# The unknown path is a file the diff can name but the checkout cannot see
	# (a deletion), so it is `neither`, not an error.
	cat >"$BATS_TEST_TMPDIR/paths" <<'PATHS'
hosts/server/Containerfile
infra/lib/sysext/build.sh
hosts/server/sysext/payload.tsv
docs/README.md
no/such/path
PATHS
	run "$checker" --paths "$BATS_TEST_TMPDIR/paths"
	assert_success
	assert_line "boot"$'\t'"hosts/server/Containerfile"
	assert_line "runtime"$'\t'"infra/lib/sysext/build.sh"
	assert_line "both"$'\t'"hosts/server/sysext/payload.tsv"
	assert_line "neither"$'\t'"docs/README.md"
	assert_line "neither"$'\t'"no/such/path"

	printf '%s' 'hosts/server/Containerfile' >"$BATS_TEST_TMPDIR/no-newline"
	run "$checker" --paths "$BATS_TEST_TMPDIR/no-newline"
	assert_success
	assert_output "boot"$'\t'"hosts/server/Containerfile"

	run bash -c "printf '%s\n' hosts/server/Containerfile infra/lib/sysext/build.sh hosts/server/sysext/payload.tsv docs/README.md no/such/path | '$checker' --paths - --json"
	assert_success
	python3 - "$output" <<'PY'
import json, sys
doc = json.loads(sys.argv[1])
assert doc["host"] == "server", doc
assert doc["counts"] == {"boot": 1, "runtime": 1, "both": 1, "neither": 2}, doc
scopes = {row["path"]: row["scope"] for row in doc["paths"]}
assert scopes["hosts/server/Containerfile"] == "boot", scopes
assert scopes["infra/lib/sysext/build.sh"] == "runtime", scopes
assert scopes["hosts/server/sysext/payload.tsv"] == "both", scopes
assert scopes["docs/README.md"] == "neither", scopes
assert scopes["no/such/path"] == "neither", scopes
PY
}

@test "the recipe's README does not republish the extension" {
	# Only the recipe's programs are inputs to the DDI. The page beside them is
	# a document, and a change there cannot move a byte a host merges: #371
	# edited it and republished edge's extension with no payload change.
	run "$checker" infra/lib/sysext/README.md
	assert_success
	assert_output "neither"$'\t'"infra/lib/sysext/README.md"
}

@test "a caller with the classifier and no path list is a trigger" {
	# The cutover shape: the caller keeps its workflow and its inputs, delegates
	# the trigger to classify-push.yml, and has no paths: block to drift.
	cat >"$BATS_TEST_TMPDIR/classify.yml" <<'YAML'
on:
  push:
    branches: [main]
jobs:
  classify:
    uses: ./.github/workflows/classify-push.yml
  publish:
    needs: classify
    # One fixture serves both artifacts, so it names both gates.
    if: needs.classify.outputs.image == 'true' || needs.classify.outputs.sysext == 'true'
YAML
	run "$checker" --check --image-workflow "$BATS_TEST_TMPDIR/classify.yml"
	assert_success
	run "$checker" --check --sysext-workflow "$BATS_TEST_TMPDIR/classify.yml"
	assert_success
}

@test "a caller with neither a path list nor the classifier has no trigger" {
	# The refusal that keeps a deleted paths: block from becoming a caller that
	# never publishes: the classifier is the only other trigger this checker
	# knows.
	cat >"$BATS_TEST_TMPDIR/silent.yml" <<'YAML'
on:
  push:
    branches: [main]
jobs:
  publish:
    runs-on: ubuntu-latest
    steps:
      - run: true
YAML
	run "$checker" --check --image-workflow "$BATS_TEST_TMPDIR/silent.yml"
	assert_failure
	assert_output --partial 'has no classifier'
}

@test "the classifier workflow runs the program the suite exercises" {
	# The decision is infra/scripts/classify-push.sh (infra/scripts/tests/classify-push.bats
	# drives it); what is left here is the workflow's half: full history for the
	# range, no token left behind, and its three inputs passed through.
	workflow=.github/workflows/classify-push.yml
	grep -qF 'fetch-depth: 0' "$workflow" || fail "the classifier checks out history"
	grep -qF 'persist-credentials: false' "$workflow" ||
		fail "the classifier leaves the token in .git/config"
	grep -qF './infra/scripts/classify-push.sh' "$workflow" ||
		fail "the workflow does not run the classifier program"
	grep -qF 'HOST: ${{ inputs.host }}' "$workflow" ||
		fail "the workflow does not pass the host"
	grep -qF 'ARTIFACT: ${{ inputs.artifact }}' "$workflow" ||
		fail "the workflow does not pass the artifact"
	grep -qF 'BEFORE: ${{ inputs.before }}' "$workflow" ||
		fail "the workflow does not pass the range's start"
	grep -qF 'SHA: ${{ inputs.sha }}' "$workflow" ||
		fail "the workflow does not pass the range's end"
}
