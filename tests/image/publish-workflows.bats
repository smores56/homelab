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
    contains '-t "$image:$tag" "$CONTEXT"' "$reusable"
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
    sed -n '/^    with:$/,/^    [a-z]/p' "$1" | sed -n 's/^      \([a-z_]*\):.*/\1/p' | paste -sd' '
}

@test "the bootc callers pass only the definition's inputs" {
    assert_equal "$(inputs_of .github/workflows/publish-server-image.yml)" "image validate_pins"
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
    contains 'validate_pins: true' .github/workflows/publish-server-image.yml
    contains 'image: edge' .github/workflows/publish-edge-image.yml
    contains 'image: laptop' .github/workflows/publish-laptop-image.yml
    contains 'image: tang' .github/workflows/publish-tang-image.yml
}

@test "each bootc caller republishes when the shared definition changes" {
    # The trigger lives in the caller, so the definition appears in no `paths:`
    # of its own: a caller that omits it publishes nothing when the shared build,
    # sign or verify changes, and the last image built from the old definition
    # stays the current one. That is how a fix to `fetch-depth` reached main
    # without rebuilding the server.
    for caller in "${callers[@]}"; do
        contains "- \".github/workflows/publish-bootc.yml\"" "$caller"
    done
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

@test "validate_pins is what gates the pin proof" {
    # Two steps read the flag -- the tools the proof needs and the proof itself --
    # and the history its checkout fetches follows the same flag, so the edge's
    # publish does not pay for either.
    assert_equal "$(grep -cF 'if: inputs.validate_pins' "$bootc")" 2
    assert_equal "$(grep -cF 'if: ${{ inputs.validate_pins }}' "$bootc")" 1
    contains 'run: scripts/check/pin-provenance.sh --check --commit "$GITHUB_SHA"' "$bootc"
    # The proof is the step the `if:` immediately above it owns: a flag that only
    # reached the tools would run the proof unconditionally.
    distance=$(awk '/if: inputs.validate_pins/ { gate = NR } /pin-provenance\.sh/ { print NR - gate }' "$bootc")
    assert [ "$distance" -le 6 ]
}

@test "no checkout depth is an expression, and the pin proof fetches history" {
    # `fetch-depth` is a count, and the expression language reads 0 as false, so
    # `inputs.validate_pins && 0 || 1` yielded 1 in both branches: the proof ran
    # on a shallow clone and could not find the pinned revision. Depth is a
    # literal here, which is what a dispatch proved the hard way.
    assert_equal "$(grep -cF 'fetch-depth: ${{' "$bootc")" 0
    assert_equal "$(grep -cF 'fetch-depth: 0' "$bootc")" 1
}

@test "the matrix is the tree's list of application images" {
    rows=()
    while IFS= read -r dockerfile; do
        # An app-owned context builds from the whole application tree, a
        # standalone one from its own; the row's name is not derivable from
        # either path, which is why scripts/check/app-images.sh holds the
        # name-to-owner declaration and this holds the matrix to the tree.
        tree=${dockerfile%/Containerfile}
        tree=${tree%/image}
        rows+=("$dockerfile")
        contains "            dockerfile: $dockerfile" "$matrix"
        # The trigger has to name the tree the row builds, or a change to it
        # republishes everything but the image that changed.
        contains "      - \"$tree/**\"" "$matrix"
    done < <(git ls-files 'images/*/Containerfile' 'apps/*/image/Containerfile' | sort)
    # Five, and the count is derived from the tree above: a sixth image with no
    # row would pass every other assertion here.
    assert [ "${#rows[@]}" -gt 0 ]
    assert_equal "${#rows[@]}" "$(grep -cF '          - name:' "$matrix")"
}

@test "one caller publishes the application images" {
    run grep -lF 'uses: ./.github/workflows/publish-image.yml' .github/workflows/*.yml
    assert_success
    assert_equal "$output" "$matrix"
}

@test "the check accepts a name this repository could have written" {
    run env NAME=waterfox DOCKERFILE=apps/waterfox_ingest/image/Containerfile CONTEXT=. \
        PIN_PREFIX=apps/waterfox_ingest/image/Containerfile bash "$checker"
    assert_success
    assert_output --partial 'check-publish-inputs: waterfox from apps/waterfox_ingest/image/Containerfile'
}

@test "a name carrying a command substitution is refused and nothing runs" {
    canary=$BATS_TEST_TMPDIR/canary
    run env NAME="\$(touch $canary)" DOCKERFILE=apps/waterfox_ingest/image/Containerfile CONTEXT=. \
        PIN_PREFIX=apps/waterfox_ingest/image/Containerfile bash "$checker"
    assert_failure
    assert_output --partial "name '\$(touch $canary)' does not match ^[a-z0-9-]+\$"
    refute test -e "$canary"
}

@test "a rejected input cannot write a second workflow command" {
    # The failure message carries the offending value, and a workflow command is
    # parsed per line: an unfolded newline would be a command of the caller's.
    run env NAME=$'evil\n::error::pwned' DOCKERFILE=apps/waterfox_ingest/image/Containerfile CONTEXT=. \
        PIN_PREFIX=apps/waterfox_ingest/image/Containerfile bash "$checker"
    assert_failure
    assert_output --partial 'evil ::error::pwned'
    assert_equal "$(grep -c '^::error::' <<<"$output")" 1
}

@test "a name that is a path, not a name, is refused" {
    for name in 'smores/waterfox' '../images/waterfox' 'Waterfox' 'waterfox$(id)' 'waterfox;id'; do
        run env NAME="$name" DOCKERFILE=apps/waterfox_ingest/image/Containerfile CONTEXT=. \
            PIN_PREFIX=apps/waterfox_ingest/image/Containerfile bash "$checker"
        assert_failure
        assert_output --partial "name '$name' does not match"
    done
}

@test "an unset or empty input is refused before it is used" {
    for variable in NAME DOCKERFILE CONTEXT PIN_PREFIX; do
        run env NAME=waterfox DOCKERFILE=apps/waterfox_ingest/image/Containerfile CONTEXT=. \
            PIN_PREFIX=apps/waterfox_ingest/image/Containerfile "$variable=" bash "$checker"
        assert_failure
        assert_output --partial "$variable is unset or empty"
    done
}

@test "a path input outside the checkout is refused" {
    for dockerfile in '/etc/passwd' '../secrets/boot.json' 'images/$(id)/Containerfile'; do
        run env NAME=waterfox DOCKERFILE="$dockerfile" CONTEXT=. \
            PIN_PREFIX=apps/waterfox_ingest/image/Containerfile bash "$checker"
        assert_failure
        refute_output --partial 'check-publish-inputs: waterfox from'
    done
    # And a row whose path does not resolve is a matrix typo, named as one.
    run env NAME=waterfox DOCKERFILE=images/nosuch/Containerfile CONTEXT=. \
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

@test "the bootc summary step gets the tag the push step used" {
    # The push step owns the tag; the summary step prints the ref a host is meant
    # to switch to. Splitting the step without passing the tag left `$image`
    # unbound under set -u, after `latest` had already moved.
    contains 'echo "tag=${tag}"' "$bootc"
    contains 'TAG: ${{ steps.push.outputs.tag }}' "$bootc"
    contains 'image="${IMAGE_REPO}:${TAG}"' "$bootc"
}
