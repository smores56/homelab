#!/usr/bin/env bash
# The one reader for a payload table.
#
# A payload table is exactly two columns: the repository-relative source and
# the absolute destination. A destination ending in `/` keeps the source's
# basename, so the stager and the checks that ask "does the payload ship X?"
# must resolve the same way -- and a row whose pair is read column by column
# can drift from the pair the stager installs. Every accessor here goes through
# tsv.bash's validated parse, so comments, blanks, CRLF, a leading tab and a
# short row are handled once, not per caller.
#
#   payload_rows         <manifest>                 source<TAB>resolved-dest
#   payload_sources      <manifest>                 field 1 only
#   payload_destinations <manifest>                 field 2 only, trailing / resolved
#   payload_ships        <manifest> <dest>          exact destination membership
#   payload_has_row      <manifest> <source> <dest> exact source+resolved-dest membership
#   payload_validate     <manifest> [--unique]      table-level validation
#
# This file adds no parse of its own: tsv_rows is the validation, and the
# helpers below only give the table its meaning.

# shellcheck source=/dev/null
source "$(dirname -- "${BASH_SOURCE[0]}")/tsv.bash"

# payload_rows <manifest>
#
# Prints every row as "<source>\t<resolved destination>". A row without a
# source or a destination fails the call, as does a malformed table.
payload_rows() {
	local manifest=$1 source dest rows out=''
	rows=$(tsv_rows "$manifest" 2 2) || return 1
	[[ -n $rows ]] || return 0
	while IFS=$'\t' read -r source dest; do
		if [[ -z $source ]]; then
			printf '%s: row without a source\n' "$manifest" >&2
			return 1
		fi
		if [[ -z $dest ]]; then
			printf '%s: row without a destination\n' "$manifest" >&2
			return 1
		fi
		[[ $dest == */ ]] && dest+=${source##*/}
		out+="$source"$'\t'"$dest"$'\n'
	done <<<"$rows"
	printf '%s' "$out"
}

# payload_sources <manifest>
#
# Prints field 1 of every row, after the same validation payload_rows applies.
payload_sources() {
	local manifest=$1 source dest rows
	rows=$(payload_rows "$manifest") || return 1
	[[ -n $rows ]] || return 0
	while IFS=$'\t' read -r source dest; do
		printf '%s\n' "$source"
	done <<<"$rows"
}

# payload_destinations <manifest>
#
# Prints field 2 of every row with a trailing `/` resolved to the source's
# basename.
payload_destinations() {
	local manifest=$1 source dest rows
	rows=$(payload_rows "$manifest") || return 1
	[[ -n $rows ]] || return 0
	while IFS=$'\t' read -r source dest; do
		printf '%s\n' "$dest"
	done <<<"$rows"
}

# payload_ships <manifest> <dest>
#
# Succeeds when a row's resolved destination is exactly <dest>. A process
# substitution, not a pipe: the loop returns as soon as it matches, and a pipe
# would read the reader's SIGPIPE as "not shipped" under pipefail.
payload_ships() {
	local manifest=$1 want=$2 source dest
	while IFS=$'\t' read -r source dest; do
		[[ $dest == "$want" ]] && return 0
	done < <(payload_rows "$manifest")
	return 1
}

# payload_has_row <manifest> <source> <dest>
#
# Succeeds only when one row carries both <source> and the resolved <dest>, so
# a source that ships elsewhere and a destination another source owns are both
# refusals.
payload_has_row() {
	local manifest=$1 want_source=$2 want_dest=$3 source dest
	while IFS=$'\t' read -r source dest; do
		[[ $source == "$want_source" && $dest == "$want_dest" ]] && return 0
	done < <(payload_rows "$manifest")
	return 1
}

# payload_validate <manifest> [--unique]
#
# Table-level validation only: exact arity, non-empty fields and, with
# --unique, duplicate resolved destinations. A duplicate prints its own line
# and the first line that claimed the destination. Returns 1 on a violation and
# 2 on a usage error; it never exits, so a caller keeps its own `die`/`bad`.
payload_validate() {
	local manifest=$1 unique=0 arg
	shift
	for arg in "$@"; do
		case $arg in
		--unique) unique=1 ;;
		*)
			printf 'payload_validate: %s: unknown option %s\n' "$manifest" "$arg" >&2
			return 2
			;;
		esac
	done
	local line source dest rows status=0
	local -A first=()
	rows=$(tsv_rows --numbered "$manifest" 2 2) || return 1
	[[ -n $rows ]] || return 0
	while IFS=$'\t' read -r line source dest; do
		if [[ -z $source ]]; then
			printf '%s:%s: row without a source\n' "$manifest" "$line" >&2
			status=1
			continue
		fi
		if [[ -z $dest ]]; then
			printf '%s:%s: row without a destination\n' "$manifest" "$line" >&2
			status=1
			continue
		fi
		[[ $dest == */ ]] && dest+=${source##*/}
		if ((unique)); then
			if [[ -n ${first[$dest]-} ]]; then
				printf '%s:%s: duplicate destination %s, first at line %s\n' \
					"$manifest" "$line" "$dest" "${first[$dest]}"
				status=1
			else
				first[$dest]=$line
			fi
		fi
	done <<<"$rows"
	return "$status"
}
