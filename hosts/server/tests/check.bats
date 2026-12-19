#!/usr/bin/env bats
# bats file_tags=core
# Offline checks for the deploy CLI and the runbook that drives it (SDLC #703).
#
# The privileged half -- restoring from a real repository, reading the host's own
# state -- needs smortress and root. This checks the half that does not: the verbs
# the CLI dispatches and documents, the secret manifest behind them, and the runbook
# steps the state tree depends on.
#
# The harnesses the shell suite chained inline -- the backup plane, the progress
# command, agent-recovery, the Quadlet suites and the agent shell dispatcher --
# are separate suites the runner runs on their own; operator-access was the one
# this task converted. This file keeps only the static assertions.
#
#   bats hosts/server/tests/check.bats
load ../../../tests/helpers

load ../../../tests/helpers-register
runbook=hosts/server/runbook.md

@test "every secret the deploy path reads has a manifest line and a runbook step" {
    seeded=0
    while IFS= read -r secret; do
        grep -qE "^${secret//./\\.}[[:space:]]" hosts/server/rootfs/usr/share/homelab/secrets.manifest || {
            printf '%s is read by the deploy path but is not in the decrypt manifest\n' "$secret" >&2
            seeded=1
        }
        grep -qF -- "$secret" "$runbook" || {
            printf '%s is read by the deploy path but the runbook never seeds it\n' "$secret" >&2
            seeded=1
        }
    done < <(grep -rhoE 'notifications\.yaml' \
        scripts hosts/server/rootfs/usr/libexec | sort -u)
    [[ $seeded -eq 0 ]]
}


# The daily update timer is the only deploy trigger (#1010), and a host's /etc can
# outlive the image with a disabled override on it (the drift #1014 exists to
# clear): the build is where enablement has to be stated, so a fresh image boots
# with a trigger whatever the last window left in /etc. The vendor bootc timer is
# masked beside it.
deploy_triggers_enabled_at_build() {
    grep -qE "^[[:space:]]+image-update\\.timer \\\\$" hosts/server/Containerfile
}
register "the image enables the daily image update timer" deploy_triggers_enabled_at_build

# Enablement in the enable list is not the same as enablement on the box: the build
# reads the symlink systemctl wrote, which is what a boot follows.
deploy_triggers_verified_at_build() {
    grep -qF 'test -e /etc/systemd/system/timers.target.wants/image-update.timer' \
        hosts/server/Containerfile
}
register "the build fails when the image update timer is not enabled" deploy_triggers_verified_at_build
