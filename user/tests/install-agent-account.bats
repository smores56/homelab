#!/usr/bin/env bats
# The root-only account setup is a live one-shot; the suite holds its plan to
# the private account, the one shared tree, the rootless Quadlet, and the
# refusal without root. The root run itself is the task's human verification.
load helpers

setup() {
    script=$dotfiles_root/scripts/install-agent-account.sh
}

@test "the account setup names the private agent group, home, and binaries" {
    run grep -qF 'useradd --system --gid "$agent_group"' "$script"
    assert_success
    run grep -qF 'agent_group=agent' "$script"
    assert_success
    run grep -qF 'install -d -m 0700 -o agent -g "$agent_group" "$agent_home"' "$script"
    assert_success
    run grep -qF 'chmod 0700 "$agent_home"' "$script"
    assert_success
    run grep -qF '"$agent_bin/opencode"' "$script"
    assert_success
    run grep -qF '"$agent_local/mise"' "$script"
    assert_success
}

@test "the owner reads the agent home and the agent reads only ~/Documents" {
    run grep -qF 'setfacl -R -P -m "u:$owner:r-X" "$agent_home"' "$script"
    assert_success
    run grep -qF 'setfacl -R -P -d -m "u:$owner:r-X" "$agent_home"' "$script"
    assert_success
    run grep -qF 'chmod 0700 "$owner_home"' "$script"
    assert_success
    run grep -qF 'setfacl -m u:agent:--x "$owner_home"' "$script"
    assert_success
    run grep -qF 'setfacl -R -P -m "u:agent:rwX,m::rwx" "$owner_home/Documents"' "$script"
    assert_success
    run grep -qF 'setfacl -R -P -d -m "u:agent:rwX,u:$owner:rwX" "$owner_home/Documents"' "$script"
    assert_success
    run grep -qF 'chmod -R o-rwx "$owner_home/Repos"' "$script"
    assert_success
    # The owner's repos are not shared.
    run grep -qF 'u:agent:rwX" "$owner_home/Repos"' "$script"
    assert_failure
}

@test "the account setup refuses wheel and sudoers and keeps the agent unprivileged" {
    run grep -qF 'grep -qx wheel' "$script"
    assert_success
    run grep -qF 'cat /etc/sudoers /etc/sudoers.d/*' "$script"
    assert_success
    run grep -qF 'restorecon -RF "$agent_home"' "$script"
    assert_success
    run grep -qF 'usermod -G "" agent' "$script"
    assert_success
    run grep -qF 'pkill -u agent' "$script"
    assert_success
}

@test "the account setup gives the agent a subordinate range for rootless podman" {
    run grep -qF 'ensure_subid /etc/subuid subuid' "$script"
    assert_success
    run grep -qF 'ensure_subid /etc/subgid subgid' "$script"
    assert_success
    run grep -qF 'subid_free "$file" "$current_start"' "$script"
    assert_success
}

@test "the account setup writes a rootless Quadlet with a private netns" {
    run grep -qF 'Network=pasta' "$script"
    assert_success
    run grep -qF 'AutoUpdate=registry' "$script"
    assert_success
    run grep -qF 'UMask=0002' "$script"
    assert_success
    run grep -qF 'sigstoreSigned' "$script"
    assert_success
    run grep -qF 'policy.json' "$script"
    assert_success
    run grep -qF 'PublishPort=127.0.0.1:49374:49374' "$script"
    assert_success
    run grep -qF 'UserNS=keep-id:uid=1000,gid=1000' "$script"
    assert_success
    run grep -qF 'User=1000:1000' "$script"
    assert_success
    run grep -qF 'Entrypoint=$agent_bin/opencode' "$script"
    assert_success
    run grep -qF 'Exec=serve --service --hostname 0.0.0.0' "$script"
    assert_success
    run grep -qF 'Volume=$agent_home:$agent_home:rw' "$script"
    assert_success
    run grep -qF 'Volume=$owner_home/Documents:$owner_home/Documents:rw' "$script"
    assert_success
    # The owner's repos and the data plane are not mounts.
    run grep -qE '^Volume=.*(Repos|/srv|Sync)' "$script"
    assert_failure
}

@test "the account setup keeps the rootless store out of the home ACL" {
    run grep -qF 'podman system reset --force' "$script"
    assert_success
    run grep -qF 'setfacl -R -P -k "$agent_home/.local/share/containers"' "$script"
    assert_success
    run grep -qF 'setfacl -R -P -b "$agent_home/.local/share/containers"' "$script"
    assert_success
}

@test "the account setup replaces the old unit and starts the Quadlet" {
    run grep -qF 'ln -sfn /dev/null "$agent_home/.config/systemd/user/opencode.service"' "$script"
    assert_success
    run grep -qF 'systemctl --user --machine="agent@.host" start agent-coding.service' "$script"
    assert_success
    run grep -qF 'WantedBy=default.target' "$script"
    assert_success
    run grep -qF 'loginctl terminate-user agent' "$script"
    assert_success
    run grep -qF 'stop opencode.service' "$script"
    assert_success
    run grep -qF "pkill -u \"\$owner\" -f 'opencode(-cli)? serve( |$)'" "$script"
    assert_success
    run grep -qF 'enable agent-coding.service' "$script"
    assert_failure
    run grep -qF 'loginctl enable-linger agent' "$script"
    assert_success
    run grep -qF 'agent_service=$agent_config/service.json' "$script"
    assert_success
}

@test "the account setup keeps the container's bash shell and proves the image" {
    run grep -qF 'env["SHELL"] = "/bin/bash"' "$script"
    assert_success
    run grep -qF 'has no provider keys' "$script"
    assert_success
    run grep -qF 'case ${path##*/} in h?rmes)' "$script"
    assert_success
    run grep -qF 'podman run --rm --network=none' "$script"
    assert_success
    run grep -qF -- '--entrypoint "$agent_bin/opencode" "$agent_image" --version' "$script"
    assert_success
}

@test "the account setup installs agent-browser, its skill-data, and the CDP gateway" {
    run grep -qF 'agent-browser-linux-x64' "$script"
    assert_success
    run grep -qF 'skill-data' "$script"
    assert_success
    run grep -qF 'Environment=AGENT_BROWSER_CDP=http://10.88.0.1:9223' "$script"
    assert_success
    run grep -qF 'browser-cdp-proxy.socket' "$script"
    assert_success
    run grep -qF 'common/.config/opencode/AGENTS.md' "$script"
    assert_success
    run grep -qF 'common/.config/shell/opencode/bash' "$script"
    assert_success
}

@test "the account setup owns the agent's home and state parents" {
    run grep -qF 'chown -R -h agent:"$agent_group" "$agent_home"' "$script"
    assert_success
    run grep -qF 'rm -rf "$agent_home/.config/systemd"' "$script"
    assert_success
    run grep -qF 'install -d -m 0700 -o agent -g "$agent_group" "$agent_home/.config"' "$script"
    assert_success
    run grep -qF 'install -d -m 0755 -o root -g root "$agent_home/.config/systemd"' "$script"
    assert_success
    run grep -qF 'install -d -m 0755 -o agent -g "$agent_group" "$agent_home/.config/containers"' "$script"
    assert_success
    run grep -qF '"$agent_home/.local/share/systemd" "$agent_home/.local/share/systemd/user"' "$script"
    assert_success
}

@test "the account setup refuses to run without root" {
    [ "$(id -u)" -ne 0 ] || skip "the test would run the root setup"
    run sh "$script"
    assert_failure
    assert_output --partial 'run as root'
}

@test "the account setup prints the plan with --dry-run" {
    [ "$(id -u)" -ne 0 ] || skip "the test would run the root setup"
    command -v getent >/dev/null || skip "the agent account is Linux-only (no getent)"
    run env AGENT_HOST=smorespro AGENT_OWNER="$(id -un)" sh "$script" --dry-run
    assert_success
    assert_output --partial 'would: chmod 0700'
    assert_output --partial 'would: setfacl'
    assert_output --partial 'agent-coding.container'
    assert_output --partial 'would: mask opencode.service'
    assert_output --partial 'would: apply the agent mise config as agent'
}

@test "only smortress provisions the browser CDP gateway" {
    [ "$(id -u)" -ne 0 ] || skip "the test would run the root setup"
    command -v getent >/dev/null || skip "the agent account is Linux-only (no getent)"
    run env AGENT_HOST=smorespro AGENT_OWNER="$(id -un)" sh "$script" --dry-run
    assert_success
    refute_output --partial 'browser-cdp-proxy'
    run env AGENT_HOST=smortress AGENT_OWNER="$(id -un)" sh "$script" --dry-run
    assert_success
    assert_output --partial 'browser-cdp-proxy.socket'
    assert_output --partial 'browser-cdp-proxy.service'
    assert_output --partial 'start browser-cdp-proxy.socket'
}

@test "the account setup installs and applies the agent mise config" {
    run grep -qF 'global/mise.agent.toml' "$script"
    assert_success
    run grep -qF '"$agent_home/.config/mise/config.toml"' "$script"
    assert_success
    run grep -qF 'MISE_CONFIG_DIR="$agent_home/.config/mise"' "$script"
    assert_success
    run grep -qF -- '--only files,linux-systemd-units --yes' "$script"
    assert_success
    run grep -qF 'chown -R -h root:root "$agent_home/.config/systemd"' "$script"
    assert_success
}
