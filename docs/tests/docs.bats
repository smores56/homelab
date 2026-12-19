#!/usr/bin/env bats
# bats file_tags=docs
# The documentation reference check, run the way CI's check job runs a selected suite.
#
#   bats docs/tests/docs.bats
#
# The command is the group table's line verbatim, so the test fails for the same
# reason the group would, and the checker's own output is the failure text.
load ../../tests/helpers

load ../../tests/helpers-assert
load ../../tests/helpers-git
@test "every documentation reference resolves" {
    run python3 infra/scripts/check/doc-refs.py
    assert_success
}

@test "no retired agent framework brand remains" {
    assert_no_retired_agent_brand
}

# The deploy model is timers, and the drill is what proves it: a runbook that
# drops either leaves an operator with no procedure for the plane it operates.
# Two assertions rather than a doc linter: the names are the ones the units are
# installed as, so a renamed timer fails here with the runbook that still names
# the old one.
@test "the server runbook holds the daily deploy and greenboot rollback drill" {
    runbook=hosts/server/runbook.md
    assert grep -qF '4.10 Daily deploy and greenboot rollback drill' "$runbook"
    for timer in image-update.timer state-snapshot.timer; do
        assert grep -qF "$timer" "$runbook"
    done
    assert grep -qF 'grub2-editenv /boot/grub2/grubenv list' "$runbook"
}

# The server runtime plane is the image now, and the old extension is retired
# once by hand. The one-time migration is asserted with the operators it needs:
# quarantining the active file, stopping and masking its old timer, deleting the
# extension copies, sweeping the /etc links and the rollback route. The server
# runbook points at the laptop runbook for the one extension that remains.
@test "the server runbook retires the legacy extension and points to the laptop surface" {
    runbook=hosts/server/runbook.md
    assert grep -qF '5.16 Retire the legacy server runtime extension' "$runbook"
    assert grep -qF '/var/lib/extensions/server.sysext.raw*' "$runbook"
    assert grep -qF 'sudo systemctl stop sysext-update.timer' "$runbook"
    assert grep -qF 'sudo systemctl mask sysext-update.timer' "$runbook"
    assert grep -qF 'sudo find /etc/systemd/system -xtype l -delete' "$runbook"
    assert grep -qF 'systemd-sysext refresh --image-policy=root=signed' "$runbook"
    assert grep -qF '5.17 The laptop' "$runbook"
    assert grep -qF 'hosts/laptop/runbook.md' "$runbook"
}

# `/var/home` is outside every dataset, so the web terminal's token store and
# zellij's resurrection cache are only recoverable from the `home` capture. A
# restore that promises the session back without saying its panes are empty, or
# a token store without its re-mint command, leaves the operator at an
# unauthorized login. The section must also say what no restore returns:
# `~/.ssh` is the ssh plane's call, and the capture itself is not landed yet.
@test "the server runbook says what a home restore returns and what is re-minted" {
    runbook=hosts/server/runbook.md
    section=$(sed -n '/^#### Restore the operator.s home state$/,/^### 7\.2/p' "$runbook")
    assert grep -qF '/var/lib/state/home' <<<"$section"
    assert grep -qF 'recreates a session empty' <<<"$section"
    assert grep -qF 'sudo -u smores -H /usr/bin/zellij web --create-token --token-name operator' <<<"$section"
    assert grep -qF '/.ssh` is neither backed up nor restored' <<<"$section"
    assert grep -qF 'task:capture-home-state' <<<"$section"
}

@test "the install runbook says the image ships its runtime plane directly" {
    runbook=hosts/server/runbook.md
    assert grep -qF 'The image ships its runtime plane directly' "$runbook"
    assert grep -qF "systemctl list-timers 'agent-collect-*' --all --no-pager" "$runbook"
    assert grep -qF 'systemctl is-active tailscale-serve.service' "$runbook"
    refute grep -qF 'sysext-first-boot.service' "$runbook"
    refute grep -qF 'hosts/server/boot-units.list' "$runbook"
}

# A placeholder in a procedure is a step nobody can run. The rule is repo-wide
# (`AGENTS.md`), so the scan is too: every tracked page is read, and the only
# allowed matches are the lines that state the rule, name the calendar
# component, or list the issue-status vocabulary (`status:todo|...`), never a
# literal placeholder.
@test "the tracked page placeholder scan reads only the machine domains" {
    # The rule is the machine's: the user domain has its own docs and its own
    # gate, and words like "todo" there are prose, not a placeholder.
    mapfile -t pages < <(machine_files '*.md')
    assert test "${#pages[@]}" -gt 0
    # Strip the exempt tokens from each matching line before judging it, so an
    # exempt word elsewhere on the line cannot hide a real placeholder beside it.
    run bash -c '
        grep -nHiE "\b(TODO|TBD)\b" "$@" \
            | sed -E "s/status:(todo|in-progress|done|canceled|approved|needs-reapproval)//g;
                      s/VTODO//g;
                      s/no TODO\/TBD placeholders//g" \
            | grep -iE "\b(TODO|TBD)\b"
    ' _ "${pages[@]}"
    assert_output ""
}

# The laptop stages and a person reboots, and no unit rolls back a deployment
# that booted badly. The drill is the only proof of the way back, so its heading
# and the commands the rehearsal depends on are asserted inside the section.
@test "the laptop runbook holds the staged-update and rollback drill" {
    drill=$(sed -n '/^## 8\. The staged-update drill/,$p' hosts/laptop/runbook.md)
    assert grep -qF '### Observation — after every window' <<<"$drill"
    assert grep -qF '### Rollback rehearsal' <<<"$drill"
    assert grep -qF 'systemctl list-timers image-update.timer' <<<"$drill"
    # shellcheck disable=SC2088 # a literal ~ in prose is the path the reminder writes
    assert grep -qF '~/.local/state/bootc-update-pending' <<<"$drill"
    assert grep -qF 'rpm-ostree status' <<<"$drill"
    assert_equal "$(grep -cF 'sudo bootc rollback' <<<"$drill")" 2
    # twice as a step, once in the marker's own `command=` line
    assert_equal "$(grep -cF 'sudo systemctl reboot' <<<"$drill")" 3
}

# The card is the only copy of the Tang keys, and the restore is a person with
# an archive. Both halves are asserted inside the section: the checks the drill
# compares against step 1, and the binding proof that needs no reboot.
@test "the tang runbook holds the key-restore and cutover drill" {
    drill=$(sed -n '/^## 11\. The key-restore and cutover drill/,$p' hosts/tang/runbook.md)
    assert grep -qF '### Key restore' <<<"$drill"
    assert grep -qF '### Cutover rehearsal' <<<"$drill"
    assert grep -qF 'tar -C /var/db/tang -cf -' <<<"$drill"
    assert grep -qF 'sha256sum /var/db/tang/*.jwk' <<<"$drill"
    assert grep -qF 'tang-show-keys 7654' <<<"$drill"
    assert grep -qF '/etc/homelab/expected-thumbprint' <<<"$drill"
    assert grep -qF 'clevis luks pass -d /dev/disk/by-partlabel/root' <<<"$drill"
    assert grep -qF 'chmod 0400 /run/root-clevis.key' <<<"$drill"
    assert grep -qF 'shred -u /run/root-clevis.key' <<<"$drill"
    assert grep -qF 'greenboot-healthcheck.service' <<<"$drill"
    assert grep -qF '/etc/homelab/tailscale-authkey' <<<"$drill"
    assert grep -qF 'curl -fsS http://10.0.0.193:7654/adv' <<<"$drill"
}

# The index is the map a reader starts from: a tracked page the table omits is a
# page nobody finds. The count has to be the table's own length, so adding a
# page without the prose or the row fails here.
@test "every tracked docs page has a row in the index" {
    tracked=$(git ls-files 'docs/*.md' | grep -v '^docs/README\.md$')
    assert test -n "$tracked"
    listed=$(sed -n '/^| Document | What it is |/,/^$/p' docs/README.md | grep -c '^| `' || true)
    assert_equal "$(printf '%s\n' "$tracked" | grep -c .)" "$listed"
    for page in $tracked; do
        assert grep -qF "\`${page#docs/}\`" docs/README.md
    done
    assert grep -qF 'Eight pages.' docs/README.md
}

@test "the recovery kit holds the extension key and how to retire it" {
    kit=docs/recovery-kit.md
    assert grep -qF "The runtime extension's key" "$kit"
    assert grep -qF 'SYSEXT_VERITY_KEY' "$kit"
    assert grep -qF 'infra/lib/containers/sysext-verity.pem' "$kit"
    assert grep -qF -- '--host laptop --source hosts/laptop/sysext' "$kit"
    assert grep -qF 'hosts/laptop/runbook.md' "$kit"
}

@test "the laptop runbook stages the extension key and holds its rollback" {
    runbook=hosts/laptop/runbook.md
    assert grep -qF '#### Stage the sysext verity key' "$runbook"
    assert grep -qF 'SYSEXT_VERITY_KEY --env server-image' "$runbook"
    assert grep -qF 'laptop.sysext.raw.prev' "$runbook"
    assert grep -qF 'systemd-sysext refresh --always-refresh=yes --image-policy=root=signed' "$runbook"
}

# The soft reboot is the update path's new half, and an operator needs three
# things from the runbook: what it resets, how to force the full reboot once bootc
# has staged a soft one, and where the host recorded which happened. The server
# and the edge both run the window, so both statements are checked.
@test "both runbooks hold the soft reboot and its force" {
	for runbook in hosts/server/runbook.md hosts/edge/runbook.md; do
		assert grep -qF 'bootc upgrade --apply --soft-reboot=auto' "$runbook"
		assert grep -qF 'SYSTEMCTL_SKIP_AUTO_SOFT_REBOOT=1 systemctl reboot' "$runbook"
		assert grep -qF 'SoftRebootsCount' "$runbook"
		assert grep -qF '/var/lib/homelab/update/restarts.tsv' "$runbook"
		assert grep -qF -- '--restarts' "$runbook"
		assert grep -qF 'bootc rollback' "$runbook"
	done
}

# `systemctl soft-reboot` looks like the lever and is not: bootc is what prepares
# /run/nextroot, and `required` does not guard an unchanged spec. The runbook must
# say both, and give the deliberate proof (the booted digest staged as a new
# spec), so an operator does not read a no-op as a failed experiment.
@test "the server runbook says what a soft reboot needs and how to prove one" {
	runbook=hosts/server/runbook.md
	section=$(sed -n '/^### 5\.21/,/^### 5\.22/p' "$runbook")
	assert grep -qF 'A bare `systemctl soft-reboot` does nothing' <<<"$section"
	assert grep -qF 'bootc prepares `/run/nextroot`' <<<"$section"
	assert grep -qF '`required` is not a guard' <<<"$section"
	assert grep -qF 'a digest-only reference' <<<"$section"
	assert grep -qF -- '--soft-reboot required' <<<"$section"
}

# The shared token grep above passed an edge runbook that named none of the
# levers: both pages run the window, but only the edge states the bare command's
# no-op, `required`'s non-guard, and where `capable` is decided. The edge gets
# its own slice so a sentence dropped from its section fails here.
@test "the edge runbook says what a soft reboot needs and where capable is decided" {
	runbook=hosts/edge/runbook.md
	section=$(sed -n '/^### Soft reboot, and forcing a full one/,/^### Move the box into the homelab namespace/p' "$runbook")
	assert grep -qF '`systemctl soft-reboot` on its own does nothing' <<<"$section"
	assert grep -qF 'Only `bootc upgrade --apply` or `bootc switch --apply`' <<<"$section"
	assert grep -qF 'prepares `/run/nextroot`' <<<"$section"
	assert grep -qF '`required` is not a guard' <<<"$section"
	assert grep -qF '`capable` is decided at staging by comparing the booted `/etc/selinux`' <<<"$section"
	assert grep -qF "store with the incoming image's" <<<"$section"
}

# `ostree-finalize-staged` relinks the booted policy at every shutdown that
# finalizes a staged deployment, soft reboot included, so a moved mtime is the
# normal path and not the divergence §5.21 warns about. The distinction is
# pinned so an operator reads a fresh mtime as a relink (bytes unchanged) and
# goes looking for a changed module set, port label, boolean or file-contexts
# entry only when the store's contents actually differ.
@test "the server runbook separates the policy relink from a divergence" {
	runbook=hosts/server/runbook.md
	section=$(sed -n '/^### 5\.21/,/^### 5\.22/p' "$runbook")
	assert grep -qF '`ostree-finalize-staged` relinks `/etc/selinux/targeted/policy/policy.35`' <<<"$section"
	assert grep -qF 'the bytes do not change' <<<"$section"
	assert grep -qF 'a changed module set, port label, boolean or file-contexts entry' <<<"$section"
}

# The window's own restart is SIGTERM to a oneshot. Both runbooks must say that
# the expected teardown is success and that a stop the operator asked for pages
# nobody; a reader who reads a failed job as a page, or a stop as a failure,
# would misdiagnose the next night's window.
@test "both runbooks hold the restart-as-success and the operator stop" {
	for runbook in hosts/server/runbook.md hosts/edge/runbook.md; do
		assert grep -qF 'SuccessExitStatus=SIGTERM' "$runbook"
		assert grep -qF 'systemctl stop` or a maintenance reboot during the window' "$runbook"
		assert grep -qF 'does not page: the operator asked for it' "$runbook"
	done
}

@test "the edge runbook holds its drill and the edge update timer" {
    runbook=hosts/edge/runbook.md
    assert grep -qF 'Daily deploy and greenboot rollback drill (edge)' "$runbook"
    assert grep -qF 'image-update.timer' "$runbook"
    assert grep -qF 'boot-counter-arm.service' "$runbook"
}

# The design's own complaint was that no document said which tree an agent
# reads (SDLC #1227). The mounts are the truth, so the check reads them rather
# than a copy of them: a feed mounted into the agent without a read path in the
# document fails here, and so does a container path the units do not mount.
@test "every mount an agent reads is documented with its path" {
    document=docs/agent-data-plane.md
    assert test -f "$document"
    # The container paths the personal agent mounts read-only, taken from the
    # unit itself: the document cannot name a path nobody mounts, and a
    # mount added without a read path in the document fails here.
    mapfile -t mounted < <(
        grep -hoE '^Volume=/srv/(photos|music):[^:]+:ro$|^Volume=/var/lib/state/agent/feeds:[^:]+:ro$' \
            apps/materia/components/agent/agent-local.container |
            sed 's/^Volume=[^:]*://; s/:ro$//' | sort -u
    )
    assert_equal "${#mounted[@]}" 3
    for path in "${mounted[@]}"; do
        assert grep -qF "\`$path" "$document"
    done
    # Each feed is named, not only the directory they share.
    for feed in calendar finance browsing mail; do
        assert grep -qF "/opt/data/feeds/$feed" "$document"
    done
}

# A folder name on disk is not always the provider's folder name, and the
# document says what the rule is. Both halves are checked against the collector
# itself, so a rewritten encoder cannot leave the document describing the old one.
@test "the folder key rule the document states is the one the collector applies" {
    run python3 - <<'PY'
import sys

sys.path.insert(0, "infra/lib/python")
from data_plane.collectors.stream.imap import folder_key, folder_of

# Flat names keep their own directory; a name with a separator, a colon or a
# percent is percent-encoded behind a leading `%`.
assert folder_key("Archive") == "Archive"
assert folder_key("Archive/2024") == "%Archive%2F2024"
assert folder_key("Sent: 2024") == "%Sent%3A%202024"
assert folder_key("100%") == "%100%25"
assert folder_of(folder_key("Archive/2024")) == "Archive/2024"
print("folder-key ok")
PY
    assert_success
    assert_contains "$output" folder-key ok
    document=docs/agent-data-plane.md
    assert grep -qF '%Archive%2F2024' "$document"
    for character in '/' ':' '%'; do
        assert grep -qF "\`$character\`" "$document"
    done
}

# Tang is the second factor for every Clevis-bound disk, and the card is a spare
# rather than a backup: the kit manifest names what the item carries, and the
# runbook spends it by seeding a rebuilt server from the attachments. A row that
# leaves the manifest leaves the only copy of the key set behind it (SDLC #1462).
@test "the kit manifest lists the Tang JWK escrow" {
    manifest=$(sed -n '/^## Items$/,/^## Where each row is used$/p' docs/recovery-kit.md)
    row=$(grep -F '| Tang JWK key set + thumbprint |' <<<"$manifest")
    assert test -n "$row"
    assert grep -qF '`/var/db/tang`' <<<"$row"
    assert grep -qF 'signing key' <<<"$row"
    assert grep -qF 'private `d`' <<<"$row"
    assert grep -qF 'file attachments' <<<"$row"
    assert grep -qF 'custom field' <<<"$row"
    # The drill proves the attachments cold; its verifier stays in the kit.
    assert grep -qF 'jose jwk thp' docs/recovery-kit.md
}

@test "the tang runbook exports, restores and re-binds the keys" {
    runbook=hosts/tang/runbook.md
    export_section=$(sed -n '/^### Export the key set to the kit$/,/^### Restore the key set from the kit$/p' "$runbook")
    assert grep -qF 'homelab core recovery' <<<"$export_section"
    assert grep -qF 'sha256sum /var/db/tang/*.jwk' <<<"$export_section"
    assert grep -qF 'tang-show-keys 7654' <<<"$export_section"
    restore=$(sed -n '/^### Restore the key set from the kit$/,/^### Re-bind a host when the key set is lost$/p' "$runbook")
    assert grep -qF 'homelab core recovery' <<<"$restore"
    assert grep -qF 'install -d -o tang -g tang -m 0750 /var/db/tang' <<<"$restore"
    assert grep -qF "find /tmp/tang-restore -maxdepth 1 -type f -name '*.jwk'" <<<"$restore"
    assert grep -qF 'restorecon -R /var/db/tang' <<<"$restore"
    assert grep -qF 'tang-show-keys 7654' <<<"$restore"
    assert grep -qF '/etc/homelab/expected-thumbprint' <<<"$restore"
    rebind=$(sed -n '/^### Re-bind a host when the key set is lost$/,/^## 6/p' "$runbook")
    assert grep -qF 'tangd-keygen /var/db/tang' <<<"$rebind"
    bind=$(grep -A1 'clevis luks bind' <<<"$rebind")
    assert grep -qF 'clevis luks bind -y -k -' <<<"$bind"
    assert grep -qF '"thp"' <<<"$bind"
    assert grep -qF 'clevis luks pass -d /dev/disk/by-partlabel/root -s' <<<"$rebind"
    assert grep -qF 'chmod 0400 /run/root-clevis.key' <<<"$rebind"
    assert grep -qF 'shred -u /run/root-clevis.key' <<<"$rebind"
    refute grep -qF '>/tmp/k' <<<"$rebind"
}

# Each service and repository is one resticprofile profile and one instance of
# its component's daily timer template. The operator steps are the commands that
# run a profile, inspect its snapshots, read its composed retention/check policy
# and page on failure; the runbook must carry each line, because nothing else
# runs them by hand.
@test "the server runbook holds the resticprofile backup and retention steps" {
    runbook=hosts/server/runbook.md
    assert grep -qF '6.5 Back up, verify and retain the services' "$runbook"
    assert grep -qF 'sudo systemctl start photos-backup-ssd.service' "$runbook"
    assert grep -qF 'sudo systemctl start photos-backup-r2.service' "$runbook"
    assert grep -qF 'resticprofile --dry-run --config' "$runbook"
    assert grep -qF 'keep-daily = 14' "$runbook"
    assert grep -qF 'keep-weekly = 8' "$runbook"
    assert grep -qF 'keep-monthly = 12' "$runbook"
    assert grep -qF 'read-data-subset = "1/30"' "$runbook"
    assert grep -qF 'OnFailure=deploy-page@%n.service' "$runbook" ||
        assert grep -qF 'deploy-page@%n.service' "$runbook"
    assert grep -qF 'Unit=%i.service' "$runbook"
    assert grep -qF 'immich-backup@photos-backup-ssd.timer' "$runbook"
    assert grep -qF "systemctl list-timers --all --no-pager '*-backup@*.timer'" "$runbook"
    assert grep -qF "grep -c '@.*-backup-'" "$runbook"
    assert grep -qF "xargs -r systemctl is-enabled" "$runbook"
    assert grep -qF "systemctl list-timers --all --no-pager '*-backup-*.timer' | grep -v '@'" "$runbook"
    assert grep -qF "! -name '*@*'" "$runbook"
    refute grep -qF '`<service>-backup-<target>.service` and `.timer`' "$runbook"
    refute grep -qF 'run-lifecycle' "$runbook"
    refute grep -qF 'restic-verify' "$runbook"
}

# Linger is the half of the retire pass the operator cannot see. A host
# installed before 2026-12-07 keeps `user@<uid>.service` up on linger alone,
# and the retirement script refuses while it is active -- so the section must
# name the stop, the uid it needs, and the disable that keeps it down after the
# reboot, rather than leaving the operator at that refusal. The sysusers unit is
# the other half: it survives in /etc and recreates the account at the next
# boot, so the section must name the unit and its dated backups too.
@test "the server runbook stops the user manager and names the sysusers unit" {
    runbook=hosts/server/runbook.md
    section=$(sed -n '/^### 5\.24 Retire the apps account and its datasets$/,/^## 6\. Recover$/p' "$runbook")
    assert grep -qF 'sudo loginctl disable-linger apps' <<<"$section"
    assert grep -qF 'sudo systemctl stop user@972.service' <<<"$section"
    assert grep -qF 'id -u apps' <<<"$section"
    assert grep -qF '/etc/sysusers.d' <<<"$section"
    assert grep -qF '.bak-*' <<<"$section"
}

# The state window stops every writer before it copies, and two of the writers
# the current image runs hold `/var/lib/state/agent/*`: the agent's own proxies.
# The rollback runs against the path they were pointed at after the forward step
# moved it, so its stop list must name them again or a proxy keeps writing on the
# folding tree. The switch to a mounted root is also conditional, because a host
# already on this image has `tank/state` mounted and `zfs set mountpoint` refuses
# while it is, leaving the operator stopped mid-window.
@test "the state window quiesces the agent proxies and skips a completed switch" {
    runbook=hosts/server/runbook.md
    section=$(sed -n '/^### 1\.15 Migrate the state root/,/^## 2\. GitHub/p' "$runbook")
    assert grep -qF 'agent-egress-proxy.service' <<<"$section"
    rollback=$(sed -n '/^# Rollback, in this order\./,/^```$/p' <<<"$section")
    grep -qF -- 'agent-egress-proxy.service' <<<"$rollback" || {
        printf 'rollback stop list omits: agent-egress-proxy.service\n' >&2
        return 1
    }
    assert grep -qF 'already mounted' <<<"$section"
}

# The fold left the pool with three lifecycle roots and one restore table, and
# the storage page is where a reader learns the difference between a root and a
# dataset row. The cache section also names the write roots outside every
# dataset: that list is an inventory, not a boundary a writer cannot cross.
@test "the datasets page names the three roots, the write roots and the restore table" {
    page=docs/datasets.md
    section=$(sed -n '/^## Cache$/,/^## /p' "$page")
    for root in tank/raw tank/state tank/cache; do
        assert grep -qF "$root" <<<"$section"
    done
    assert grep -qF 'host_write_roots' <<<"$section"
    assert grep -qF 'control, repository and cache' <<<"$section"
    refute grep -qF 'cache and sysext' <<<"$section"
    assert grep -qF 'enumeration, not protection' <<<"$section"
    assert grep -qF 'one restore table' "$page"
    assert grep -qF '`service_paths`' "$page"
    refute grep -qF 'unrestored dataset' "$page"
}

# §1.15 is the only record of the un-fold, so it stays in the runbook. It is
# history now: the heading says it completed and cannot be re-run, and no
# remaining step names the paths the fold retired.
@test "the state-root window is marked completed and names no retired path" {
    runbook=hosts/server/runbook.md
    section=$(sed -n '/^### 1\.15 Migrate the state root/,/^## 2\. GitHub/p' "$runbook")
    assert grep -qF 'completed 2026-12-09' <<<"$section"
    assert grep -qF 'cannot be re-run' <<<"$section"
    refute grep -qF '/var/lib/state/apps' <<<"$section"
    refute grep -qF '/var/lib/immich/postgres' <<<"$section"
}
