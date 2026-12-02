#!/usr/bin/env bash
# Set SELinux labels on a staged /usr payload.
#
# systemd-sysext merges an image's files verbatim: the kernel reads the file's
# security.selinux xattr and nothing relabels it at merge time. The DDI is built
# from a tree without the host's policy (T2 built it on ubuntu-24.04), so every
# merged file would arrive unlabeled and confined domains could neither read nor
# execute it (T1 saw this off the boot path: PID 1 is unconfined, `passwd_t` is
# not). The payload's own shape is enough to label it, so the labels are applied
# here, before systemd-repart packs the tree.
#
#   lib/sysext/label.sh --root <dir>
#
# The domain is always system_u and the categories empty: this is host content
# written by a build machine, not user content, and confined readers only match
# on the type.
set -euo pipefail

usage() {
  printf 'usage: %s --root <dir>\n' "${0##*/}" >&2
}

root=''
while (($#)); do
  case $1 in
    --root)
      root=${2:-}
      shift 2
      ;;
    -h | --help)
      usage
      exit 0
      ;;
    *)
      printf 'sysext-label: unknown argument: %s\n' "$1" >&2
      exit 2
      ;;
  esac
done
[[ -n $root && -d $root/usr ]] || {
  printf 'sysext-label: --root must be a /usr tree\n' >&2
  exit 2
}
command -v setfattr >/dev/null || {
  printf 'sysext-label: setfattr is missing; install attr\n' >&2
  exit 2
}

# The classes the runtime plane actually ships. Everything narrower than this
# (unit presets, generators, tmpfiles) stays in the image and is never staged.
label_for() {
  case $1 in
    usr/lib/systemd/system/* | usr/lib/systemd/user/*)
      printf 'system_u:object_r:systemd_unit_file_t:s0\n'
      ;;
    usr/libexec/* | usr/libexec)
      printf 'system_u:object_r:bin_t:s0\n'
      ;;
    *)
      printf 'system_u:object_r:usr_t:s0\n'
      ;;
  esac
}

# Directories carry the same default type: a merged directory whose label is
# missing denies `search` before the file inside is ever read.
while IFS= read -r -d '' path; do
  rel=${path#"$root"/}
  setfattr -n security.selinux -v "$(label_for "$rel")" -- "$path" || {
    printf 'sysext-label: cannot label %s\n' "$rel" >&2
    exit 2
  }
done < <(find "$root/usr" \( -type f -o -type d \) -print0)
