#!/usr/bin/env bats
# bats file_tags=image
# The publish pipeline's shape (design #1011): one matrix caller over one
# reusable workflow, one caller per bootc host over one definition, and no caller
# input spliced into a shell script in either.
#
# The workflow itself cannot run here -- a dispatch needs the environment key and
# a registry -- so everything below is what a static read can prove: the matrix is
# the tree's list of application images, the reusable workflow is the only thing
# that publishes, every input arrives as an environment variable rather than as
# script text, and the name is rejected by an executable check whose refusals this
# file runs. What only a real dispatch can prove is that the images build, sign
# and pass the anonymous pull.
#
#   bats tests/image/publish-workflows.bats
load ../helpers

reusable=.github/workflows/publish-image.yml
matrix=.github/workflows/publish-images.yml
checker=scripts/check/publish-inputs.sh
# The planner that decides which rows a push builds (SDLC #1234, T9).
plan=scripts/publish-plan.sh
# The other pipeline: three hosts' callers over one definition, so the bootc
# build, the push, the signature and the environment exist once.
bootc=.github/workflows/publish-bootc.yml
callers=(.github/workflows/publish-server-image.yml .github/workflows/publish-edge-image.yml .github/workflows/publish-laptop-image.yml .github/workflows/publish-tang-image.yml)

# contains <text> <file>: a failure names the line that went missing instead of a
# bare status, because these assertions read files rather than run commands.
contains() {
    grep -qF -- "$1" "$2" || fail "missing '$1' in $2"
}

# interpolated_runs <workflow...>: the lines of every `run:` script that
# interpolate `${{ ... }}`. A workflow expression inside a run block is replaced
# with its value before bash parses the script, so a value carrying `$( )` is
# executed; the workflow hands the same value over in `env:` instead.
interpolated_runs() {
    awk '
        {
            line = $0
            if (inrun) {
                if (line ~ /^[[:space:]]*$/) next
                if (match(line, /[^[:space:]]/) - 1 > runbase) {
                    if (line ~ /\$\{\{/) print FILENAME ":" NR ": " line
                    next
                }
                inrun = 0
            }
            if (!match(line, /^[[:space:]]*(-[[:space:]]+)?run:/)) next
            rest = substr(line, index(line, "run:") + 4)
            if (rest ~ /^[[:space:]]*[|>]/) {
                runbase = index(line, "run:") - 1
                inrun = 1
                next
            }
            if (rest ~ /\$\{\{/) print FILENAME ":" NR ": " line
        }
    ' "$@"
}

@test "the scanner reports an expression inside a run block" {
    # The check below is only worth its green if it fails for the reason it
    # exists, so the fixture is the shape the old workflow had.
    cat >"$BATS_TEST_TMPDIR/bad.yml" <<'YAML'
jobs:
  publish:
    steps:
      - name: build
        run: |
          image="ghcr.io/smores56/homelab-platform/${{ inputs.name }}"
      - name: inline
        run: docker build -f "${{ inputs.dockerfile }}" .
YAML
    run interpolated_runs "$BATS_TEST_TMPDIR/bad.yml"
    assert_output --partial 'bad.yml:6'
    assert_output --partial 'image="ghcr.io/smores56/homelab-platform/${{ inputs.name }}"'
    assert_output --partial 'bad.yml:8'
}

@test "no publish workflow interpolates an expression into a run block" {
    run interpolated_runs "$reusable" "$matrix" "$bootc" "${callers[@]}"
    assert_equal "$output" ""
}

@test "every caller input reaches its step through env, and is used quoted" {
    for variable in NAME DOCKERFILE CONTEXT PIN_PREFIX; do
        contains "          $variable: \${{ inputs." "$reusable"
    done
    # The build is the step the paths reach: an unquoted one would word-split,
    # and a leading `-` would be read as another docker option.
    contains '-f "$DOCKERFILE" \' "$reusable"
    contains '-t "$image:latest" "$CONTEXT"' "$reusable"
    contains 'image="ghcr.io/smores56/homelab-platform/$NAME"' "$reusable"
    # The name is the value that becomes a registry path, and each of the three
    # steps that reads it -- plus the validator -- takes it from the environment.
    # The sign step names none: the action takes the finished ref and repo.
    assert_equal "$(grep -cF 'NAME: ${{ inputs.name }}' "$reusable")" 4
}

@test "the publishing job does not exist until the inputs are validated" {
    contains 'run: scripts/check/publish-inputs.sh' "$reusable"
    # The publishing job is the one that installs cosign, holds the key and logs
    # in to the registry; `needs:` is what keeps it off the queue until the
    # validate job has passed, which is the "before any shell runs" claim.
    contains 'needs: validate' "$reusable"
    # One environment-bearing job, and it is not the validator.
    assert_equal "$(grep -cF 'environment: server-image' "$reusable")" 1
}

# inputs_of <workflow>: the keys of a caller's `with:` block. A caller that grew
# an input the definition does not declare fails the dispatch, so the set is
# asserted rather than trusted.
inputs_of() {
    # The caller has two with: blocks now (the classifier and the publish job);
    # the definition's inputs are the last one.
    awk '
        /^    with:$/ { buf = ""; w = 1; next }
        w && /^    [a-z]/ { if (buf != "") last = buf; w = 0; next }
        w && /^      [a-z_]+:/ { key = $1; sub(/:$/, "", key); buf = buf (buf == "" ? "" : " ") key }
        END { if (buf != "") last = buf; print last }
    ' "$1"
}

@test "the bootc callers pass only the definition's inputs" {
    assert_equal "$(inputs_of .github/workflows/publish-server-image.yml)" "image"
    assert_equal "$(inputs_of .github/workflows/publish-edge-image.yml)" "image"
    assert_equal "$(inputs_of .github/workflows/publish-laptop-image.yml)" "image"
    assert_equal "$(inputs_of .github/workflows/publish-tang-image.yml)" "image"
    for caller in "${callers[@]}"; do
        contains 'uses: ./.github/workflows/publish-bootc.yml' "$caller"
        contains 'secrets: inherit' "$caller"
    done
    # The whitelisted values, one per caller: the definition's `case` is the only
    # thing that reads them, and these two are the only values it accepts.
    contains 'image: server' .github/workflows/publish-server-image.yml
    contains 'image: edge' .github/workflows/publish-edge-image.yml
    contains 'image: laptop' .github/workflows/publish-laptop-image.yml
    contains 'image: tang' .github/workflows/publish-tang-image.yml
}

@test "each bootc caller republishes when the shared definition changes" {
    # The trigger is the classifier now: the shared definition is a boot input in
    # publish-scope.sh, and every caller delegates to the one classifier. A
    # caller that stops calling it publishes nothing when the build, sign or
    # verify changes.
    for caller in "${callers[@]}"; do
        contains 'uses: ./.github/workflows/classify-push.yml' "$caller"
    done
    run scripts/check/publish-scope.sh --sets
    assert_success
    assert_output --partial "boot"$'\t'".github/workflows/publish-bootc.yml"
}

@test "one definition builds both bootc artifacts" {
    # The laptop's publish workflow is its own definition with its own suite;
    # among the bootc files, a second `scripts/build-image.sh` would be the copy
    # this split removes.
    run grep -lF 'run: scripts/build-image.sh' "$bootc" "${callers[@]}"
    assert_success
    # The laptop is the third host the one definition carries: its base comes
    # from its own pins file, its repository from the host facts, and its own
    # checker runs before the build.
    contains 'laptop) . hosts/laptop/pins.env; base=$BASE_IMAGE ;;' "$bootc"
    contains 'laptop) . lib/hosts.d/laptop.env ;;' "$bootc"
    contains "if: inputs.image == 'laptop'" "$bootc"
    contains './hosts/laptop/check.sh' "$bootc"
    assert_equal "$output" "$bootc"
    # The name is an argument from the environment, quoted, so a value carrying a
    # `-` or a word split cannot become another argument.
    run grep -B2 -F 'run: scripts/build-image.sh "$IMAGE"' "$bootc"
    assert_output --partial 'IMAGE: ${{ inputs.image }}'
}

@test "the tang image builds on an arm64 runner and checks its own tree" {
    # The base is arm64 by tag, so an x86 runner builds every layer under qemu.
    # The runner is derived from the image inside the one definition, not from a
    # second copy of it.
    contains "runs-on: \${{ inputs.image == 'tang' && 'ubuntu-24.04-arm' || 'ubuntu-24.04' }}" "$bootc"
    contains "if: inputs.image == 'tang'" "$bootc"
    contains './hosts/tang/check.sh' "$bootc"
    # Its base comes from its own pins file and its repository from the host facts.
    contains 'tang) . hosts/tang/pins.env; base=$BASE_IMAGE ;;' "$bootc"
    contains 'tang) . lib/hosts.d/tang.env ;;' "$bootc"
}

@test "the reusable workflow whitelists the image name before anything uses it" {
    # The `case` is the only place the input becomes a file, a path or an
    # argument: the five steps that read it all take it from env, and nothing
    # outside the whitelist reaches them.
    assert_equal "$(grep -cF 'IMAGE: ${{ inputs.image }}' "$bootc")" 6
    contains 'server | edge | laptop | tang) ;;' "$bootc"
    contains '::error::unknown image %s' "$bootc"
    # One environment-bearing job, and it is the publisher, under the one
    # environment that holds the key. Deriving the name from the input would
    # ask for an environment that holds no key.
    assert_equal "$(grep -cF 'environment:' "$bootc")" 1
    contains 'environment: server-image' "$bootc"
    assert_equal "$(grep -cF "format('{0}-image'" "$bootc")" 0
}

@test "no bootc build proves a pin" {
    # Application images float on `latest` (SDLC #1282), so no build is held to a
    # pinned revision and nothing here proves provenance: one shallow checkout per
    # job, and no `fetch-depth` for a proof that no longer exists.
    assert_equal "$(grep -cF 'fetch-depth' "$bootc")" 0
    refute grep -qF 'pin-provenance' "$bootc"
}

@test "the plan is the tree's list of application images" {
    # An app-owned context builds from the whole application tree, a standalone
    # one from its own; the row's name is not derivable from either path, which
    # is why the plan declares the pair and scripts/check/app-images.sh holds the
    # declaration to the tree's ownership table.
    rows=()
    while IFS= read -r dockerfile; do
        rows+=("$dockerfile")
        run "$plan" --path "$dockerfile"
        assert_success
        assert_output --partial "$dockerfile"
    done < <(git ls-files 'images/*/Containerfile' 'apps/*/image/Containerfile' | sort)
    run "$plan" --all
    assert_success
    # Two, and both counts come from the tree: a sixth image with no row would
    # pass every other assertion here.
    assert [ "${#rows[@]}" -gt 0 ]
    assert_equal "$(cut -f2 <<<"$output" | LC_ALL=C sort)" \
        "$(printf '%s\n' "${rows[@]}" | LC_ALL=C sort)"
    # And the caller's matrix is the plan's answer rather than a second list: a
    # matrix written in the workflow and a matrix computed at run time cannot
    # both be the rows.
    contains 'matrix: ${{ fromJSON(needs.plan.outputs.base_matrix) }}' "$matrix"
    refute grep -qF '          - name:' "$matrix"
}

@test "one caller publishes the application images" {
    run grep -lF 'uses: ./.github/workflows/publish-image.yml' .github/workflows/*.yml
    assert_success
    assert_equal "$output" "$matrix"
}

@test "the check accepts a name this repository could have written" {
    run env NAME=agent-media DOCKERFILE=apps/agent_media/image/Containerfile CONTEXT=. \
        PIN_PREFIX=apps/agent_media/image/Containerfile bash "$checker"
    assert_success
    assert_output --partial 'check-publish-inputs: agent-media from apps/agent_media/image/Containerfile'
}

@test "a name carrying a command substitution is refused and nothing runs" {
    canary=$BATS_TEST_TMPDIR/canary
    run env NAME="\$(touch $canary)" DOCKERFILE=apps/agent_media/image/Containerfile CONTEXT=. \
        PIN_PREFIX=apps/agent_media/image/Containerfile bash "$checker"
    assert_failure
    assert_output --partial "name '\$(touch $canary)' does not match ^[a-z0-9-]+\$"
    refute test -e "$canary"
}

@test "a rejected input cannot write a second workflow command" {
    # The failure message carries the offending value, and a workflow command is
    # parsed per line: an unfolded newline would be a command of the caller's.
    run env NAME=$'evil\n::error::pwned' DOCKERFILE=apps/agent_media/image/Containerfile CONTEXT=. \
        PIN_PREFIX=apps/agent_media/image/Containerfile bash "$checker"
    assert_failure
    assert_output --partial 'evil ::error::pwned'
    assert_equal "$(grep -c '^::error::' <<<"$output")" 1
}

@test "a name that is a path, not a name, is refused" {
    for name in 'smores/runtime' '../images/runtime' 'Runtime' 'runtime$(id)' 'runtime;id'; do
        run env NAME="$name" DOCKERFILE=apps/agent_media/image/Containerfile CONTEXT=. \
            PIN_PREFIX=apps/agent_media/image/Containerfile bash "$checker"
        assert_failure
        assert_output --partial "name '$name' does not match"
    done
}

@test "an unset or empty input is refused before it is used" {
    for variable in NAME DOCKERFILE CONTEXT PIN_PREFIX; do
        run env NAME=agent-media DOCKERFILE=apps/agent_media/image/Containerfile CONTEXT=. \
            PIN_PREFIX=apps/agent_media/image/Containerfile "$variable=" bash "$checker"
        assert_failure
        assert_output --partial "$variable is unset or empty"
    done
}

@test "a path input outside the checkout is refused" {
    for dockerfile in '/etc/passwd' '../secrets/boot.json' 'images/$(id)/Containerfile'; do
        run env NAME=agent-media DOCKERFILE="$dockerfile" CONTEXT=. \
            PIN_PREFIX=apps/agent_media/image/Containerfile bash "$checker"
        assert_failure
        refute_output --partial 'check-publish-inputs: agent-media from'
    done
    # And a row whose path does not resolve is a matrix typo, named as one.
    run env NAME=agent-media DOCKERFILE=images/nosuch/Containerfile CONTEXT=. \
        PIN_PREFIX=images/nosuch/Containerfile bash "$checker"
    assert_failure
    assert_output --partial "dockerfile 'images/nosuch/Containerfile' is not a file"
}

@test "every publish path signs through the one action and one bundle format" {
    # bootc, apps and the mirror must not restate the flag set: a cosign major
    # bump flips the default to the referrer bundle, and a host that only reads
    # the legacy .sig tag would then reject every image.
    for path in "$bootc" "$reusable"; do
        contains 'uses: ./.github/actions/sign-image' "$path"
    done
    sign_action=.github/actions/sign-image/action.yml
    contains '--new-bundle-format=false' "$sign_action"
    contains '--use-signing-config=false' "$sign_action"
    contains '--new-bundle-format=false' scripts/mirror-quadlet-images.sh
    # The bootc publish logs in to a RUNNER_TEMP config; an export does not
    # cross steps, so the action is told where it is.
    contains 'docker_config: ${{ runner.temp }}/docker-config' "$bootc"
    # The repository the signature proves comes from the ref being signed, not
    # from a second input that could disagree with it.
    refute grep -q 'inputs.repo' "$sign_action"
    # No workflow signs inline: the action and the mirror script are the only
    # two places a signature is written.
    run grep -l 'cosign sign' .github/workflows/*.yml
    assert_equal "$status" 1
}

@test "the bootc summary reports the digest the push published" {
    # Two tags. The push moves `latest` and also writes a dated rollback tag,
    # and the `--digestfile` it wrote is the immutable handle both name. The
    # summary quotes that digest and names both tags; the step used to carry a
    # per-run tag through a second output, and splitting the step without it
    # left `$image` unbound under set -u after `latest` had already moved.
    contains 'echo "digest=${digest}"' "$bootc"
    contains 'DIGEST: ${{ steps.push.outputs.digest }}' "$bootc"
    contains 'echo "pin: ${IMAGE_REPO}:latest"' "$bootc"
    contains 'echo "digest: ${IMAGE_REPO}@${DIGEST}"' "$bootc"
}

@test "every bootc publish also pushes a dated rollback tag" {
    # UTC to the second, so two publishes on one day cannot collide and the
    # tags sort chronologically. It is one code path for all four images, and
    # `latest` remains the only tag a host follows.
    contains 'dated="${IMAGE_REPO}:$(date -u +%Y%m%dT%H%M%SZ)"' "$bootc"
    contains 'podman tag "${IMAGE_REPO}:latest" "$dated"' "$bootc"
    contains 'podman push --authfile "$authfile" "$dated"' "$bootc"
    contains 'echo "tag=${dated}"' "$bootc"
    contains 'TAG: ${{ steps.push.outputs.tag }}' "$bootc"
    contains 'echo "- \`${TAG}\` (dated rollback handle)"' "$bootc"
}

@test "no publish tags an image with the commit" {
    # `sha-<12>` is gone (design #1272): the digest is the immutable handle,
    # `latest` moves, and the dated tag records the publish, so a run cannot
    # publish a commit-shaped reference no host follows.
    for workflow in "$reusable" "$bootc"; do
        run grep -cF 'sha-${GITHUB_SHA' "$workflow"
        assert_output 0
        run grep -cF 'sha-' "$workflow"
        assert_output 0
    done
    contains '-t "$image:latest" "$CONTEXT"' "$reusable"
    contains 'docker push "$image:latest"' "$reusable"
    contains 'podman push --authfile "$authfile" --digestfile "$RUNNER_TEMP/digest" \' "$bootc"
    contains '"${IMAGE_REPO}:latest"' "$bootc"
}

@test "only a release moves latest, and nothing is signed otherwise" {
    # Both publishes gate the push: a dispatch from a branch builds and stops,
    # and the bootc one also stops on a rerun -- except the laptop's, whose
    # `bootc upgrade` follows the tag and whose rerun is the repair.
    for workflow in "$reusable" "$bootc"; do
        contains 'if [[ $REF != refs/heads/main ]]; then' "$workflow"
        contains 'not publishing; this run is $REF, not main' "$workflow"
    done
    contains 'if [[ $ATTEMPT != 1 && $IMAGE != laptop ]]; then' "$bootc"
    # The signature follows the push: a run that published nothing has no digest
    # to sign and no pull to prove.
    contains "if: steps.build.outputs.digest != ''" "$reusable"
    contains "if: steps.push.outputs.digest != ''" "$bootc"
    # The digest the signer proves is the one the push wrote, and the anonymous
    # pull is that same digest rather than the tag it moved.
    contains 'ghcr.io/smores56/homelab-platform/$NAME@$DIGEST' "$reusable"
    contains 'ref: ${{ steps.push.outputs.repo }}@${{ steps.push.outputs.digest }}' "$bootc"
}

# --- the per-row plan (SDLC #1234, T9) ---------------------------------------

@test "the derived rows are built after the rows they read by tag" {
    # agent-opencode's FROM names agent-runtime:latest, a tag this pipeline
    # moves. Built beside the base row it resolved the tag the branch started
    # from, so the run that changed the base published the old bytes on top
    # (agent-scoped-op's first deploy). The plan splits the rows by
    # derives_from and the caller orders the halves with needs:.
    run "$plan" --all --only derived
    assert_success
    assert_equal "$output" "agent-opencode"$'\t'"images/agent-opencode/Containerfile"
    run "$plan" --all --only base
    assert_success
    refute_output --partial 'agent-opencode'
    # The halves partition the plan: a row in neither would never build, and one
    # in both would build twice.
    all=$("$plan" --all | LC_ALL=C sort)
    halves=$({ "$plan" --all --only base; "$plan" --all --only derived; } | LC_ALL=C sort)
    assert_equal "$halves" "$all"
    contains 'matrix: ${{ fromJSON(needs.plan.outputs.base_matrix) }}' "$matrix"
    contains 'matrix: ${{ fromJSON(needs.plan.outputs.derived_matrix) }}' "$matrix"
    contains 'needs: [plan, publish]' "$matrix"
    contains "needs.publish.result != 'failure'" "$matrix"
}

@test "the two halves write separate matrix outputs into one step" {
    run "$plan" --all --only base --prefix base --github-output
    assert_success
    assert_output --partial 'base_matrix={'
    assert_output --partial 'base_count='
    refute_output --partial 'derived_'
}

@test "the plan builds exactly one image for a one-app change" {
    # The union filter is the workflow's, so a run starts for any app tree; the
    # plan is what makes the run build one image instead of seven.
    run "$plan" --path apps/agent_egress/collector.py
    assert_success
    assert_equal "$output" "agent-egress"$'\t'"apps/agent_egress/image/Containerfile"
}

@test "the plan maps a source outside the image's own tree to the image that copies it" {
    # agent-runtime is built from the host tree and from other apps' modules:
    # the plan reads the Containerfile's COPY list, so the row follows the code.
    run "$plan" --path apps/agent_proxy/proxy.py
    assert_success
    assert_equal "$output" "agent-proxy"$'\t'"apps/agent_proxy/image/Containerfile"$'\n'"agent-runtime"$'\t'"images/agent-runtime/Containerfile"$'\n'"agent-opencode"$'\t'"images/agent-opencode/Containerfile"
    run "$plan" --path lib/python/data_plane/collectors/raw/simplefin.py
    assert_output --partial 'agent-runtime'
    assert_output --partial 'agent-opencode'
    # nanobot copies no collector, so a collector's change is not a rebuild of it.
    refute_output --partial 'nanobot'
}

@test "the plan maps the shared proxy core to every image that copies it" {
    run "$plan" --path apps/_shared/proxy_core.py
    assert_success
    assert_output "agent-proxy"$'\t'"apps/agent_proxy/image/Containerfile"$'\n'"agent-runtime"$'\t'"images/agent-runtime/Containerfile"$'\n'"agent-opencode"$'\t'"images/agent-opencode/Containerfile"$'\n'"tinyfish-proxy"$'\t'"apps/tinyfish_proxy/image/Containerfile"
}

@test "the plan builds nothing for a change no image is built from" {
    # The paths that used to rebuild everything through the union filter, and
    # still start a run when every app pipeline changes at once.
    for path in docs/conventions.md tests/image/publish-workflows.bats \
        scripts/check/names.sh apps/agent_profile/README.md; do
        run "$plan" --path "$path"
        assert_success
        assert_equal "$output" ""
    done
}

@test "a dispatch, and a push with no predecessor, build every row" {
    want=$("$plan" --all | wc -l)
    run "$plan" --all
    assert_success
    assert_equal "$(wc -l <<<"$output")" "$want"
    # A branch's first push has no commit to diff against, and the all-zero
    # `github.event.before` is what names it.
    run "$plan" --changed 0000000000000000000000000000000000000000 "$(git rev-parse HEAD)"
    assert_success
    assert_equal "$(wc -l <<<"$output")" "$want"
}

@test "an unchanged range and the matrix output" {
    # The diff is the pushed range, so a range with nothing in it plans no build.
    run "$plan" --changed "$(git rev-parse HEAD)" "$(git rev-parse HEAD)"
    assert_success
    assert_equal "$output" ""
    # The job reads its strategy.matrix from this, so an empty plan has to be a
    # matrix with no rows and a count of zero rather than an error.
    run "$plan" --path docs/conventions.md --github-output
    assert_success
    assert_equal "$output" $'matrix={"include":[]}\ncount=0'
    run "$plan" --path apps/agent_egress/collector.py --matrix
    assert_equal "$output" \
        '{"include":[{"name":"agent-egress","dockerfile":"apps/agent_egress/image/Containerfile"}]}'
}

@test "the trigger and the plan name the same paths" {
    # Both directions, over the tree. A path the filter claims starts a run that
    # must build something -- otherwise the run exists to publish nothing. A path
    # a row is built from must start a run, or that change never reaches the
    # plan. Neither is visible in the YAML: one is the union of the other.
    filters=$BATS_TEST_TMPDIR/filters
    patterns=$BATS_TEST_TMPDIR/patterns
    sed -n '/^    paths:/,/^  workflow_dispatch:/p' "$matrix" |
        sed -n 's/^ *- "\(.*\)"$/\1/p' >"$filters"
    "$plan" --inputs | cut -f2 | LC_ALL=C sort -u >"$patterns"
    run awk -v filters="$filters" -v patterns="$patterns" '
        function glob(p,   re, i, c) {
            re = "^"
            for (i = 1; i <= length(p); i++) {
                c = substr(p, i, 1)
                if (c == "*") re = re ".*"
                else if (c == "?") re = re "."
                else if (index("\\^$.[](){}|+", c)) re = re "\\" c
                else re = re c
            }
            return re "$"
        }
        FILENAME == filters && $0 != "" {
            k++
            filter[k] = $0
            filter_re[k] = glob($0)
            next
        }
        FILENAME == patterns && $0 != "" {
            n++
            pattern_re[n] = glob($0)
            next
        }
        {
            claimed = 0
            for (i = 1; i <= k; i++)
                if (substr(filter[i], 1, 1) != "!" && $0 ~ filter_re[i]) claimed = 1
            mapped = 0
            for (i = 1; i <= n; i++) if ($0 ~ pattern_re[i]) mapped = 1
            if (claimed != mapped) printf " %s (%s)", $0, (claimed ? "trigger only" : "plan only")
        }
    ' "$filters" "$patterns" <(git ls-files)
    assert_output ""
}

@test "the publish path lints the built image" {
    bootc=.github/workflows/publish-bootc.yml
    contains 'podman run --rm --entrypoint /usr/bin/bootc "$IMAGE" container lint' "$bootc"
    contains 'IMAGE: ${{ steps.build.outputs.image }}' "$bootc"
    contains 'image=%s' scripts/build-image.sh
    contains '$image' scripts/build-image.sh
}
