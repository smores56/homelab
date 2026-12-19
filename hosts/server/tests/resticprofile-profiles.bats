#!/usr/bin/env bats
# bats file_tags=materia
# The component resticprofile planes: every service's independent ssd, hdd and
# r2 profiles, the ZFS snapshot hook each backup oneshot brackets around its
# container run, the per-component backup timer template instances, and the
# absence of the retired host drivers, run lifecycle and freshness verifier.
#
#   bats hosts/server/tests/resticprofile-profiles.bats
load ../../../tests/helpers

# shellcheck source=/dev/null
source "$repo_root/infra/scripts/quadlet-images.sh"
resticprofile_version=$(sed -n 's/^RESTICPROFILE_VERSION=//p' "$repo_root/units/platform/state/pins.env")
resticprofile_image=$(app_image_ref resticprofile)

materia=$repo_root/apps/materia
layout=hosts/server/scripts/storage-layout.sh
restic_password=/run/homelab/secrets/restic-password.yaml
r2_env=/run/homelab/secrets/r2-credentials.yaml
targets=(ssd hdd r2)

layout_fn() { # function [args...]
    bash -c 'set -euo pipefail; source "$1"; shift; "$@"' _ "$layout" "$@"
}

layout_array() { # array name
    bash -c 'set -euo pipefail; source "$1"; declare -n a="$2"; printf "%s\n" "${a[@]}"' \
        _ "$layout" "$1"
}

service_paths() { # service
    layout_fn service_paths_for "$1"
}

service_hook() { # service
    layout_fn service_hook_for "$1"
}

repository_for() { # target
    case $1 in
        ssd) printf '/var/lib/restic/ssd/restic' ;;
        hdd) printf '/var/lib/restic/hdd/restic' ;;
        r2) printf 's3:https://385f7d47e2e8438fbda5d6f76d760434.r2.cloudflarestorage.com/homelab-restic/smortress' ;;
        *) return 1 ;;
    esac
}

profile_config_for() { # service -> path to the component's profiles.toml
    local service=$1 target file dir='' files
    for target in "${targets[@]}"; do
        mapfile -t files < <(grep -l -x -F "[profiles.$service-$target]" \
            "$materia"/components/*/profiles.toml 2>/dev/null || true)
        ((${#files[@]} == 1)) || return 1
        if [[ -n $dir && ${files[0]%/*} != "$dir" ]]; then
            return 1
        fi
        dir=${files[0]%/*}
        file=${files[0]}
    done
    [[ -n $file ]] || return 1
    printf '%s\n' "$file"
}

component_for_service() { # service
    local config
    config=$(profile_config_for "$1") || return 1
    basename "${config%/*}"
}

output_line() { # pattern -> matching lines from $output
    printf '%s\n' "$output" | grep -F -- "$1" || true
}

expect_output() { # text label needle
    local text=$1 label=$2 needle=$3
    if ! grep -qF -- "$needle" <<<"$text"; then
        fail "$label: missing [$needle]"
    fi
}

expect_output_re() { # text label regex
    local text=$1 label=$2 re=$3
    if ! grep -qE -- "$re" <<<"$text"; then
        fail "$label: does not match /$re/"
    fi
}

refute_output() { # text label needle
    local text=$1 label=$2 needle=$3
    if grep -qF -- "$needle" <<<"$text"; then
        fail "$label: unexpected [$needle]"
    fi
}

@test "every layout service has exactly one ssd, hdd and r2 profile" {
    command -v resticprofile >/dev/null 2>&1 ||
        skip "resticprofile is not on PATH (CI installs it)"
    local expected actual service target config
    expected=$(for service in $(layout_array services); do
        for target in "${targets[@]}"; do
            printf '%s-%s\n' "$service" "$target"
        done
    done | sort)
    actual=''
    for config in "$materia"/components/*/profiles.toml; do
        actual+=$'\n'$(resticprofile --config "$config" profiles |
            sed -nE 's/^  ([a-z0-9-]+):.*/\1/p')
    done
    actual=$(printf '%s\n' "$actual" | sed '/^$/d' | sort)
    assert_equal "$actual" "$expected"

    # Each service's three profiles live in one component and point at the
    # three repositories independently; no service has a copy section.
    for service in $(layout_array services); do
        config=$(profile_config_for "$service") ||
            fail "$service does not have ssd, hdd and r2 profiles in one component"
        expect_output "$(cat "$config")" "$config" "[profiles.$service-ssd]"
        expect_output "$(cat "$config")" "$config" "[profiles.$service-hdd]"
        expect_output "$(cat "$config")" "$config" "[profiles.$service-r2]"
        refute_output "$(cat "$config")" "$config" ".copy]"
    done
}

@test "all seven component profile files share v2 target mixins and 33 profiles" {
    run python3 - "$materia" <<'PY'
import sys
import tomllib
from pathlib import Path

root = Path(sys.argv[1]) / "components"
targets = ("ssd", "hdd", "r2")
expected = {
    "agent": {
        "feeds": ["/raw/email", "/raw/calendar", "/state/agent/feeds"],
        "agent-media": ["/state/agent/media"],
        "agent-local": ["/state/agent/local"],
    },
    "beszel": {"beszel": ["/state/beszel"]},
    "host-jobs": {
        "wallpapers": ["/raw/wallpapers"],
        "github": ["/raw/github"],
        "home": ["/state/home"],
    },
    "immich": {"photos": ["/raw/photos", "/state/immich"]},
    "navidrome": {"music": ["/raw/music", "/state/navidrome"]},
    "opdshelf": {"books": ["/raw/books", "/state/opdshelf"]},
    "syncthing": {"files": ["/raw/files", "/state/syncthing"]},
}
repositories = {
    "ssd": "/var/lib/restic/ssd/restic",
    "hdd": "/var/lib/restic/hdd/restic",
    "r2": "s3:https://385f7d47e2e8438fbda5d6f76d760434.r2.cloudflarestorage.com/homelab-restic/smortress",
}


def has_copy(value):
    if isinstance(value, dict):
        return "copy" in value or any(has_copy(v) for v in value.values())
    if isinstance(value, list):
        return any(has_copy(v) for v in value)
    return False


files = sorted(root.glob("*/profiles.toml"))
assert [path.parent.name for path in files] == sorted(expected), files
mixins_by_component = {}
total = 0
for path in files:
    component = path.parent.name
    data = tomllib.loads(path.read_text())
    assert data.get("version") == "2", f"{path}: missing version = \"2\""
    assert set(data) == {"version", "mixins", "profiles"}, f"{path}: unexpected keys {sorted(data)}"
    assert not has_copy(data), f"{path}: contains a copy section"
    mixins = data["mixins"]
    assert set(mixins) == set(targets), f"{path}: mixins {sorted(mixins)}"
    for target in targets:
        assert mixins[target]["repository"] == repositories[target], (path, target)
        assert ("env-file" in mixins[target]) == (target == "r2"), (path, target)
    mixins_by_component[component] = mixins

    profiles = data["profiles"]
    want = {}
    for service, sources in expected[component].items():
        for target in targets:
            want[f"{service}-{target}"] = (target, service, sources)
    assert set(profiles) == set(want), f"{path}: profiles {sorted(profiles)}"
    for name, (target, service, sources) in want.items():
        profile = profiles[name]
        assert set(profile) == {"use", "backup"}, (path, name, sorted(profile))
        assert profile["use"] == [{"name": target, "UNIT": service}], (path, name, profile["use"])
        assert profile["backup"] == {"source": sources}, (path, name, profile["backup"])
        total += 1

assert total == 33, total
first = next(iter(mixins_by_component.values()))
for component, mixins in mixins_by_component.items():
    assert mixins == first, f"{component}: target mixins differ from the other components"
PY
    assert_success
}

@test "the backup runner image is held to the CI-tested resticprofile pin" {
    assert_equal "$resticprofile_image" \
        "docker.io/creativeprojects/resticprofile:$resticprofile_version"
    [[ $resticprofile_version =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] ||
        fail "resticprofile version is not a release tag: $resticprofile_version"
    assert_equal "$(grep -l -F "$resticprofile_image" \
        "$materia"/components/*/*-backup-*.service | wc -l)" 33
    refute_output "$(cat "$materia"/components/*/*-backup-*.service)" \
        "backup services" "docker.io/creativeprojects/resticprofile:latest"
}

@test "every profile passes resticprofile show with composed retention and check" {
    command -v resticprofile >/dev/null 2>&1 ||
        skip "resticprofile is not on PATH (CI installs it)"
    local service target config profile paths path repo hook
    for service in $(layout_array services); do
        config=$(profile_config_for "$service") ||
            fail "$service has no single component profile file"
        paths=$(service_paths "$service")
        for target in "${targets[@]}"; do
            profile="$service-$target"
            repo=$(repository_for "$target")
            run resticprofile --config "$config" --name "$profile" show
            if [[ $status -ne 0 ]]; then
                fail "$profile show failed: $output"
            fi
            expect_output "$output" "$profile show" "profile $profile:"
            expect_output "$output" "$profile show" "repository:"
            expect_output "$output" "$profile show" "$repo"
            expect_output "$output" "$profile show" "password-file:"
            expect_output "$output" "$profile show" "$restic_password"
            expect_output "$output" "$profile show" "cache-dir:"
            expect_output "$output" "$profile show" "/var/cache/restic"
            expect_output_re "$output" "$profile show" '^[[:space:]]+initialize:[[:space:]]+true$'
            expect_output "$output" "$profile show" "host:"
            expect_output "$output" "$profile show" "smortress"
            expect_output_re "$output" "$profile show" '^[[:space:]]+one-file-system:[[:space:]]+true$'
            expect_output_re "$output" "$profile show" '^[[:space:]]+check-after:[[:space:]]+true$'
            expect_output_re "$output" "$profile show" '^[[:space:]]+after-backup:[[:space:]]+true$'
            expect_output_re "$output" "$profile show" '^[[:space:]]+prune:[[:space:]]+true$'
            expect_output_re "$output" "$profile show" '^[[:space:]]+keep-daily:[[:space:]]+14$'
            expect_output_re "$output" "$profile show" '^[[:space:]]+keep-weekly:[[:space:]]+8$'
            expect_output_re "$output" "$profile show" '^[[:space:]]+keep-monthly:[[:space:]]+12$'
            expect_output "$output" "$profile show" "unit:$service"
            expect_output "$output" "$profile show" "verified"
            expect_output "$output" "$profile show" "host:smortress"
            expect_output "$output" "$profile show" "unit:$service,verified"
            expect_output_re "$output" "$profile show" '^[[:space:]]+read-data-subset:[[:space:]]+1/30$'
            while IFS= read -r path; do
                expect_output "$output" "$profile show" "$path"
            done <<<"$paths"
            if [[ $target == r2 ]]; then
                expect_output "$output" "$profile show" "env-file:"
                expect_output "$output" "$profile show" "$r2_env"
            else
                refute_output "$output" "$profile show" "env-file:"
            fi
        done
    done
}

@test "every profile global dry-run plans init, backup, prune and a rotating check on its own repository" {
    command -v resticprofile >/dev/null 2>&1 && command -v restic >/dev/null 2>&1 ||
        skip "resticprofile or restic is not on PATH (CI installs them)"
    local service target config profile paths path repo hook
    local init_line backup_line forget_line check_line
    for service in $(layout_array services); do
        config=$(profile_config_for "$service") ||
            fail "$service has no single component profile file"
        paths=$(service_paths "$service")
        for target in "${targets[@]}"; do
            profile="$service-$target"
            repo=$(repository_for "$target")
            run resticprofile --dry-run --config "$config" --name "$profile" backup
            if [[ $status -ne 0 ]]; then
                fail "$profile dry-run failed: $output"
            fi

            init_line=$(output_line 'restic init')
            backup_line=$(output_line 'restic backup')
            forget_line=$(output_line 'restic forget')
            check_line=$(output_line 'restic check')
            [[ -n $init_line && -n $backup_line && -n $forget_line && -n $check_line ]] ||
                fail "$profile dry-run did not emit init, backup, forget and check: $output"

            expect_output "$init_line" "$profile init" "--repo=$repo"
            expect_output "$init_line" "$profile init" "--password-file=$restic_password"
            expect_output "$backup_line" "$profile backup" "--repo=$repo"
            expect_output "$backup_line" "$profile backup" "--host=smortress"
            expect_output "$backup_line" "$profile backup" "--one-file-system"
            expect_output "$backup_line" "$profile backup" "--tag=unit:$service"
            expect_output "$backup_line" "$profile backup" "--tag=verified"
            expect_output "$backup_line" "$profile backup" "--tag=host:smortress"
            while IFS= read -r path; do
                expect_output "$backup_line" "$profile backup" " $path"
            done <<<"$paths"

            expect_output "$forget_line" "$profile forget" "--repo=$repo"
            expect_output "$forget_line" "$profile forget" "--host=smortress"
            expect_output "$forget_line" "$profile forget" "--keep-daily=14"
            expect_output "$forget_line" "$profile forget" "--keep-weekly=8"
            expect_output "$forget_line" "$profile forget" "--keep-monthly=12"
            expect_output "$forget_line" "$profile forget" "--prune"
            expect_output "$forget_line" "$profile forget" "--tag=unit:$service,verified"
            refute_output "$forget_line" "$profile forget" "--path"
            refute_output "$forget_line" "$profile forget" "--keep-last"
            refute_output "$forget_line" "$profile forget" "--keep-within"

            expect_output "$check_line" "$profile check" "--repo=$repo"
            expect_output "$check_line" "$profile check" "--read-data-subset=1/30"
            refute_output "$output" "$profile dry-run" "restic copy"
        done
    done
}

@test "each backup service brackets its container with a ZFS snapshot hook" {
    local service target component profile snap root repo mount_required
    local config service_unit timer_unit manifest joined roots requires path subdir
    local hook hook_line snapshot_line first_snapshot
    for service in $(layout_array services); do
        component=$(component_for_service "$service") ||
            fail "$service has no owning component"
        config="$materia/components/$component/profiles.toml"
        paths=$(service_paths "$service")
        hook=$(service_hook "$service")
        roots=()
        while IFS= read -r path; do
            [[ $path == /raw/* ]] && roots+=("tank/raw")
            [[ $path == /state/* ]] && roots+=("tank/state")
        done <<<"$paths"
        if ((${#roots[@]})); then
            mapfile -t roots < <(printf '%s\n' "${roots[@]}" | sort -u)
        fi
        for target in "${targets[@]}"; do
            profile="$service-$target"
            snap="resticprofile-$profile"
            service_unit="$materia/components/$component/$service-backup-$target.service"
            timer_unit="$materia/components/$component/$component-backup@.timer"
            manifest="$materia/components/$component/MANIFEST.toml"
            [[ -f $service_unit ]] || fail "missing $service_unit"
            [[ -f $timer_unit ]] || fail "missing $timer_unit"
            [[ ! -e "$materia/components/$component/$service-backup-$target.timer" ]] ||
                fail "old concrete timer $materia/components/$component/$service-backup-$target.timer remains"

            # The hook runs before the snapshot; the snapshot and its cleanup
            # bracket the resticprofile container.
            if [[ -n $hook ]]; then
                hook_line=$(grep -n -xF "ExecStartPre=/usr/bin/env $hook" "$service_unit" | cut -d: -f1)
                [[ -n $hook_line ]] || fail "$profile service missing hook $hook"
            fi
            for root in "${roots[@]}"; do
                expect_output "$(cat "$service_unit")" "$profile service" \
                    "ExecStartPre=-/usr/sbin/zfs destroy $root@$snap"
                expect_output "$(cat "$service_unit")" "$profile service" \
                    "ExecStartPre=/usr/sbin/zfs snapshot $root@$snap"
                expect_output "$(cat "$service_unit")" "$profile service" \
                    "ExecStopPost=-/usr/sbin/zfs destroy $root@$snap"
            done
            if [[ -n $hook ]]; then
                snapshot_line=$(grep -n -F 'ExecStartPre=/usr/sbin/zfs snapshot' "$service_unit" | head -n1 | cut -d: -f1)
                [[ -n $snapshot_line && $hook_line -lt $snapshot_line ]] ||
                    fail "$profile hook does not precede its snapshot"
            fi

            expect_output "$(cat "$service_unit")" "$profile service" "Type=oneshot"
            expect_output "$(cat "$service_unit")" "$profile service" "User=root"
            expect_output "$(cat "$service_unit")" "$profile service" "CacheDirectory=restic"
            expect_output "$(cat "$service_unit")" "$profile service" "UMask=0077"
            expect_output "$(cat "$service_unit")" "$profile service" "TimeoutStartSec=50400"
            expect_output "$(cat "$service_unit")" "$profile service" "KillSignal=SIGTERM"
            expect_output "$(cat "$service_unit")" "$profile service" "TimeoutStopSec=120"
            expect_output "$(cat "$service_unit")" "$profile service" \
                "ConditionPathExists=/var/lib/materia/components/$component/profiles.toml"
            expect_output "$(cat "$service_unit")" "$profile service" \
                "OnFailure=deploy-page@%n.service"

            requires=$(sed -n 's/^Requires=//p' "$service_unit")
            [[ -n $requires ]] || fail "$profile service has no Requires line"
            while IFS= read -r path; do
                local instance
                if [[ $path == /raw/* ]]; then
                    instance="zfs-ready@raw-${path#/raw/}.service"
                    instance="zfs-ready@raw-$(printf '%s' "${path#/raw/}" | cut -d/ -f1).service"
                else
                    instance="zfs-ready@state.service"
                fi
                expect_output "$requires" "$profile Requires" "$instance"
            done <<<"$paths"
            expect_output "$requires" "$profile Requires" "sops-decrypt.service"
            expect_output "$(cat "$service_unit")" "$profile service" \
                "After=network-online.target $requires"
            if [[ $target == r2 ]]; then
                refute_output "$requires" "$profile Requires" "var-lib-restic"
                expect_output "$(cat "$service_unit")" "$profile service" "Wants=network-online.target"
            else
                expect_output "$requires" "$profile Requires" "var-lib-restic-$target.mount"
            fi
            if [[ $service == photos ]]; then
                expect_output "$requires" "$profile Requires" "immich-postgres.service"
            fi

            joined=$(sed -e :a -e '/\\$/N; s/\\\n/ /; ta' "$service_unit" |
                grep '^ExecStart=/usr/bin/env podman run')
            [[ -n $joined ]] || fail "$profile service has no podman ExecStart"
            expect_output "$joined" "$profile podman" "--rm --pull=always"
            expect_output "$joined" "$profile podman" "--name resticprofile-$profile"
            expect_output "$joined" "$profile podman" "--read-only"
            expect_output "$joined" "$profile podman" "--cap-drop=all"
            expect_output "$joined" "$profile podman" "--cap-add=DAC_OVERRIDE"
            expect_output "$joined" "$profile podman" "--security-opt label=disable"
            expect_output "$joined" "$profile podman" "--security-opt no-new-privileges"
            expect_output "$joined" "$profile podman" "--tmpfs /tmp:rw,size=1g"
            refute_output "$joined" "$profile podman" "--privileged"
            refute_output "$joined" "$profile podman" "SYS_ADMIN"
            refute_output "$joined" "$profile podman" "/dev/zfs"
            expect_output "$joined" "$profile podman" \
                "--volume $restic_password:$restic_password:ro"
            expect_output "$joined" "$profile podman" \
                "--volume /var/lib/materia/components/$component/profiles.toml:/etc/resticprofile/profiles.toml:ro"
            expect_output "$joined" "$profile podman" \
                "--volume /var/cache/restic:/var/cache/restic:rw"
            expect_output "$joined" "$profile podman" "$resticprofile_image"
            expect_output "$joined" "$profile podman" \
                "--lock-wait 4h --config /etc/resticprofile/profiles.toml --name $profile backup"
            while IFS= read -r path; do
                if [[ $path == /raw/* ]]; then
                    subdir=${path#/raw/}
                    expect_output "$joined" "$profile podman" \
                        "--volume /var/srv/.zfs/snapshot/$snap/$subdir:$path:ro"
                else
                    subdir=${path#/state/}
                    expect_output "$joined" "$profile podman" \
                        "--volume /var/lib/state/.zfs/snapshot/$snap/$subdir:$path:ro"
                fi
            done <<<"$paths"
            if [[ $target == r2 ]]; then
                expect_output "$joined" "$profile podman" "--network host"
                expect_output "$joined" "$profile podman" \
                    "--volume $r2_env:$r2_env:ro"
                expect_output "$joined" "$profile podman" \
                    "--volume /run/systemd/resolve/resolv.conf:/etc/resolv.conf:ro"
                refute_output "$joined" "$profile podman" "/var/lib/restic"
            else
                expect_output "$joined" "$profile podman" "--network none"
                expect_output "$joined" "$profile podman" \
                    "--volume /var/lib/restic/$target:/var/lib/restic/$target:rw"
                refute_output "$joined" "$profile podman" "$r2_env"
            fi

            expect_output "$(cat "$timer_unit")" "$profile timer" "OnCalendar=daily"
            expect_output "$(cat "$timer_unit")" "$profile timer" "Persistent=true"
            expect_output "$(cat "$timer_unit")" "$profile timer" "RandomizedDelaySec=900"
            expect_output "$(cat "$timer_unit")" "$profile timer" "Unit=%i.service"
            expect_output "$(cat "$timer_unit")" "$profile timer" "WantedBy=timers.target"

            local service_block timer_block timer_instance
            timer_instance="$component-backup@$service-backup-$target.timer"
            service_block=$(awk -v name="$service-backup-$target.service" \
                'BEGIN { RS = "\n\n" } index($0, "Service = \"" name "\"") { print }' "$manifest")
            timer_block=$(awk -v name="$timer_instance" \
                'BEGIN { RS = "\n\n" } index($0, "Service = \"" name "\"") { print }' "$manifest")
            expect_output "$service_block" "$profile manifest" 'Type = "unit"'
            expect_output "$service_block" "$profile manifest" 'State = "lazy"'
            expect_output "$service_block" "$profile manifest" 'Disabled = true'
            expect_output "$service_block" "$profile manifest" 'Oneshot = true'
            expect_output "$service_block" "$profile manifest" \
                "RestartedBy = [\"$service-backup-$target.service\", \"profiles.toml\"]"
            expect_output "$timer_block" "$profile manifest" 'Type = "unit"'
            expect_output "$timer_block" "$profile manifest" \
                "RestartedBy = [\"$component-backup@.timer\"]"
            refute_output "$timer_block" "$profile manifest" 'Disabled = true'
            refute_output "$timer_block" "$profile manifest" 'State ='
            refute_output "$timer_block" "$profile manifest" 'Oneshot = true'
            refute_output "$timer_block" "$profile manifest" 'Timeout ='
            refute_output "$(cat "$manifest")" "$profile manifest" \
                "Service = \"$service-backup-$target.timer\""
            refute_output "$(cat "$manifest")" "$profile manifest" \
                "Service = \"$component-backup@.timer\""
        done
    done
}

@test "the three repositories are independent jobs and the retired plane is absent" {
    local config target repo count configs=0
    for config in "$materia"/components/*/profiles.toml; do
        configs=$((configs + 1))
        refute_output "$(cat "$config")" "$config" ".copy]"
        refute_output "$(cat "$config")" "$config" "copy ="
    done
    for target in "${targets[@]}"; do
        repo=$(repository_for "$target")
        count=$(grep -h -xF "repository = \"$repo\"" "$materia"/components/*/profiles.toml | wc -l)
        assert_equal "$count" "$configs"
    done

    # No old host driver, lifecycle unit, verifier, drill or documentation page
    # remains, and no artifact still points at one.
    local legacy retired_doc=backup-runs.md
    refute [ -e "$repo_root/docs/$retired_doc" ]
    for legacy in \
        hosts/server/scripts/restic-backup.sh \
        hosts/server/scripts/restic-plane-common.sh \
        hosts/server/scripts/restic-verify.sh \
        hosts/server/scripts/restic-init.sh \
        hosts/server/scripts/restic-restore-drill.sh \
        hosts/server/scripts/restic-feeds-drill.sh \
        hosts/server/scripts/run-lifecycle.sh \
        hosts/server/units/systemd/restic-backup@.service \
        hosts/server/units/systemd/restic-backup-ssd.timer \
        hosts/server/units/systemd/restic-backup-hdd.timer \
        hosts/server/units/systemd/restic-backup-r2.timer \
        hosts/server/units/systemd/restic-verify.service \
        hosts/server/units/systemd/restic-verify.timer \
        hosts/server/units/systemd/restic-init.service \
        hosts/server/units/systemd/run-lifecycle@.service; do
        refute [ -e "$repo_root/$legacy" ]
    done
    if grep -rqE 'run-lifecycle|restic-verify|restic-restore-drill|restic-feeds-drill|restic-backup@|restic-init\.|restic-plane-common' \
        "$materia" hosts/server/scripts hosts/server/units \
        hosts/server/rootfs/etc/tmpfiles.d/homelab.conf 2>/dev/null; then
        fail "a retired restic plane reference survives in the machine tree"
    fi
    refute_output "$(cat "$repo_root/units/platform/state/notify/checks.tsv")" "notify checks" "smortress-restic"
}
