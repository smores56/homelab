#!/usr/bin/env bats
# The live proof is root-run on each host; the suite holds its refusal and the
# checks that must be present, so a deleted leg fails the gate before the human
# runs it.
load helpers

setup() {
    script=$dotfiles_root/scripts/check-agent-boundary.sh
}

@test "the proof refuses to run without root" {
    [ "$(id -u)" -ne 0 ] || skip "the test would run the live proof"
    run sh "$script"
    assert_failure
    assert_output --partial 'run as root'
}

@test "the proof covers the private account and the one shared tree" {
    run grep -qF 'agent has no supplementary groups' "$script"
    assert_success
    run grep -qF 'the agent user manager runs in the agent group' "$script"
    assert_success
    run grep -qF "the owner's home grants the agent traverse only" "$script"
    assert_success
    run grep -qF "the agent's home grants the owner read only" "$script"
    assert_success
    run grep -qF 'the agent reads and writes ~/Documents' "$script"
    assert_success
    run grep -qF 'the agent cannot write ~/Repos' "$script"
    assert_success
    run grep -qF 'the agent cannot read ~/Repos' "$script"
    assert_success
    run grep -qF 'the owner edits a file the agent created' "$script"
    assert_success
    run grep -qF 'the agent cannot read ~/Sync' "$script"
    assert_success
    run grep -qF 'the owner reads the agent home' "$script"
    assert_success
    run grep -qF 'the owner cannot write the agent home' "$script"
    assert_success
}

@test "the proof covers the owner-owned data plane" {
    run grep -qF 'the data plane belongs to smores' "$script"
    assert_success
    run grep -qF 'the agent cannot read the file plane' "$script"
    assert_success
    run grep -qF 'the file plane names no agent ACL' "$script"
    assert_success
}

@test "the proof covers the assistant as its own principal" {
    run grep -qF 'the assistant is its own user' "$script"
    assert_success
    run grep -qF "the assistant's home is private to its group" "$script"
    assert_success
    run grep -qF "the assistant's home belongs to the owner group" "$script"
    assert_success
    run grep -qF 'the assistant owns its state' "$script"
    assert_success
    run grep -qF 'the agent cannot read the assistant' "$script"
    assert_success
    run grep -qF 'the assistant cannot read the owner' "$script"
    assert_success
    run grep -qF 'the assistant writes the todo list' "$script"
    assert_success
}

@test "the proof covers the coding container netns and mounts" {
    # The container is in the agent's rootless store; root's podman cannot see
    # it, so the proof must inspect through the agent's runtime. The server
    # search is scoped to agent so the assistant's own opencode is not counted.
    run grep -qF 'pgrep -u agent -f' "$script"
    assert_success
    run grep -qF 'pgrep -u smores -f' "$script"
    assert_success
    run grep -qF 'coding_pid=$(agent_podman inspect' "$script"
    assert_success
    run grep -qF 'the coding container mounts only the agent home and Documents' "$script"
    assert_success
    run grep -qF 'the coding Quadlet is root-owned and not a symlink' "$script"
    assert_success
    run grep -qF 'the agent user unit directory is root-owned' "$script"
    assert_success
    run grep -qF 'the agent unit path' "$script"
    assert_success
    run grep -qF 'the coding container runs as the image' "$script"
    assert_success
    run grep -qF 'the coding container writes ~/Documents through keep-id' "$script"
    assert_success
    run grep -qF 'the container-written file belongs to the host agent' "$script"
    assert_success
    run grep -qF 'the coding container cannot see the owner ~/Repos' "$script"
    assert_success
    run grep -qF 'coding_mounts=$(agent_podman inspect' "$script"
    assert_success
    run grep -qF 'runuser -u agent -- env -C "$agent_home"' "$script"
    assert_success
    run grep -qF 'the coding server is in the agent-coding container' "$script"
    assert_success
    run grep -qF 'the coding server has a netns of its own' "$script"
    assert_success
    run grep -qF 'the coding container does not mount /srv' "$script"
    assert_success
    run grep -qF 'the coding container does not mount the owner ~/Repos' "$script"
    assert_success
    run grep -qF 'the coding container mounts ~/Documents' "$script"
    assert_success
}

@test "the proof covers local-first" {
    run grep -qF 'the CLI defaults to the local endpoint' "$script"
    assert_success
    run grep -qF 'the CLI remote is an explicit opt-in' "$script"
    assert_success
    # OpenCode Dev is a desktop-linux client; the proof must not require it on
    # the server host.
    run grep -qF 'if [ "$host" = smorespro ]; then' "$script"
    assert_success
    run grep -qF 'OpenCode Dev selects the local endpoint' "$script"
    assert_success
}

@test "the proof covers the assistant's config and egress" {
    run grep -qF 'the assistant config is 444' "$script"
    assert_success
    run grep -qF 'the proxy refuses a /srv query' "$script"
    assert_success
    run grep -qF 'the proxy logs the refusal' "$script"
    assert_success
    run grep -qF 'Mcp-Session-Id' "$script"
    assert_success
    run grep -qF '"method":"initialize"' "$script"
    assert_success
}

@test "the proof requires the retired unit masked to /dev/null" {
    # The installer masks the unit with `ln -sfn /dev/null`; a symlink to any
    # other target leaves it enabled, so `test -L` alone proves nothing.
    run grep -qF 'readlink "$agent_home/.config/systemd/user/opencode.service"' "$script"
    assert_success
    run grep -qF '= /dev/null' "$script"
    assert_success
}

@test "the proof never prints a secret" {
    run grep -qE 'cat .*assistant-password|cat .*service\.json' "$script"
    assert_failure
}
