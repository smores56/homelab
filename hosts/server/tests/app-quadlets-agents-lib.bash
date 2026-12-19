# Assistant-agent template and seed paths for the application Quadlet suite.
# shellcheck disable=SC2034

readonly agent_templates=(
	hosts/server/rootfs/usr/share/homelab/agent/opencode.json
	hosts/server/rootfs/usr/share/homelab/agent/AGENTS.md
)

readonly seed_script=units/tooling/src/homelab/tooling/server_services.py
readonly seed_quadlet=apps/materia/components/agent/agent-config.container
