# shellcheck shell=bash
# shellcheck disable=SC2016,SC2034,SC2154  # the driver's globals, and the single-quoted literals these greps match
#
# unlock: the login PAM stack the disk key and the lock screen read.

login=rootfs/etc/pam.d/login
if [[ $(grep -c 'pam_u2f\.so' "$login" 2>/dev/null) -eq 1 ]] &&
  grep -qxE 'auth +sufficient +pam_u2f\.so authfile=/etc/u2f_mappings cue userpresence=1 pinverification=1' "$login"; then
  ok "login's one u2f line asks for the key and its PIN"
else
  bad "login's one u2f line asks for the key and its PIN" "pinverification=1 is what keeps a docked token from unlocking the machine alone"
fi

# The login and escalation stacks read the same shipped mapping, so a fresh
# image needs no per-user key file and rotating a key changes one file.
if grep -q 'authfile=/etc/u2f_mappings' "$login" &&
  grep -q 'authfile=/etc/u2f_mappings' rootfs/etc/pam.d/sudo; then
  ok "login and escalation read the same shipped FIDO2 mapping"
else
  bad "login and escalation read the same shipped FIDO2 mapping" \
    "one mapping is what makes the login durable across rebuilds"
fi

# Noctalia's lock screen authenticates against the "login" service (its
# pam_service build option defaults to login) and a TTY reads the same file, so
# this one line covers both. Behind system-auth's pam_unix it would never run:
# pam_unix succeeds first and the stack stops.
u2f_line=$(grep -n 'pam_u2f\.so' "$login" 2>/dev/null | cut -d: -f1)
pw_line=$(grep -nE '^auth +substack +system-auth' "$login" 2>/dev/null | cut -d: -f1)
if [[ -n $u2f_line && -n $pw_line && $u2f_line -lt $pw_line ]]; then
  ok "the u2f line runs ahead of the password stack"
else
  bad "the u2f line runs ahead of the password stack"
fi

# The rest of the file is util-linux's, so a base refresh is the only reason to
# change it; these are the lines that would silently vanish with a rewrite.
if grep -qx 'account    required     pam_nologin.so' "$login" &&
  grep -qx 'password   include      system-auth' "$login" &&
  grep -qx 'session    required     pam_selinux.so open' "$login" &&
  grep -qx 'session    required     pam_namespace.so' "$login" &&
  grep -qx '\-session   optional     pam_ck_connector.so' "$login"; then
  ok "the shipped login stack keeps util-linux's lines"
else
  bad "the shipped login stack keeps util-linux's lines"
fi

# The greeter must stay password-only: greetd ships its service files in
# /usr/lib/pam.d, so anything under /etc/pam.d/greetd* is this image's doing.
if [[ ! -e rootfs/etc/pam.d/greetd && ! -e rootfs/etc/pam.d/greetd-greeter ]]; then
  ok "the greeter's PAM service is left to greetd"
else
  bad "the greeter's PAM service is left to greetd"
fi

if grep -qE '^ +pam-u2f pamu2fcfg' Containerfile &&
  grep -q 'test -f /usr/lib64/security/pam_u2f.so' Containerfile; then
  ok "the image installs pam-u2f and pamu2fcfg and proves the module is there"
else
  bad "the image installs pam-u2f and pamu2fcfg and proves the module is there"
fi

# A missing module is caught above; a mapping pam_u2f cannot use is the other
# silent way login and sudo lose the token, since every failure of the module
# falls through to the password. The build has to assert what git cannot:
# ownership, and the shape of the lines it shipped.
if grep -q 'test -s /etc/u2f_mappings' Containerfile &&
  grep -q 'stat -c %U:%G /etc/u2f_mappings' Containerfile &&
  grep -q 'stat -c %a /etc/u2f_mappings' Containerfile &&
  grep -qF "grep -qE '^[^#:]+:[^:]*,.*' /etc/u2f_mappings" Containerfile &&
  grep -qF "! grep -qF '+pin' /etc/u2f_mappings" Containerfile; then
  ok "the build proves the shipped mapping is root-owned 0644, populated and PIN-free"
else
  bad "the build proves the shipped mapping is root-owned 0644, populated and PIN-free"
fi

# FIDO2 is HID through libfido2 everywhere in this design; a smartcard stack
# would add a daemon and a PIN cache for nothing.
if ! grep -qE '^ +(pcsc-lite|pcscd|opensc) ' Containerfile; then
  ok "no PC/SC or smartcard stack enters the image"
else
  bad "no PC/SC or smartcard stack enters the image"
fi

if [[ -f "$repo/hosts/laptop/runbook.md" ]] &&
  grep -q 'systemd-cryptenroll --fido2-device=auto --fido2-with-client-pin=yes' "$repo/hosts/laptop/runbook.md" &&
  grep -q 'pamu2fcfg -n -u smores' "$repo/hosts/laptop/runbook.md"; then
  ok "the laptop runbook carries the token enrolment commands"
else
  bad "the laptop runbook carries the token enrolment commands"
fi

# /etc is a three-way merge, so a mapping this host wrote by hand survives an
# upgrade and sudo silently keeps using the old credentials -- either straight
# through to the password, or into the FIDO2 PIN prompt the rotation exists to
# avoid.
if grep -q 'diff /usr/etc/u2f_mappings /etc/u2f_mappings' "$repo/hosts/laptop/runbook.md"; then
  ok "the laptop runbook says to reconcile the runtime mapping after an upgrade"
else
  bad "the laptop runbook says to reconcile the runtime mapping after an upgrade"
fi

# login is pinverification=1, so the lock screen's PIN prompt hands whatever is
# typed to the token: eight wrong entries block it, and unblocking it is a reset
# that erases every resident credential, the step-1 keyslot included. The
# passage that meets a locked screen has to say so before it says how to fall
# back, or an operator reads that prompt as an account-password prompt and
# spends the keyslot's budget on it.
if grep -q 'burns one of its attempts' "$repo/hosts/laptop/runbook.md"; then
  ok "the laptop runbook warns that a wrong lock-screen PIN spends a token attempt"
else
  bad "the laptop runbook warns that a wrong lock-screen PIN spends a token attempt" \
    "the lock screen's PIN prompt goes to the token; only a failed pam_u2f reaches the password"
fi
