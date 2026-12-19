#!/usr/bin/env bats
# bats file_tags=image
# The publish split (SDLC #1234, T8): the bootc image rebuilds on the boot
# contract and the runtime extension rebuilds on its own content, and one checker
# decides which is which. Only the laptop still carries a runtime extension.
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
# Every host artifact answers to a caller of its own, so the split is an
# assertion per host and not one for the server.
hosts=(server edge laptop tang)

@test "the tree derives both sets, and every caller delegates its trigger" {
	run "$checker" --check --host laptop
	assert_success
	# The counts are the tree's, so a failure names how many paths it read: a
	# checker that read nothing would otherwise pass on an empty tree.
	assert_regex "${lines[-1]}" '^publish-scope: [1-9][0-9]* boot, [1-9][0-9]* runtime, [0-9]+ both, [0-9]+ neither \([0-9]+ tracked paths\)$'
	run "$checker" --check
	assert_success
}

@test "the scope of a path is the artifact it can change" {
	# boot: the image is built from it. runtime: the extension is. both: the
	# build reads it and the extension ships it. neither: it reaches the host
	# through no artifact at all.
	while IFS=$'\t' read -r host want path; do
		run "$checker" --host "$host" "$path"
		assert_success
		assert_equal "${lines[0]}" "$want"$'\t'"$path"
	done <<'EOF'
server	boot	hosts/server/Containerfile
server	boot	hosts/server/rootfs/etc/pam.d/sudo
server	boot	hosts/server/units/systemd/sops-decrypt.service
server	boot	hosts/server/rootfs/usr/lib/systemd/user/agent-image-update.timer
server	boot	hosts/server/rootfs/usr/lib/systemd/user/agent-image-update.service
server	boot	units/secrets/state/boot.json
server	boot	infra/scripts/build-image.sh
server	boot	.github/workflows/publish-bootc.yml
server	boot	units/platform/state/pins.env
server	neither	apps/materia/components/agent/agent-media.container
server	neither	units/tooling/src/homelab/tooling/sysext_update.py
server	neither	infra/lib/sysext/build.sh
server	neither	.github/workflows/publish-sysext.yml
server	neither	hosts/server/sysext/payload.tsv
server	neither	hosts/server/check/deploy.sh
server	neither	units/tooling/tests/test_cli.py
server	neither	infra/scripts/check/action-pins.sh
server	neither	infra/lib/python/data_plane/collectors/raw/browsing_sync.py
server	neither	apps/_shared/proxy_core.py
server	neither	units/secrets/state/cloudflare.json
server	neither	infra/scripts/tests/publish-scope.bats
laptop	boot	hosts/laptop/Containerfile
laptop	boot	hosts/laptop/rootfs/etc/profile
laptop	boot	units/tooling/src/homelab/tooling/sysext_update.py
laptop	runtime	infra/lib/sysext/build.sh
laptop	runtime	infra/lib/sysext/stage.sh
laptop	runtime	hosts/laptop/sysext/payload.tsv
laptop	runtime	hosts/laptop/sysext/usr/share/umbriel/config.toml
laptop	both	hosts/laptop/sysext/packages.txt
EOF
}

@test "a payload row is the extension's, not the image's" {
	# The unit and the program a manifest row names are shipped by the extension,
	# so the image must not rebuild for them -- and the image does not ship them,
	# so the extension must.
	while IFS= read -r source; do
		[[ -n $source ]] || continue
		run "$checker" --host laptop "$source"
		assert_success
		assert_equal "${lines[0]}" "runtime"$'\t'"$source"
	done < <(awk -F'\t' '$1 !~ /^[[:space:]]*(#|$)/ && $2 != "" { print $1 }' \
		hosts/laptop/sysext/payload.tsv)
}

@test "the two sets are printed for a human, and only the laptop has a runtime set" {
	run "$checker" --sets --host laptop
	assert_success
	assert_output --partial "boot"$'\t'"hosts/laptop/Containerfile"
	assert_output --partial "runtime"$'\t'"infra/lib/sysext/stage.sh"
	assert_output --partial "runtime"$'\t'"hosts/laptop/sysext/**"
	run "$checker" --sets --host server
	assert_success
	refute_output --partial $'runtime\t'
	refute_output --partial 'hosts/server/sysext'
}

@test "the two triggers are two files, and neither holds the other's content" {
	# The split's shape, which no classification can state: the image's caller
	# does not rebuild the extension, the extension's caller does not rebuild the
	# OS, and each names its own definition.
	image=.github/workflows/publish-laptop-image.yml
	sysext=.github/workflows/publish-laptop-sysext.yml
	run grep -cF 'publish-sysext' "$image"
	assert_output 0
	run grep -cF 'hosts/server/rootfs/**' "$sysext"
	assert_output 0
	assert grep -qF 'uses: ./.github/workflows/publish-bootc.yml' "$image"
	assert grep -qF 'uses: ./.github/workflows/publish-sysext.yml' "$sysext"
	assert grep -qF 'host: laptop' "$sysext"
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
	# Only the laptop still carries an extension; the server, edge and Pi ship no
	# runtime payload, so their runtime sets are empty rather than absent.
	for host in server edge tang; do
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
	caller=.github/workflows/publish-laptop-sysext.yml
	grep -qF 'uses: ./.github/workflows/classify-push.yml' "$caller" ||
		fail "$caller does not call the classifier"
	if grep -q '^    paths:' "$caller"; then fail "$caller still carries a path list"; fi
	grep -qF 'host: laptop' "$caller" || fail "$caller does not name laptop"
	grep -qF 'artifact: sysext' "$caller" || fail "$caller does not name the sysext"
	grep -qF "needs.classify.outputs.sysext == 'true'" "$caller" ||
		fail "$caller does not condition on the sysext output"
	for host in server edge tang; do
		run test -e ".github/workflows/publish-$host-sysext.yml"
		assert_failure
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
hosts/laptop/Containerfile
infra/lib/sysext/build.sh
hosts/laptop/sysext/packages.txt
docs/README.md
no/such/path
PATHS
	run "$checker" --host laptop --paths "$BATS_TEST_TMPDIR/paths"
	assert_success
	assert_line "boot"$'\t'"hosts/laptop/Containerfile"
	assert_line "runtime"$'\t'"infra/lib/sysext/build.sh"
	assert_line "both"$'\t'"hosts/laptop/sysext/packages.txt"
	assert_line "neither"$'\t'"docs/README.md"
	assert_line "neither"$'\t'"no/such/path"

	printf '%s' 'hosts/laptop/Containerfile' >"$BATS_TEST_TMPDIR/no-newline"
	run "$checker" --host laptop --paths "$BATS_TEST_TMPDIR/no-newline"
	assert_success
	assert_output "boot"$'\t'"hosts/laptop/Containerfile"

	run bash -c "printf '%s\n' hosts/laptop/Containerfile infra/lib/sysext/build.sh hosts/laptop/sysext/packages.txt docs/README.md no/such/path | '$checker' --host laptop --paths - --json"
	assert_success
	python3 - "$output" <<'PY'
import json, sys
doc = json.loads(sys.argv[1])
assert doc["host"] == "laptop", doc
assert doc["counts"] == {"boot": 1, "runtime": 1, "both": 1, "neither": 2}, doc
scopes = {row["path"]: row["scope"] for row in doc["paths"]}
assert scopes["hosts/laptop/Containerfile"] == "boot", scopes
assert scopes["infra/lib/sysext/build.sh"] == "runtime", scopes
assert scopes["hosts/laptop/sysext/packages.txt"] == "both", scopes
assert scopes["docs/README.md"] == "neither", scopes
assert scopes["no/such/path"] == "neither", scopes
PY
}

@test "the recipe's README does not republish the extension" {
	# Only the recipe's programs are inputs to the DDI. The page beside them is
	# a document, and a change there cannot move a byte a host merges.
	run "$checker" --host laptop infra/lib/sysext/README.md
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
	run "$checker" --check --host laptop --image-workflow "$BATS_TEST_TMPDIR/classify.yml"
	assert_success
	run "$checker" --check --host laptop --sysext-workflow "$BATS_TEST_TMPDIR/classify.yml"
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
