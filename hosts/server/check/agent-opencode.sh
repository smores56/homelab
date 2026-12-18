# shellcheck shell=bash
# shellcheck disable=SC2016,SC2034,SC2154  # helpers and globals come from the entrypoint
# The phone app's OpenCode server (runbook §7.3). The server is a rootless
# Podman Quadlet under the agent's user manager, written by the dotfiles repo's
# install-agent-account.sh. The machine stays self-contained and does not ship
# that home-owned unit; this tree holds the account it runs as, the runtime
# image updater, the Serve route, and the absence of the retired direct unit,
# sandbox container, and OpenCode updater user units now declared by mise in
# the user domain.

retired_opencode_update=hosts/server/rootfs/usr/lib/systemd/user/opencode-update.service
retired_opencode_timer=hosts/server/rootfs/usr/lib/systemd/user/opencode-update.timer
image_update=hosts/server/rootfs/usr/lib/systemd/user/agent-image-update.service
image_timer=hosts/server/rootfs/usr/lib/systemd/user/agent-image-update.timer
opencode_serve=apps/materia/components/host-jobs/tailscale-serve.sh
opencode_runbook=hosts/server/runbook.md
agent_sysusers=hosts/server/rootfs/etc/sysusers.d/agent.conf
agent_tmpfiles=hosts/server/rootfs/etc/tmpfiles.d/homelab.conf
retired_service=hosts/server/rootfs/usr/lib/systemd/user/opencode.service
retired_image=apps/images/agent-opencode
retired_quadlet=hosts/server/units/quadlet/agent-opencode.container
retired_config=hosts/server/sysext/opencode/opencode.json
does_not_ship() { ! payload_ships "$sysext_manifest" "$1"; }

# --- the account the rootless server runs as ---------------------------------

check "the image gives the coding agent its own group" \
  grep -qx 'g agent 968' "$agent_sysusers"
check "the image creates the coding agent outside the owner's group" \
  grep -qx 'u agent 968:968 "Coding agent" /var/home/agent /usr/sbin/nologin' "$agent_sysusers"
check "the image creates the agent's private home" \
  grep -qx 'd /var/home/agent 0700 agent agent -' "$agent_tmpfiles"
check "the image lingers the agent" \
  grep -qx 'f /var/lib/systemd/linger/agent 0644 root root -' "$agent_tmpfiles"

# --- the updater -------------------------------------------------------------

check "the agent component installs the OpenCode update wrapper" \
  test -s apps/materia/components/agent/agent-opencode-update.sh
check "the agent component manifest lists the OpenCode update wrapper" \
  grep -qF 'agent-opencode-update.sh' apps/materia/components/agent/MANIFEST.toml
check "the extension ships no retired OpenCode update service" \
  does_not_ship '/usr/lib/systemd/user/opencode-update.service'
check "the extension ships no retired OpenCode update timer" \
  does_not_ship '/usr/lib/systemd/user/opencode-update.timer'
check "the image ships no retired OpenCode update service" \
  no_file_exists "$retired_opencode_update"
check "the image ships no retired OpenCode update timer" \
  no_file_exists "$retired_opencode_timer"
check "the image writes no wants link for the OpenCode update timer" \
  lacks 'timers.target.wants/opencode-update.timer' "$agent_tmpfiles"
check "the runtime image update runs podman auto-update" \
  grep -qx 'ExecStart=/usr/bin/podman auto-update' "$image_update"
check "the runtime image update timer is weekly" \
  grep -qx 'OnCalendar=Sun \*-\*-\* 05:00:00' "$image_timer"
check "the runtime image update pins the agent" \
  grep -qx 'ConditionUser=agent' "$image_timer"

# --- the payload and its enablement ------------------------------------------

missing=
for unit in agent-image-update.service agent-image-update.timer; do
  payload_ships "$sysext_manifest" "/usr/lib/systemd/user/$unit" || missing+="$unit "
done
if [[ -z $missing ]]; then
  ok "the extension ships the agent runtime image update units"
else
  bad "the extension ships the agent runtime image update units" "missing: $missing"
fi
check "the image enables the runtime image update timer" \
  grep -qxF 'L /etc/systemd/user/timers.target.wants/agent-image-update.timer - - - - /usr/lib/systemd/user/agent-image-update.timer' "$agent_tmpfiles"

# --- the retired direct server ----------------------------------------------

check "the retired direct OpenCode server unit is absent" \
  no_file_exists "$retired_service"
check "the extension ships no retired direct OpenCode server unit" \
  does_not_ship '/usr/lib/systemd/user/opencode.service'
check "the image writes no wants link for the retired server" \
  lacks 'default.target.wants/opencode.service' "$agent_tmpfiles"

# --- the Serve route ---------------------------------------------------------

check "svc:agent points once at the host service" \
  test "$(grep -cF -- '--service=svc:agent --https=443 http://127.0.0.1:49374' "$opencode_serve")" -eq 1
check "no Serve route points at the retired container port" \
  lacks '127.0.0.1:49375' "$opencode_serve"
check "the Serve prune list names svc:agent" \
  grep -qE '^declared_services=\(.*[[:space:]]svc:agent[[:space:]]' "$opencode_serve"
check "the Serve script no longer advertises svc:opencode" \
  lacks 'svc:opencode' "$opencode_serve"

# --- the retired sandbox container ------------------------------------------

check "the retired agent-opencode image is absent" \
  no_file_exists "$retired_image/Containerfile"
check "the retired agent-opencode Quadlet is absent" \
  no_file_exists "$retired_quadlet"
check "the retired agent-opencode config is absent" \
  no_file_exists "$retired_config"
check "the extension ships no retired agent-opencode container" \
  does_not_ship '/usr/share/containers/systemd/agent-opencode.container'
check "the extension ships no retired agent-opencode config" \
  does_not_ship '/usr/share/homelab/agent/opencode/opencode.json'
check "the publish plan does not build agent-opencode" \
  lacks 'agent-opencode' infra/scripts/publish-plan.sh
check "the image ownership table does not declare agent-opencode" \
  lacks 'agent-opencode' infra/scripts/check/app-images.sh
check "the Quadlet image table does not carry agent-opencode" \
  lacks 'agent-opencode' infra/scripts/quadlet-images.sh
check "the publish workflow does not watch agent-opencode" \
  lacks 'apps/images/agent-opencode' .github/workflows/publish-images.yml
check "the config seed no longer creates the container volume" \
  lacks 'opencode/opt/opencode' hosts/server/scripts/agent-config-seed.sh
check "the config Quadlet no longer orders the container" \
  lacks 'agent-opencode' apps/materia/components/agent/agent-config.container

# --- the runbook -------------------------------------------------------------

check "the runbook names the rootless agent-coding Quadlet" \
  has 'agent-coding.container' "$opencode_runbook"
check "the runbook names the pasta network" \
  has '`pasta` network namespace' "$opencode_runbook"
check "the runbook shares only the agent home and Documents" \
  has 'The only mounts are the agent home and `~/Documents`.' "$opencode_runbook"
check "the runbook stops the container before changing its config" \
  has 'systemctl --user stop agent-coding.service' "$opencode_runbook"
check "the runbook proves the container unit" \
  has 'systemctl --user is-active agent-coding.service' "$opencode_runbook"
check "the runbook warns that the server is the agent's full environment" \
  has "The server is the agent's full tool environment, not a sandbox." "$opencode_runbook"
check "the runbook does not call the owner's repos shared" \
  lacks 'shared `~/Repos`' "$opencode_runbook"
check "the runbook records the old bridge retirement" \
  has 'The old `agent-opencode` container is still retired' "$opencode_runbook"
check "the runbook names the mise-declared OpenCode update timer" \
  has 'dev.mise.opencode-update-timer.timer' "$opencode_runbook"
check "the runbook runs the boundary proof" \
  has 'sudo infra/scripts/check-agent-boundary.sh' "$opencode_runbook"
