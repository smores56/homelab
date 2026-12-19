# The immutable application Quadlet list for the sections that scan every
# deployed application container.
# shellcheck disable=SC2034

readonly app_quadlets=(
	apps/materia/components/immich/immich-server.container
	apps/materia/components/immich/immich-postgres.container
	apps/materia/components/immich/immich-valkey.container
	apps/materia/components/immich/immich-machine-learning.container
	apps/materia/components/syncthing/syncthing.container
	apps/materia/components/agent/agent-model.container
	apps/materia/components/agent/agent-local.container
	apps/materia/components/agent/tinyfish-proxy.container
	apps/materia/components/agent/agent-media.container
	apps/materia/components/agent/browser.container
)

readonly image_interpreters=(/bin/sh /bin/bash /usr/bin/python3 /usr/bin/env /usr/bin/sh)
