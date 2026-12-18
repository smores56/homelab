#!/usr/bin/env bash
# Apply the target policy's SELinux labels to a staged /usr and optional /opt payload.
#
# systemd-sysext merges files verbatim and never relabels them: the kernel reads
# each merged inode's security.selinux xattr, and a merged *directory* takes the
# extension's label over the host's, since the extension sits above the host in
# the overlay. A payload built without the target's policy (T2 packs it on a
# distro without one) therefore does not merely ship unlabeled files: it
# downgrades host directories, and a confined domain that loses `search` on
# /usr/lib fails hours after boot, off the boot path where nothing tests it.
#
# The labels come from the target's own file_contexts rather than a table in
# this repository, which would drift from the policy. `matchpathcon` reads that
# file alone -- no loaded policy, no SELinux-enabled kernel -- and the xattr is
# written with `setfattr`, so one code path computes and applies every label.
# (`setfiles` would do both, but it refuses to run without a loaded policy and
# says so with an empty message, which is how this step failed silently once.)
#
#   infra/lib/sysext/label.sh --root <dir> [--file-contexts <path>]
set -euo pipefail

usage() {
  printf 'usage: %s --root <dir> [--file-contexts <path>]\n' "${0##*/}" >&2
}

die() {
  printf 'sysext-label: %s\n' "$*" >&2
  exit 2
}

root=''
file_contexts=/etc/selinux/targeted/contexts/files/file_contexts
while (($#)); do
  case $1 in
    --root)
      root=${2:-}
      shift 2
      ;;
    --file-contexts)
      file_contexts=${2:-}
      shift 2
      ;;
    -h | --help)
      usage
      exit 0
      ;;
    *) die "unknown argument: $1" ;;
  esac
done
[[ -n $root && -d $root/usr ]] || die '--root must be a /usr tree'
[[ -r $file_contexts ]] || die "no file contexts: $file_contexts"
command -v matchpathcon >/dev/null || die 'matchpathcon is missing; install libselinux-utils'
command -v matchpathcon >/dev/null || die 'matchpathcon is missing; install libselinux-utils'
command -v setfattr >/dev/null || die 'setfattr is missing; install attr'

# A filesystem that refuses security.selinux (a container overlay, tmpfs) fails
# every inode below; say so before setfiles does, once per file.
probe=$(mktemp "$root/.label-probe.XXXXXX")
setfattr -n security.selinux -v 'system_u:object_r:usr_t:s0' -- "$probe" 2>/dev/null ||
  die "this filesystem cannot store SELinux labels (security.selinux): $root"
rm -f -- "$probe"

# A path the specification does not cover has no label to apply, and it would
# merge as whatever the build machine gave it -- as silently as unlabeled_t. So
# the coverage check and the write are the same loop: nothing ships that the
# policy does not name.
roots=("$root/usr")
if [[ -d $root/opt ]]; then
  roots+=("$root/opt")
fi
while IFS= read -r -d '' path; do
  rel=${path#"$root"/}
  want=$(matchpathcon -f "$file_contexts" "/$rel" | cut -f2)
  [[ $want != '<<none>>' && $want != *unlabeled_t* ]] ||
    die "the policy leaves this path unlabeled: $rel"
  setfattr -n security.selinux -v "$want" -- "$path" ||
    die "cannot label $rel as $want"
done < <(find "${roots[@]}" \( -type f -o -type d \) -print0)
