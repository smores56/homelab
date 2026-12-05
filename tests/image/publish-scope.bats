#!/usr/bin/env bats
# bats file_tags=image
# The publish split (SDLC #1234, T8): the bootc image rebuilds on the boot
# contract and the runtime extension rebuilds on its own content, and one checker
# decides which is which.
#
# The design's complaint was measurable: 492 commits in two weeks rebuilt and
# rebooted the host, and 451 of them touched no boot-critical file. A path filter
# guessed at in two YAML files cannot hold that line -- the two files drift from
# the Containerfile the moment a COPY moves -- so scripts/check/publish-scope.sh
# derives both sets from the tree and refuses a filter that disagrees with them.
# Everything below runs that checker: its verdicts on real paths, its refusals
# against fixture workflows, and the two triggers it holds together.
#
#   bats tests/image/publish-scope.bats
load ../helpers

checker=scripts/check/publish-scope.sh
image_workflow=.github/workflows/publish-server-image.yml
sysext_workflow=.github/workflows/publish-server-sysext.yml
# Every host artifact answers to a caller of its own, so the split is an
# assertion per host and not one for the server.
hosts=(server edge laptop tang)

@test "both filters are the sets the tree derives" {
	run "$checker" --check
	assert_success
	# The counts are the tree's, so a failure names how many paths it read: a
	# checker that read nothing would otherwise pass on an empty filter.
	assert_regex "${lines[-1]}" '^publish-scope: [1-9][0-9]* boot, [1-9][0-9]* runtime, [0-9]+ both, [0-9]+ neither \([0-9]+ tracked paths\)$'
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
runtime	hosts/server/units/quadlet/syncthing.container
boot	secrets/boot.json
boot	scripts/sysext-update.sh
boot	scripts/build-image.sh
boot	.github/workflows/publish-bootc.yml
boot	lib/pins.env
runtime	lib/sysext/build.sh
both	hosts/server/sysext/payload.tsv
runtime	hosts/server/units/systemd/restic-verify.timer
runtime	hosts/server/scripts/tailscale-serve.sh
both	lib/sysext/prune-image.sh
neither	hosts/server/check/deploy.sh
neither	hosts/server/scripts/immich-media-split.sh
neither	scripts/check/action-pins.sh
neither	lib/python/data_plane/collectors/raw/browsing_sync.py
neither	apps/agent_proxy/proxy.py
neither	secrets/cloudflare.json
neither	tests/image/publish-scope.bats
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

@test "a filter that claims a path neither artifact is built from is refused" {
	# The reboot the design counts: a CI-only script on the image's trigger.
	fixture=$BATS_TEST_TMPDIR/image.yml
	sed 's|^      - "hosts/server/Containerfile"$|      - "hosts/server/Containerfile"\n      - "scripts/check/**"|' \
		"$image_workflow" >"$fixture"
	grep -qF '      - "scripts/check/**"' "$fixture" || fail "the fixture did not gain the entry"
	run "$checker" --check --image-workflow "$fixture"
	assert_failure
	assert_output --partial 'scripts/check/publish-scope.sh cannot change either artifact'
	assert_output --partial 'triggers on it'
}

@test "a filter that stops naming a source the image is built from is refused" {
	# The other direction, which is an image that stays silently stale instead of
	# absent: the entry is removed and packing nothing happens. Every host's
	# filter is held to it, because the failure is per host and silent.
	for host in "${hosts[@]}"; do
		fixture=$BATS_TEST_TMPDIR/image-$host.yml
		grep -vF '      - "lib/pins.env"' ".github/workflows/publish-$host-image.yml" >"$fixture"
		grep -qF -- '- "lib/pins.env"' "$fixture" && fail "$host still names lib/pins.env"
		run "$checker" --check --host "$host" --image-workflow "$fixture"
		assert_failure
		assert_output --partial 'lib/pins.env is boot contract'
		assert_output --partial 'does not trigger on it: the image stays stale'
	done
}

@test "a filter that claims the other artifact's path is refused" {
	# An image-only path on the extension's trigger is a DDI rebuilt for a tree
	# the extension does not ship; the reverse is the OS rebuild this split ends.
	fixture=$BATS_TEST_TMPDIR/sysext.yml
	sed 's|^      - "hosts/server/sysext/\*\*"$|      - "hosts/server/sysext/**"\n      - "hosts/server/rootfs/**"|' \
		"$sysext_workflow" >"$fixture"
	grep -qF '      - "hosts/server/rootfs/**"' "$fixture" || fail "the fixture did not gain the entry"
	run "$checker" --check --sysext-workflow "$fixture"
	assert_failure
	assert_output --partial 'hosts/server/rootfs/etc/pam.d/sudo changes the image only'
	assert_output --partial 'triggers on it'
}

@test "a payload row the extension's filter does not name is refused" {
	# The manifest is the table; the filter is a copy of its left column, and a
	# row added to one without the other publishes nothing for the new content.
	fixture=$BATS_TEST_TMPDIR/sysext.yml
	grep -vF '      - "hosts/server/scripts/tailscale-cli.sh"' "$sysext_workflow" >"$fixture"
	run "$checker" --check --sysext-workflow "$fixture"
	assert_failure
	assert_output --partial 'hosts/server/scripts/tailscale-cli.sh is runtime plane'
	assert_output --partial 'does not trigger on it: the extension stays stale'
}

@test "the filter reading takes any YAML quoting, and only the entries" {
	# The assertion is the coverage, not the spelling: a bare or single-quoted
	# entry is the same filter, a `!` entry excludes, and a comment inside the
	# list is not a pattern.
	fixture=$BATS_TEST_TMPDIR/image.yml
	awk '
        /^    paths:$/ { print; print "      # a comment inside the list is not an entry"; next }
        /^      - "/ {
            entry = $0
            sub(/^      - "/, "", entry)
            sub(/"$/, "", entry)
            printf "      - %s\n", (NR % 3 == 0) ? entry : (NR % 3 == 1) ? "\047" entry "\047" : entry
            next
        }
        { print }
    ' "$image_workflow" >"$fixture"
	run "$checker" --check --image-workflow "$fixture"
	assert_success
}

@test "a wildcard that does not cross a directory is refused" {
	# GitHub reads `lib/*` as one component and bash reads it as the whole tree,
	# so a checker that accepted it would pass a filter that publishes more than
	# it claims.
	fixture=$BATS_TEST_TMPDIR/image.yml
	sed 's|^      - "lib/pins.env"$|      - "lib/*"|' "$image_workflow" >"$fixture"
	run "$checker" --check --image-workflow "$fixture"
	assert_failure
	assert_output --partial 'lib/* is a single-segment glob'
}

@test "the sets and the workflow filters are the same list" {
	# --sets is the derived side, printed for a human; the workflows' paths: are
	# the declared side. Nothing asserts they are equal by hand: --check does, and
	# this test only proves --sets reports the two sets rather than one.
	run "$checker" --sets
	assert_success
	assert_output --partial "boot"$'\t'"hosts/server/Containerfile"
	assert_output --partial "runtime"$'\t'"lib/sysext/stage.sh"
	assert_output --partial "boot"$'\t'"!hosts/server/scripts/tailscale-serve.sh"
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

@test "each host's filter is the boot set its tree derives" {
	# The four hosts share one publish definition and differ only in what their
	# Containerfile copies, so one checker runs four derivations: the edge used to
	# claim `lib/**` whole, which is the OS rebuild and reboot for code the image
	# never reads, and the laptop and tang filters had the same shape.
	for host in "${hosts[@]}"; do
		run "$checker" --check --host "$host"
		assert_success
		assert_regex "${lines[-1]}" \
			'^publish-scope: [0-9]+ boot, [0-9]+ runtime, [0-9]+ both, [0-9]+ neither \([0-9]+ tracked paths\)$'
	done
	# The Pi ships no extension, so its runtime set is empty rather than absent:
	# nothing there can be the runtime plane's, and the summary says so.
	run "$checker" --check --host tang
	assert_success
	assert_output --partial ', 0 runtime, 0 both, '
}

@test "each host's filter is what --sets prints, entry for entry" {
	# --check proves the filter covers every tracked path the derivation names;
	# this proves the two are one list, so the filter can be regenerated from
	# --sets after a COPY moves instead of being edited until the counts match.
	for host in "${hosts[@]}"; do
		"$checker" --sets --host "$host" | awk -F'\t' '$1 == "boot" { print $2 }' |
			LC_ALL=C sort >"$BATS_TEST_TMPDIR/derived"
		sed -n '/^    paths:/,/^  workflow_dispatch:/p' \
			".github/workflows/publish-$host-image.yml" |
			sed -n 's/^ *- "\(.*\)"$/\1/p' | LC_ALL=C sort >"$BATS_TEST_TMPDIR/declared"
		run diff -u "$BATS_TEST_TMPDIR/derived" "$BATS_TEST_TMPDIR/declared"
		assert_success
	done
}

@test "a host filter that claims a tree no COPY reads is refused" {
	# The blanket `lib/**` this task removes: it published the OS for the
	# data-plane library, the sysext recipe and the docs beside it, none of which
	# a host Containerfile copies.
	for host in edge laptop tang; do
		fixture=$BATS_TEST_TMPDIR/$host-lib.yml
		sed 's|^      - "scripts/build-image.sh"$|      - "scripts/build-image.sh"\n      - "lib/**"|' \
			".github/workflows/publish-$host-image.yml" >"$fixture"
		grep -qF '      - "lib/**"' "$fixture" || fail "the fixture did not gain the entry"
		run "$checker" --check --host "$host" --image-workflow "$fixture"
		assert_failure
		assert_output --partial 'cannot change either artifact'
		assert_output --partial 'triggers on it'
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
lib/sysext/build.sh
hosts/server/sysext/payload.tsv
docs/README.md
no/such/path
PATHS
	run "$checker" --paths "$BATS_TEST_TMPDIR/paths"
	assert_success
	assert_line "boot"$'\t'"hosts/server/Containerfile"
	assert_line "runtime"$'\t'"lib/sysext/build.sh"
	assert_line "both"$'\t'"hosts/server/sysext/payload.tsv"
	assert_line "neither"$'\t'"docs/README.md"
	assert_line "neither"$'\t'"no/such/path"

	printf '%s' 'hosts/server/Containerfile' >"$BATS_TEST_TMPDIR/no-newline"
	run "$checker" --paths "$BATS_TEST_TMPDIR/no-newline"
	assert_success
	assert_output "boot"$'\t'"hosts/server/Containerfile"

	run bash -c "printf '%s\n' hosts/server/Containerfile lib/sysext/build.sh hosts/server/sysext/payload.tsv docs/README.md no/such/path | '$checker' --paths - --json"
	assert_success
	python3 - "$output" <<'PY'
import json, sys
doc = json.loads(sys.argv[1])
assert doc["host"] == "server", doc
assert doc["counts"] == {"boot": 1, "runtime": 1, "both": 1, "neither": 2}, doc
scopes = {row["path"]: row["scope"] for row in doc["paths"]}
assert scopes["hosts/server/Containerfile"] == "boot", scopes
assert scopes["lib/sysext/build.sh"] == "runtime", scopes
assert scopes["hosts/server/sysext/payload.tsv"] == "both", scopes
assert scopes["docs/README.md"] == "neither", scopes
assert scopes["no/such/path"] == "neither", scopes
PY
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
	assert_output --partial 'has no trigger: no paths: filter and no classifier'
}

@test "the classifier turns a push range into the two artifact booleans" {
	# The workflow itself cannot run here, so the static contract is what a
	# review can hold: the full range, the classifier call, and two outputs the
	# callers condition on.
	classifier=.github/workflows/classify-push.yml
	grep -qF 'fetch-depth: 0' "$classifier" || fail "the classifier checks out history"
	grep -qF 'scripts/check/publish-scope.sh --host "$HOST" --paths' "$classifier" ||
		fail "the classifier calls publish-scope"
	grep -qF 'jq -r' "$classifier" || fail "the classifier reads the counts"
	grep -qF 'echo "image=$image" >>"$GITHUB_OUTPUT"' "$classifier" ||
		fail "the classifier exports image"
	grep -qF 'echo "sysext=$sysext" >>"$GITHUB_OUTPUT"' "$classifier" ||
		fail "the classifier exports sysext"
	grep -qF 'workflow_dispatch' "$classifier" || fail "a dispatch names its artifact"
}
