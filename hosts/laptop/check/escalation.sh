# shellcheck shell=bash
# shellcheck disable=SC2154  # repo, host and publish_workflow come from hosts/laptop/check.sh
# --- escalation (sudo: touch, password as fallback) --------------------------

# Another repository gates sudo on its own stack (design #767), so this laptop's
# file is compared directive for directive with the design: a
# dropped module or a jump index one line off is escalation an agent can reach,
# and the failure is silent. Comments are deliberately outside the comparison:
# they carry the reasoning, and a rationale that needs no test edit gets written.
directives() { grep -vE '^[[:space:]]*(#|$)' "$1"; }
sudo_pam=rootfs/etc/pam.d/sudo
expected=$(cat <<'EOT'
auth required                   pam_faillock.so preauth deny=5 unlock_time=300
auth [success=2 default=ignore] pam_u2f.so authfile=/etc/u2f_mappings cue userpresence=1 pinverification=0
auth [success=1 default=ignore] pam_unix.so try_first_pass
auth [default=die]              pam_faillock.so authfail deny=5 unlock_time=300
auth sufficient                 pam_faillock.so authsucc deny=5 unlock_time=300
account    include system-auth
password   include system-auth
session    optional pam_keyinit.so revoke
session    required  pam_limits.so
session    include system-auth
EOT
)
if [[ $(directives "$sudo_pam" 2>/dev/null) == "$expected" ]] \
    && [[ $(directives "$sudo_pam" 2>/dev/null | wc -l) -eq 10 ]]; then
  ok "the shipped sudo PAM stack is the design's directives"
else
  bad "the shipped sudo PAM stack is the design's directives" \
    "$(diff <(printf '%s
' "$expected") <(directives "$sudo_pam") 2>&1)"
fi

# The tap first, in the order a human meets it, with the tally controls wrapping
# the fallback: a refused or absent tap must reach pam_unix, a wrong password
# must reach authfail, and only a factor that succeeds may reach authsucc.
preauth=$(grep -n 'pam_faillock\.so preauth' "$sudo_pam" 2>/dev/null | cut -d: -f1)
u2f_line=$(grep -n 'pam_u2f\.so' "$sudo_pam" 2>/dev/null | cut -d: -f1)
unix_line=$(grep -n 'pam_unix\.so' "$sudo_pam" 2>/dev/null | cut -d: -f1)
authfail=$(grep -n 'pam_faillock\.so authfail' "$sudo_pam" 2>/dev/null | cut -d: -f1)
authsucc=$(grep -n 'pam_faillock\.so authsucc' "$sudo_pam" 2>/dev/null | cut -d: -f1)
if [[ -n $preauth && -n $unix_line && -n $u2f_line && -n $authfail && -n $authsucc ]] \
    && ((preauth < u2f_line && u2f_line < unix_line && unix_line < authfail && authfail < authsucc)); then
  ok "preauth, touch, password, authfail and authsucc run in that order"
else
  bad "preauth, touch, password, authfail and authsucc run in that order" \
    "preauth=${preauth:-none} u2f=${u2f_line:-none} password=${unix_line:-none} authfail=${authfail:-none} authsucc=${authsucc:-none}"
fi

# The order alone proves nothing: a module spliced between two rows keeps every
# inequality above true, and the byte compare is a copy of the file, so an
# arithmetic error edited into both would hide itself. pam's success=N skips N
# stacked modules (pam_dispatch.c), and these rows are adjacent, so the row a
# jump lands on is its own line + N + 1. Both factors must land exactly on
# authsucc: short of it and a success is spent on the wrong row, past it and the
# tally goes uncleared.
u2f_skip=$(sed -n "${u2f_line:-0}p" "$sudo_pam" 2>/dev/null | grep -oE 'success=[0-9]+' | cut -d= -f2)
unix_skip=$(sed -n "${unix_line:-0}p" "$sudo_pam" 2>/dev/null | grep -oE 'success=[0-9]+' | cut -d= -f2)
if [[ -n $u2f_skip && -n $unix_skip && -n $authsucc ]] \
    && ((u2f_line + u2f_skip + 1 == authsucc && unix_line + unix_skip + 1 == authsucc)); then
  ok "the touch and password rows jump to authsucc, not past it or short of it"
else
  bad "the touch and password rows jump to authsucc, not past it or short of it" \
    "u2f: line=${u2f_line:-none} success=${u2f_skip:-none}; password: line=${unix_line:-none} success=${unix_skip:-none}; authsucc: line=${authsucc:-none}"
fi

# A failed pam_unix falls through to the next row, whatever its jump, so a module
# parked between the password and authfail would take that failure somewhere
# other than the tally.
if [[ -n $unix_line && -n $authfail ]] && ((authfail == unix_line + 1)); then
  ok "authfail is the row immediately after pam_unix"
else
  bad "authfail is the row immediately after pam_unix" \
    "password=${unix_line:-none} authfail=${authfail:-none}: a failed password must land on the tally"
fi

# success=2 jumps over pam_unix and authfail to authsucc, and default=ignore is
# what routes every non-success touch to the password rather than to authfail:
# PAM_AUTH_ERR for a device or touch failure, PAM_USER_UNKNOWN for a key holding
# no credential for this user, PAM_AUTHINFO_UNAVAIL for an authfile pam_u2f
# cannot use.
if grep -qx 'auth \[success=2 default=ignore\] pam_u2f\.so authfile=/etc/u2f_mappings cue userpresence=1 pinverification=0' \
    "$sudo_pam" 2>/dev/null; then
  ok "a tap alone reaches authsucc, and a failed tap falls through to the password"
else
  bad "a tap alone reaches authsucc, and a failed tap falls through to the password" \
    "a bare sufficient here would terminate dispatch and authsucc would never clear the tally"
fi

# pam_unix is the fallback and only the fallback: success=1 skips authfail into
# authsucc, so a password after earlier typos clears the tally too, and a failure
# falls into authfail, which dies. try_first_pass is a no-op today -- pam_u2f
# sets no PAM_AUTHDATA, so pam_unix prompts -- and would become a stale-token
# reuse if a prompt-setting module were ever put ahead of this row.
if grep -qx 'auth \[success=1 default=ignore\] pam_unix\.so try_first_pass' "$sudo_pam" 2>/dev/null; then
  ok "a correct password reaches authsucc and a wrong one lands on authfail"
else
  bad "a correct password reaches authsucc and a wrong one lands on authfail" \
    "success=1 is what keeps a good password out of authfail's default=die"
fi

# pinverification=0 is the reason this file is not /etc/pam.d/login: the FIDO2
# PIN is shared with the disk keyslot, and eight wrong PINs wipe every
# credential on the token. Any process running as smores can make sudo prompt,
# so that budget is not one sudo may spend. userpresence=1 is what makes the
# factor a tap rather than possession of a docked key.
if grep -q 'pinverification=0' "$sudo_pam" 2>/dev/null \
    && grep -q 'userpresence=1' "$sudo_pam" \
    && ! grep -q 'pinverification=1' "$sudo_pam"; then
  ok "sudo asks for a touch and never for the FIDO2 PIN"
else
  bad "sudo asks for a touch and never for the FIDO2 PIN" \
    "pinverification=0 keeps the disk keyslot's PIN budget out of sudo's reach"
fi

# Without nouserok pam_u2f reports a user missing from the authfile as a failed
# touch; with it the module returns PAM_IGNORE and never asks for the key at all,
# which reads as a deliberate skip rather than a fallback. Comments mention the
# word, so only the rule lines count.
if ! grep -vE '^[[:space:]]*#' "$sudo_pam" 2>/dev/null | grep -q 'nouserok'; then
  ok "a key with no credential falls through to the password instead of skipping"
else
  bad "a key with no credential falls through to the password instead of skipping" \
    "nouserok turns a missing credential into PAM_IGNORE instead of a reported failure"
fi

# A bare authsucc stops clearing the tally at three rows, and interspersed typos
# then lock out an account whose every invocation succeeded.
if grep -qx 'auth sufficient                 pam_faillock\.so authsucc deny=5 unlock_time=300' \
    "$sudo_pam" 2>/dev/null; then
  ok "authsucc carries the same deny and unlock_time as preauth and authfail"
else
  bad "authsucc carries the same deny and unlock_time as preauth and authfail" \
    "a bare authsucc stops clearing the tally at three rows"
fi

if grep -qx 'account    include system-auth' "$sudo_pam" 2>/dev/null \
    && grep -qx 'password   include system-auth' "$sudo_pam" \
    && grep -qx 'session    optional pam_keyinit.so revoke' "$sudo_pam" \
    && grep -qx 'session    required  pam_limits.so' "$sudo_pam" \
    && grep -qx 'session    include system-auth' "$sudo_pam"; then
  ok "the sudo stack keeps the stock account, password and session phases"
else
  bad "the sudo stack keeps the stock account, password and session phases"
fi

# The PIN, the PIN database and a permitting module are all gone. Any of them
# back in this file would put escalation within reach of whatever the session
# already holds.
if ! grep -qE 'pam_permit|pam_userdb|sudopin|pam_oath' "$sudo_pam" 2>/dev/null; then
  ok "the sudo stack asks for a touch or a password, nothing else"
else
  bad "the sudo stack asks for a touch or a password, nothing else"
fi

expected=$(cat <<'EOT'
Defaults timestamp_timeout=30
Defaults timestamp_type=tty
Defaults log_subcmds
EOT
)
if [[ $(directives "$repo/lib/sudoers/10-human-gate" 2>/dev/null) == "$expected" ]]; then
  ok "the shipped sudoers drop-in is the design's directives"
else
  bad "the shipped sudoers drop-in is the design's directives"
fi

# /etc/u2f_mappings is public credential data: a key handle and a public key per
# token, no secret. It ships so that a fresh host needs no hand-written file, and
# because the sudo stack names it. pam_u2f parses it as root and warns about one that
# group or other can write without failing sudo over it: the touch then finds no
# device and falls through to the password, so the mode is asserted here rather
# than left to a journal line nobody reads.
# The credential must carry no +pin option: pam_u2f turns +pin into a PIN
# request even when the stack says pinverification=0, and an enrolment run with
# pamu2fcfg -N writes exactly that, which would put the sudo prompt back in the
# business of spending the token's PIN budget.
# The line is username:keyHandle,publicKey,options[:keyHandle,publicKey,options]...
# One credential per key: the owner's three 5C Nanos (one per laptop, one
# spare) all authenticate the same account, so the count is a minimum, not an
# equality -- replacing a key changes it. Base64url and base64 both appear in
# real pamu2fcfg output, so the class carries +, / and =.
mappings=rootfs/etc/u2f_mappings
map_line=$(sed -n 1p "$mappings" 2>/dev/null)
cred_re='^[A-Za-z0-9_+/=-]{20,},[A-Za-z0-9_+/=-]{40,}(,[A-Za-z0-9_+-]*){0,3}$'
map_ok=0
if [[ -n $map_line && $(wc -l <"$mappings" 2>/dev/null) -eq 1 && $map_line == smores:* ]]; then
  map_ok=1
  map_count=0
  IFS=: read -r -a map_creds <<<"${map_line#smores:}"
  for cred in "${map_creds[@]}"; do
    [[ $cred =~ $cred_re ]] || map_ok=0
    map_count=$((map_count + 1))
  done
  [[ $map_count -ge 2 ]] || map_ok=0
  [[ $map_line =~ \+pin ]] && map_ok=0
fi
[[ $(git ls-files -s -- "$mappings") == 100644* ]] || map_ok=0
if [[ $map_ok -eq 1 ]]; then
  ok "the shipped mapping is smores' per-key credentials, no +pin, group/other not writable"
else
  bad "the shipped mapping is smores' per-key credentials, no +pin, group/other not writable" \
    "$mappings is missing or malformed: plug in one 5C Nano at a time and run pamu2fcfg -u smores for the first and pamu2fcfg -n -u smores for each further key, then join them with ':' (hosts/laptop/runbook.md, "The key for sudo")"
fi

if grep -q 'chmod 0440 /etc/sudoers.d/10-human-gate' Containerfile \
    && grep -q 'visudo -c' Containerfile; then
  ok "the build sets the drop-in's mode and proves it parses"
else
  bad "the build sets the drop-in's mode and proves it parses"
fi

# A NOPASSWD rule skips pam_authenticate, so the touch row never runs and sudo
# is passwordless with nothing at the prompt to show it. The build has to refuse
# one rather than let a drop-in arrive unnoticed.
if grep -qF "grep -rqE '^[^#]*NOPASSWD' /etc/sudoers /etc/sudoers.d" Containerfile; then
  ok "the build refuses a sudoers rule that grants NOPASSWD"
else
  bad "the build refuses a sudoers rule that grants NOPASSWD"
fi

if grep -q 'chmod 0440 /etc/sudoers.d/10-human-gate /etc/sudoers.d/20-sops-env' Containerfile \
    && grep -q '^Defaults env_delete += ' "$repo/lib/sudoers/20-sops-env"; then
  ok "the sops env drop-in is installed and drops every identity source"
else
  bad "the sops env drop-in is installed and drops every identity source"
fi

# The build's own assert names the word as the pattern it refuses, so that one
# line is the only occurrence allowed: a rule or a doc that grants NOPASSWD
# anywhere else is escalation that never reaches the touch stack.
if ! grep -rnF 'NOPASSWD' Containerfile pins.env rootfs "$repo/docs/laptop" README.md scripts 2>/dev/null \
    | grep -vF "NOPASSWD' /etc/sudoers" | grep -q .; then
  ok "nothing in the tree grants NOPASSWD"
else
  bad "nothing in the tree grants NOPASSWD"
fi

# The PIN database, its builder and any crypt hash of an account password are
# gone from the tree; a file named after them would be a leftover from a host
# that still had one. The scan stays, scoped to the tree that ships, so a
# re-introduction is caught where the removal is tested rather than nowhere.
# shellcheck disable=SC2016 # the literal $6$ is what must not appear
if ! grep -rqF '$6$' Containerfile rootfs "$repo/docs/laptop" README.md \
    && [[ -z $(find Containerfile rootfs "$repo/docs/laptop" scripts tests README.md \
        \( -name 'sudopin*' -o -name '*.gdbm' \) -type f -print 2>/dev/null) ]] \
    && ! grep -rqE 'pam_userdb|gdbmtool' Containerfile rootfs "$repo/docs/laptop" README.md; then
  ok "no PIN database, no crypt hash and no pam_userdb anywhere in the tree"
else
  bad "no PIN database, no crypt hash and no pam_userdb anywhere in the tree"
fi

if grep -q 'rootfs/etc/u2f_mappings' "$repo/hosts/laptop/runbook.md" \
    && grep -q 'pamu2fcfg -n -u smores' "$repo/hosts/laptop/runbook.md" \
    && grep -q 'bootc upgrade' "$repo/hosts/laptop/runbook.md" \
    && ! grep -qE 'gdbmtool|sudopin' "$repo/hosts/laptop/runbook.md"; then
  ok "the laptop runbook rotates the shipped mapping instead of building a PIN database"
else
  bad "the laptop runbook rotates the shipped mapping instead of building a PIN database"
fi

if grep -q 'sudo -k; sudo true' "$repo/hosts/laptop/runbook.md" \
    && grep -q 'faillock --user smores --reset' "$repo/hosts/laptop/runbook.md" \
    && grep -q 'unplugged' "$repo/hosts/laptop/runbook.md"; then
  ok "the laptop runbook proves the tap-or-password gate and its recovery"
else
  bad "the laptop runbook proves the tap-or-password gate and its recovery"
fi
