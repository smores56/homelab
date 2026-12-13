#!/usr/bin/env bash
# The one reader for the repository's tab-delimited tables.
#
# A table is a contract: the field count decides which column a value lands in,
# and a row that shifts it is a silent misread, not a bad value. `IFS=$'\t'
# read` hides both ways a row breaks that contract. A leading tab is read as no
# field at all, so every column after it shifts left; a short row leaves its
# trailing variables empty, which looks exactly like an absent cell. Neither is
# visible at the call site, so every table reader goes through these functions
# instead of its own loop.
#
# Comments and blank lines are skipped here, never at the call site: a table
# that documents itself in place is still one table.
#
#   tsv_rows [--numbered] <file> [min] [max]    validate arity, print the rows
#   tsv_column <file> <n>                       print field <n> of every row
#
# `min` defaults to 1 and `max` to no bound, so `tsv_rows <file> 2` accepts two
# or more fields and `tsv_rows <file> 2 2` is exactly two.

# tsv_rows [--numbered] <file> [min] [max]
#
# Prints every row after its comments and blanks, so a caller can keep a plain
# `while IFS=$'\t' read -r ...` loop over the output. A row outside the arity
# prints "<file>:<line>: <n> fields, expected <m>" to stderr and fails the
# call, as does a row that begins with a tab.
#
# `--numbered` prefixes each row with "<line>\t", so a caller that has to name
# the line a row came from reads one validated pass instead of parsing the file
# again for line numbers.
tsv_rows() {
	local numbered=0
	if [[ ${1-} == --numbered ]]; then
		numbered=1
		shift
	fi
	local file=$1 min=${2:-1} max=${3:-0}
	local line fields stripped expected lineno=0
	if [[ ! -r $file ]]; then
		printf '%s: cannot read\n' "$file" >&2
		return 1
	fi
	if ((max == 0)); then
		expected="at least $min"
	elif ((min == max)); then
		expected=$min
	else
		expected="$min..$max"
	fi
	if ((max != 0 && min > max)); then
		printf 'tsv_rows: %s: min %d exceeds max %d\n' "$file" "$min" "$max" >&2
		return 2
	fi
	while IFS= read -r line || [[ -n $line ]]; do
		lineno=$((lineno + 1))
		line=${line%$'\r'}
		if [[ $line == $'\t'* ]]; then
			printf '%s:%d: row begins with a tab, expected %s\n' "$file" "$lineno" "$expected" >&2
			return 1
		fi
		[[ $line =~ ^[[:space:]]*$ ]] && continue
		[[ $line =~ ^[[:space:]]*# ]] && continue
		# Count fields without splitting: tab is IFS whitespace, so `read -a` drops
		# a trailing empty field and would call a short row complete.
		stripped=${line//$'\t'/}
		fields=$((${#line} - ${#stripped} + 1))
		if ((fields < min || (max != 0 && fields > max))); then
			printf '%s:%d: %d fields, expected %s\n' "$file" "$lineno" "$fields" "$expected" >&2
			return 1
		fi
		if ((numbered)); then
			printf '%d\t%s\n' "$lineno" "$line"
		else
			printf '%s\n' "$line"
		fi
	done <"$file"
}

# tsv_column <file> <n>
#
# Prints field <n> of every row. A row without that many fields is the same
# broken contract tsv_rows rejects, so it fails the call rather than printing an
# empty line.
tsv_column() {
	local file=$1 n=$2
	local line fields stripped lineno=0
	if [[ ! $n =~ ^[1-9][0-9]*$ ]]; then
		printf 'tsv_column: %s: column %s is not a positive integer\n' "$file" "$n" >&2
		return 2
	fi
	if [[ ! -r $file ]]; then
		printf '%s: cannot read\n' "$file" >&2
		return 1
	fi
	while IFS= read -r line || [[ -n $line ]]; do
		lineno=$((lineno + 1))
		line=${line%$'\r'}
		if [[ $line == $'\t'* ]]; then
			printf '%s:%d: row begins with a tab, expected at least %d\n' "$file" "$lineno" "$n" >&2
			return 1
		fi
		[[ $line =~ ^[[:space:]]*$ ]] && continue
		[[ $line =~ ^[[:space:]]*# ]] && continue
		stripped=${line//$'\t'/}
		fields=$((${#line} - ${#stripped} + 1))
		if ((fields < n)); then
			printf '%s:%d: %d fields, expected at least %d\n' "$file" "$lineno" "$fields" "$n" >&2
			return 1
		fi
		printf '%s\n' "$line" | cut -f "$n"
	done <"$file"
}
