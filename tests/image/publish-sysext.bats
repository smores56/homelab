#!/usr/bin/env bats
# bats file_tags=image
# The sysext publish pipeline (T2): one reusable, per-host workflow that builds
# the DDI from the host's /usr tree, signs it with the verity key, and publishes
# a fixed release asset the host's updater can fetch.
#
#   bats tests/image/publish-sysext.bats
load ../helpers

workflow=.github/workflows/publish-sysext.yml
recipe=lib/sysext/build.sh

@test "the workflow is callable per host with a /usr source" {
    grep -qF 'workflow_call:' "$workflow"
    grep -qF 'host:' "$workflow"
    grep -qF 'source:' "$workflow"
    grep -qF 'hosts/*/sysext|lib/sysext/*' "$workflow"
    grep -qF 'test -d "$SOURCE/usr"' "$workflow"
}

@test "the publish job holds the verity key and writes a release" {
    grep -qF 'environment: server-image' "$workflow"
    grep -qF 'SYSEXT_VERITY_KEY' "$workflow"
    grep -qF 'SYSEXT_VERITY_CERT' "$workflow"
    grep -qF 'contents: write' "$workflow"
    grep -qF 'lib/sysext/build.sh' "$workflow"
    grep -qF 'gh release upload' "$workflow"
    grep -qF 'erofs-utils' "$workflow"
}

@test "the publish job builds where the target's policy is installed" {
    grep -qF 'container: registry.fedoraproject.org/fedora:45' "$workflow"
    grep -qF 'selinux-policy-targeted' "$workflow"
    grep -qF 'libselinux-utils' "$workflow"
}

@test "the workflow never runs on a pull request" {
    ! grep -qF 'pull_request' "$workflow"
}

@test "the recipe runs the sysext DDI mode and stages the host release file" {
    grep -qF -- '--make-ddi=sysext' "$recipe"
    grep -qF 'extension-release.d/extension-release.$host' "$recipe"
    grep -qF 'SYSEXT_ID' "$recipe"
    grep -qF 'SYSEXT_VERSION_ID' "$recipe"
}
