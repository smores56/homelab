#!/usr/bin/env bash
# Apply the target policy's SELinux labels to a staged /usr payload.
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
# this repository, which would drift from the policy. `setfiles` derives and
# writes the xattr without an SELinux-enabled kernel, so it runs in the same
# container that packs the DDI.
#
#   lib/sysext/label.sh --root <dir> [--file-contexts <path>] [--policy <file>]
#
# --policy is the target's binary policy. An SELinux-enabled build host takes it
# from the running kernel; a build that carries the policy beside the
# file_contexts (CI, which runs no Fedora policy) names it here.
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
policy=''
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
    --policy)
      policy=${2:-}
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
[[ -z $policy || -r $policy ]] || die "no policy: $policy"
command -v setfiles >/dev/null || die 'setfiles is missing; install policycoreutils'
command -v matchpathcon >/dev/null || die 'matchpathcon is missing; install libselinux-utils'
command -v getfattr >/dev/null || die 'getfattr is missing; install attr'

# A filesystem that refuses security.selinux (a container overlay, tmpfs) fails
# every inode below; say so before setfiles does, once per file.
probe=$(mktemp "$root/.label-probe.XXXXXX")
setfattr -n security.selinux -v 'system_u:object_r:usr_t:s0' -- "$probe" 2>/dev/null ||
  die "this filesystem cannot store SELinux labels (security.selinux): $root"
rm -f -- "$probe"

# -F resets the whole context: without it only the type is replaced and the
# build machine's user survives into the image.
setfiles_args=(-F -r "$root")
if [[ -n $policy ]]; then
  setfiles_args+=(-c "$policy")
fi
# Not silenced: setfiles' own message is the only thing that says why a payload
# could not be labeled, and a failing step with no output is a long afternoon.
if ! output=$(setfiles "${setfiles_args[@]}" "$file_contexts" "$root" 2>&1); then
  printf 'sysext-label: setfiles failed:\n%s\n' "$output" >&2
  exit 2
fi

# A path the specification does not cover keeps whatever label the build
# machine's filesystem gave it (user_tmp_t from a checkout), which merges just
# as silently as unlabeled_t. So each inode is checked against the label the
# specification assigns it: this is the step that fails the build rather than
# ship a payload that downgrades the host's directories.
while IFS= read -r -d '' path; do
  rel=${path#"$root"/}
  want=$(matchpathcon -f "$file_contexts" "/$rel" | cut -f2)
  [[ $want != '<<none>>' ]] ||
    die "the policy leaves this path unlabeled: $rel"
  have=$(getfattr --only-values -n security.selinux -- "$path" 2>/dev/null) || have=''
  [[ $want == "$have" ]] ||
    die "wrong label on $rel: the policy wants $want, the payload has ${have:-none}"
done < <(find "$root/usr" \( -type f -o -type d \) -print0)
