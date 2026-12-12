# shellcheck shell=bash
# shellcheck disable=SC2016,SC2034,SC2154  # helpers and globals come from the entrypoint
# The phone app's OpenCode server (runbook §7.3). It is not a container: the
# server is a machine-owned user unit that runs the operator-installed binary as
# the owner, from the owner's home. The binary is deliberately not a shipped
# artifact -- the operator installs it with OpenCode's curl installer, which is
# also the upgrade path -- so the tree holds the unit shape, the enablement and
# the Serve route, and the retired container/image/config are asserted absent.

opencode_unit=hosts/server/rootfs/usr/lib/systemd/user/opencode.service
opencode_update=hosts/server/rootfs/usr/lib/systemd/user/opencode-update.service
opencode_timer=hosts/server/rootfs/usr/lib/systemd/user/opencode-update.timer
opencode_serve=hosts/server/scripts/tailscale-serve.sh
opencode_runbook=hosts/server/runbook.md
agent_sysusers=hosts/server/rootfs/etc/sysusers.d/agent.conf
agent_tmpfiles=hosts/server/rootfs/etc/tmpfiles.d/homelab.conf
retired_image=images/agent-opencode
retired_quadlet=hosts/server/units/quadlet/agent-opencode.container
retired_config=hosts/server/sysext/opencode/opencode.json
does_not_ship() { ! payload_ships "$sysext_manifest" "$1"; }

# --- the host user units -----------------------------------------------------

check "the image creates the coding agent in the owner group" \
  grep -qx 'u agent smores "Coding agent" /var/home/agent /usr/sbin/nologin' "$agent_sysusers"
check "the OpenCode unit runs the agent's installed server" \
  grep -qx "ExecStart=/bin/sh -c 'exec %h/.opencode/bin/opencode serve --service'" "$opencode_unit"
check "the OpenCode unit pins the agent" \
  grep -qx 'ConditionUser=agent' "$opencode_unit"
check "the OpenCode unit gives the agent a shared write mask" \
  grep -qx 'UMask=0002' "$opencode_unit"
check "the image creates the agent's home" \
  grep -qx 'd /var/home/agent 0700 agent smores -' "$agent_tmpfiles"
check "the image lingers the agent" \
  grep -qx 'f /var/lib/systemd/linger/agent 0644 root root -' "$agent_tmpfiles"
check "the OpenCode unit skips a host that has not run the installer" \
  grep -qx 'ConditionPathExists=%h/.opencode/bin/opencode' "$opencode_unit"
check "the OpenCode unit resolves the agent's tools through the shims" \
  grep -q '%h/.local/share/mise/shims' "$opencode_unit"
check "the OpenCode unit keeps a dead server restarting" \
  grep -qx 'Restart=always' "$opencode_unit"
check "the OpenCode unit cannot gain privilege through a setuid binary" \
  grep -qx 'NoNewPrivileges=yes' "$opencode_unit"
check "the OpenCode unit refuses setuid and setgid files" \
  grep -qx 'RestrictSUIDSGID=yes' "$opencode_unit"
check "the OpenCode unit holds no forwarded ssh agent" \
  grep -qx 'UnsetEnvironment=SSH_AUTH_SOCK' "$opencode_unit"
check "the OpenCode unit hides forwarded agent paths that exist at start" \
  grep -qx 'InaccessiblePaths=-%h/.ssh/agent -%t/agent-forwarded' "$opencode_unit"
check "the OpenCode update service is the installer's own upgrade" \
  grep -qx "ExecStart=-/bin/sh -c 'exec %h/.opencode/bin/opencode upgrade --method curl'" "$opencode_update"
check "the OpenCode update service pins the agent" \
  grep -qx 'ConditionUser=agent' "$opencode_update"
check "the OpenCode update timer fires weekly" \
  grep -qx 'OnCalendar=Sun \*-\*-\* 04:00:00' "$opencode_timer"
check "the OpenCode update timer pins the agent" \
  grep -qx 'ConditionUser=agent' "$opencode_timer"

# --- the payload and its enablement ------------------------------------------

missing=
for unit in opencode.service opencode-update.service opencode-update.timer; do
  payload_ships "$sysext_manifest" "/usr/lib/systemd/user/$unit" || missing+="$unit "
done
if [[ -z $missing ]]; then
  ok "the extension ships the OpenCode user units"
else
  bad "the extension ships the OpenCode user units" "missing: $missing"
fi
missing=
for link in default.target.wants/opencode.service timers.target.wants/opencode-update.timer; do
  grep -qF "L /etc/systemd/user/$link" "$sysext_tmpfiles" || missing+="$link "
done
if [[ -z $missing ]]; then
  ok "the image writes the OpenCode wants links from tmpfiles"
else
  bad "the image writes the OpenCode wants links from tmpfiles" "missing: $missing"
fi

# --- the Serve route ---------------------------------------------------------

check "svc:agent points once at the host service" \
  test "$(grep -cF -- '--service=svc:agent --https=443 http://127.0.0.1:49374' "$opencode_serve")" -eq 1
check "no Serve route points at the retired container port" \
  lacks '127.0.0.1:49375' "$opencode_serve"
check "the Serve prune list names svc:agent" \
  grep -qE '^declared_services=\(.*[[:space:]]svc:agent[[:space:]]' "$opencode_serve"
check "the Serve script no longer advertises svc:opencode" \
  lacks 'svc:opencode' "$opencode_serve"

# --- the retired container ---------------------------------------------------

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
  lacks 'agent-opencode' scripts/publish-plan.sh
check "the image ownership table does not declare agent-opencode" \
  lacks 'agent-opencode' scripts/check/app-images.sh
check "the Quadlet image table does not carry agent-opencode" \
  lacks 'agent-opencode' scripts/quadlet-images.sh
check "the publish workflow does not watch agent-opencode" \
  lacks 'images/agent-opencode' .github/workflows/publish-images.yml
check "the config seed no longer creates the container volume" \
  lacks 'opencode/opt/opencode' hosts/server/scripts/agent-config-seed.sh
check "the config Quadlet no longer orders the container" \
  lacks 'agent-opencode' hosts/server/units/quadlet/agent-config.container

# --- the runbook -------------------------------------------------------------

check "the runbook pairs from the agent's account" \
  has 'sudo -u agent -H XDG_RUNTIME_DIR=/run/user/$(id -u agent)' "$opencode_runbook"
check "the runbook proves the host service" \
  has 'systemctl --user is-active opencode.service' "$opencode_runbook"
check "the runbook warns that the server is the agent's full environment" \
  has "The server is the agent's full tool environment, not a sandbox." "$opencode_runbook"
check "the runbook records the container retirement" \
  has 'The container is retired' "$opencode_runbook"
