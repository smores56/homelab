#!/usr/bin/env bats
# bats file_tags=core
# The reader's documented service namespace is the layout's, not a copy.
#
# `docs/recovery.md` states every service's snapshot and live paths, and the
# legacy-to-stable mapping a pre-migration snapshot goes through. These tests
# query `homelab-tooling storage-layout` and the reader's own mapping table, so a
# renamed path fails here rather than serving a broken view.

load ../../../../../tests/helpers


load ../../../../../tests/helpers-assert
document=docs/recovery.md
kit=docs/recovery-kit.md

layout() {
	PYTHONPATH="${repo_root:-$PWD}/units/tooling/src" python3 -m homelab.tooling.cli storage-layout "$@"
}

@test "the reader documents every service and both namespaces the layout declares" {
	assert_equal "$(layout array lifecycle_snapshot_roots | paste -sd' ' -)" \
		"/raw:/var/srv /state:/var/lib/state"

	table=$(sed -n '/^| service | snapshot paths | live paths |$/,/^$/p' "$document")
	assert test -n "$table"

	seen=()
	while IFS='|' read -r _ cell_service cell_paths cell_live _; do
		service=$(printf '%s' "$cell_service" | tr -d '` ')
		case $service in service | '---' | '') continue ;; esac
		paths=$(printf '%s' "$cell_paths" | tr -d '`' | sed -E 's/^ +| +$//g; s/ *, */,/g')
		lives=$(printf '%s' "$cell_live" | tr -d '`' | sed -E 's/^ +| +$//g; s/ *, */,/g')

		expected_paths=$(layout service_paths_for "$service" | paste -sd, -)
		assert_equal "$paths" "$expected_paths" "snapshot paths for $service"

		expected_lives=""
		while IFS= read -r path; do
			live=$(layout snapshot_path_live "$path") || fail "$service: $path has no live path"
			expected_lives=${expected_lives:+$expected_lives,}$live
		done < <(layout service_paths_for "$service")
		assert_equal "$lives" "$expected_lives" "live paths for $service"
		seen+=("$service")
	done <<<"$table"

	mapfile -t declared_services < <(layout array services)
	assert_equal "${seen[*]}" "${declared_services[*]}"
}

@test "every documented /raw and /state path is a declared service path" {
	mapfile -t declared_services < <(layout array services)
	for doc in "$document" "$kit"; do
		while IFS= read -r path; do
			# A placeholder names the shape, not a path.
			[[ $path == *'<'* || $path == *'...'* ]] && continue
			found=0
			for service in "${declared_services[@]}"; do
				while IFS= read -r declared; do
					if [[ $path == "$declared" || $path == "$declared"/* ]]; then
						found=1
						break 2
					fi
				done < <(layout service_paths_for "$service")
			done
			((found)) || fail "$doc names $path, which no service path declares"
		done < <(grep -oE '`/(raw|state)/[^`]*`' "$doc" | tr -d '`' | sort -u)
	done
}

@test "every legacy mapping target belongs to a declared service path" {
	mapfile -t declared_services < <(layout array services)
	while IFS= read -r target; do
		found=0
		for service in "${declared_services[@]}"; do
			while IFS= read -r declared; do
				if [[ $target == "$declared" || $target == "$declared"/* ]]; then
					found=1
					break 2
				fi
			done < <(layout service_paths_for "$service")
		done
		((found)) || fail "the reader maps to $target, which no service path declares"
	done < <(python3 -c '
from recovery.snapshots import LEGACY_LIVE_PATHS

print("\n".join(sorted(set(LEGACY_LIVE_PATHS.values()))))
')
}

@test "the documented legacy mapping is the reader's mapping" {
	run python3 - <<'PY'
from pathlib import Path

from recovery.snapshots import view_path

text = Path("docs/recovery.md").read_text()
header = "| legacy snapshot path | view path |"
assert header in text, "docs/recovery.md has no legacy mapping table"
rows = []
for line in text[text.index(header) :].splitlines()[2:]:
    if not line.startswith("|"):
        break
    old, new = (cell.strip().strip("`") for cell in line.strip("|").split("|"))
    mapped = view_path(old)
    assert mapped == new, f"{old}: the reader maps {mapped}, the document says {new}"
    rows.append((old, new))
assert len(rows) == 24, f"documented {len(rows)} legacy rows, expected 24"
print(f"legacy-ok {len(rows)}")
PY
	assert_success
	assert_contains "$output" "legacy-ok 24"
}
