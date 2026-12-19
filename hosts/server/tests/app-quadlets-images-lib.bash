# Runtime image table helpers for the application Quadlet suite.
# shellcheck disable=SC2154,SC2034

readonly runtime_containerfile=apps/images/agent-runtime/Containerfile
# The derived images a Quadlet may exec a program from. A path in one is image
# content for the delivery check; the other images are not searched.
readonly baked_containerfiles=(
	apps/images/agent-runtime/Containerfile
)

image_is_pinned_in_the_table() { # image reference
	# shellcheck source=/dev/null
	source infra/scripts/quadlet-images.sh
	if ! app_image_matches "$1"; then
		printf '%s\n' "$1" >&2
		return 1
	fi
}

runtime_image_paths() { # the destinations the runtime images COPY into place
	local containerfile
	for containerfile in "${baked_containerfiles[@]}"; do
		awk '/^COPY / { line = $0
                     while (line ~ /\\$/) { getline nxt; line = line " " nxt }
                     n = split(line, f, /[[:space:]]+/)
                     if (f[n] ~ /^\//) print f[n] }' "$containerfile"
	done
}

baked_by_runtime_image() { # path
	local dest
	while IFS= read -r dest; do
		if [[ -z $dest ]]; then
			continue
		fi
		# A parent directory is delivered too: installing a file creates it, which is
		# how /usr/lib/data-plane resolves though only its children are COPYed.
		if [[ $1 == "$dest" || $1 == "$dest"/* || $dest == "$1"/* ]]; then
			return 0
		fi
	done < <(runtime_image_paths)
	return 1
}
