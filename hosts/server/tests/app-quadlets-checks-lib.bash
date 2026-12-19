# Quadlet assertions a register loop names directly; one statement each.
# shellcheck disable=SC2154,SC2034

# The checks a register loop can name directly: one statement each, so the loop
# carries no per-item logic of its own.
file_exists() { # path
	[[ -f $1 ]]
}

quadlet_sets() { # quadlet key=value
	grep -qxF "$2" "$1"
}

image_installs() { # unit basename
	if compgen -G "apps/materia/components/*/$1" >/dev/null; then
		# A Materia component installs its own generated Quadlets.
		return 0
	fi
	if grep -qF "hosts/server/units/quadlet/$1" hosts/server/Containerfile; then
		return 0
	fi
	return 1
}

declares_exactly_one_network() { # quadlet
	assert_equal "$(grep -c '^Network=' "$1")" 1
}

quadlet_publishes_nothing() { # quadlet
	if grep -q '^PublishPort=' "$1"; then
		printf '%s\n' "$(grep '^PublishPort=' "$1")" >&2
		return 1
	fi
}
