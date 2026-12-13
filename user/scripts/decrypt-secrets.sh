#!/bin/sh
# Decrypt secrets/dotfiles.json once (one passphrase prompt) into the mode-600
# files their consumers read: OpenCode's provider keys, a personal machine's
# GitHub token, the smortress ssh key, the web terminal's login token, the
# matcha password, the Noctalia CalDAV password and the two OpenCode server
# passwords. A work machine installs none of them; its GitHub token is set by
# hand and never touched.
set -eu

root=$(cd -- "$(dirname -- "$0")/.." && pwd)
cipher=${DOTFILES_SECRETS:-$root/secrets/dotfiles.json}
config=${XDG_CONFIG_HOME:-$HOME/.config}
state_dir=${XDG_STATE_HOME:-$HOME/.local/state}
# shell/env.sh sources this for a shell, and the shared OpenCode service is given
# the same two variables by hand (opencode service set env): it is a separate
# process and never inherits a shell. Neuralwatt is a catalog provider and
# TinyFish a websearch provider, so neither needs a providers block.
opencode_env=$config/opencode/.env
# The remote shims authenticate as the owner against the coding server and the
# assistant; each file is its own server's password.
opencode_remote=$config/opencode/remote-password
opencode_assistant=$config/opencode/assistant-password
token=$config/gh/token
ssh_key=$HOME/.ssh/id_smortress
# One decrypt at bootstrap rather than one YubiKey touch per attach: the token
# never expires, so this is the file a machine keeps and its client reads.
zellij_token=$config/zellij/web-token
# matcha's pass_cmd reads this at every launch; decrypting there would prompt
# for the age identity inside the TUI.
matcha_pass=$config/matcha/passwords.env
# Noctalia reads the file credential on every calendar sync; the account TOML
# names this path but never holds the password.
caldav_password=$config/noctalia/fastmail-caldav-password
key=$config/sops/keys.age
state=$state_dir/dotfiles/secrets.sha256

log() { printf 'secrets: %s\n' "$*" >&2; }

# An absent key in the cipher is not proof the credential should go: a checkout
# that is behind carries an older cipher than the one that delivered the file,
# and deleting on absence turns that into a silent outage. Removal is explicit.
prune=false
case ${1:-} in
    --prune) prune=true ;;
    '') ;;
    *) printf 'usage: %s [--prune]\n' "$0" >&2; exit 2 ;;
esac

[ -f "$cipher" ] || exit 0
# mise exports MISE_ENV only to what it runs, and not at all for an empty set,
# so unset is ambiguous: ask mise rather than let a hand run on a work machine
# install the personal PAT.
if [ -z "${MISE_ENV+x}" ]; then
    # shellcheck disable=SC2016 # the inner shell expands it, under mise
    MISE_ENV=$(cd "$root" && MISE_EXEC_AUTO_INSTALL=false \
        mise exec -- sh -c 'printf %s "${MISE_ENV-}"') || {
        log "cannot read the environment set from mise; run: mise exec -- sh scripts/decrypt-secrets.sh"
        exit 1
    }
fi

# The employer's machine installs none of the personal credentials. The only Mac
# this repository provisions is the work laptop, so Darwin fails closed even when
# the environment set is missing or stale. The hand-set GitHub token is not ours
# to touch.
work=
case ",${MISE_ENV-}," in
    *,work,*) work=1 ;;
esac
if [ "$(uname -s)" = Darwin ]; then work=1; fi
if [ -n "$work" ]; then
    rm -f "$opencode_env" "$opencode_remote" "$opencode_assistant" "$ssh_key" "$zellij_token" "$matcha_pass" \
        "$caldav_password" "$state"
    rm -f "$config/sops/fido2-identity.txt" "$config/sops/keys.age" "$config/sops/age/keys.txt"
    rm -f "$HOME"/.ssh/id_smortress_sudo*
    log "work machine: removed the cipher's secrets and installed none"
    exit 0
fi
pat_name=GITHUB_PERSONAL_PAT

keycmd=$HOME/.local/bin/sops-age-key
if [ -x "$keycmd" ]; then
    if ! reason=$("$keycmd" --check 2>&1); then
        log "no usable SOPS identity: ${reason:-unknown}"
        log "leaving the secrets alone"
        exit 0
    fi
elif [ ! -r "$key" ]; then
    log "no $key on this machine; leaving the secrets alone"
    exit 0
fi

sha256_of() {
    if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1"; else shasum -a 256 "$1"; fi | cut -d' ' -f1
}


want=$(sha256_of "$cipher")
state_line=$(cat "$state" 2>/dev/null || true)
have=
token_marker=
ssh_key_marker=
zellij_marker=
matcha_marker=
caldav_marker=
opencode_marker=
opencode_remote_marker=
opencode_assistant_marker=
if [ -n "$state_line" ]; then
    # <cipher sha> <token marker> <ssh key marker> <zellij marker> <matcha
    # marker> <opencode marker> <opencode remote marker> <assistant marker>
    # <caldav marker>; a missing marker forces a decrypt, so a state from an
    # older script still settles.
    read -r have token_marker ssh_key_marker zellij_marker matcha_marker opencode_marker opencode_remote_marker opencode_assistant_marker caldav_marker _rest <<EOF
$state_line
EOF
fi
# --prune has work to do even when the ciphertext is unchanged, so it never
# takes the satisfied path.
if ! $prune && [ "$want" = "$have" ]; then
    token_ok=no
    case $token_marker in
        "$pat_name:none") token_ok=yes ;;
        "$pat_name") [ -s "$token" ] && { chmod 600 "$token"; token_ok=yes; } ;;
    esac
    opencode_ok=no
    case $opencode_marker in
        yes) [ -s "$opencode_env" ] && { chmod 600 "$opencode_env"; opencode_ok=yes; } ;;
    esac
    opencode_remote_ok=no
    case $opencode_remote_marker in
        none) opencode_remote_ok=yes ;;
        yes) [ -s "$opencode_remote" ] && { chmod 600 "$opencode_remote"; opencode_remote_ok=yes; } ;;
    esac
    opencode_assistant_ok=no
    case $opencode_assistant_marker in
        none) opencode_assistant_ok=yes ;;
        yes) [ -s "$opencode_assistant" ] && { chmod 600 "$opencode_assistant"; opencode_assistant_ok=yes; } ;;
    esac
    ssh_key_ok=no
    case $ssh_key_marker in
        yes) [ -s "$ssh_key" ] && { chmod 600 "$ssh_key"; ssh_key_ok=yes; } ;;
    esac
    # none is the cipher having no token, which is not an error: the wrapper
    # says so when a machine asks it to attach.
    zellij_ok=no
    case $zellij_marker in
        none) zellij_ok=yes ;;
        yes) [ -s "$zellij_token" ] && { chmod 600 "$zellij_token"; zellij_ok=yes; } ;;
    esac
    matcha_ok=no
    case $matcha_marker in
        none) matcha_ok=yes ;;
        yes) [ -s "$matcha_pass" ] && { chmod 600 "$matcha_pass"; matcha_ok=yes; } ;;
    esac
    caldav_ok=no
    case $caldav_marker in
        none) caldav_ok=yes ;;
        yes) [ -s "$caldav_password" ] && { chmod 600 "$caldav_password"; caldav_ok=yes; } ;;
    esac
    if [ "$token_ok" = yes ] && [ "$ssh_key_ok" = yes ] \
            && [ "$zellij_ok" = yes ] && [ "$matcha_ok" = yes ] && [ "$caldav_ok" = yes ] \
            && [ "$opencode_ok" = yes ] \
            && [ "$opencode_remote_ok" = yes ] && [ "$opencode_assistant_ok" = yes ]; then
        exit 0
    fi
fi

if [ -x "$HOME/.local/bin/sops-age-key" ]; then
    : "${SOPS_AGE_KEY_CMD:=$HOME/.local/bin/sops-age-key}"
    export SOPS_AGE_KEY_CMD
fi

# Every reader in the cipher is a post-quantum recipient (sops-policy.py renders
# age1pq...), so the fido2 plugin has to derive that identity. Without this it
# asks on a TTY and defaults to X25519 when there is none, and the bootstrap's
# non-interactive decrypt fails with "incorrect identity for recipient block".
: "${FIDO2_HMAC_PQ:=1}"
export FIDO2_HMAC_PQ

tmp=$(mktemp) || { log "cannot create a temporary file"; exit 1; }
trap 'rm -f "$tmp"' EXIT HUP INT TERM
sops --decrypt --output-type dotenv "$cipher" >"$tmp" \
    || { log "sops could not decrypt $cipher"; exit 1; }

value_of() {
    v=$(sed -n "s/^${1}=//p" "$tmp" | head -n 1 | tr -d '\r')
    case $v in
        \"*\") v=${v#\"}; v=${v%\"} ;;
        \'*\') v=${v#\'}; v=${v%\'} ;;
    esac
    printf '%s' "$v"
}

neuralwatt=$(value_of NEURALWATT_API_KEY)
tinyfish=$(value_of TINYFISH_API_KEY)
# sops writes a multi-line dotenv value on one double-quoted line with \n
# escapes; ssh needs the real newlines back.
ssh_key_value=$(printf '%b' "$(value_of SMORTRESS_SSH_KEY)")
zellij_value=$(value_of ZELLIJ_WEB_TOKEN)
pat=$(value_of "$pat_name")
opencode_password=$(value_of OPENCODE_SERVICE_PASSWORD)
assistant_password=$(value_of OPENCODE_ASSISTANT_PASSWORD)

if [ -z "$neuralwatt" ] || [ -z "$tinyfish" ] || [ -z "$ssh_key_value" ]; then
    log "$cipher needs NEURALWATT_API_KEY, TINYFISH_API_KEY and SMORTRESS_SSH_KEY; leaving the secrets alone"
    exit 1
fi
# The auth file is JSON; anything outside a key's alphabet could inject fields.
case $neuralwatt in
    *[!A-Za-z0-9._-]*)
        log "NEURALWATT_API_KEY has unexpected characters; leaving the secrets alone"
        exit 1 ;;
esac

umask 077
write_private() {  # write_private <path> <line>...: atomic, mode 600
    f=$1
    shift
    mkdir -p "$(dirname "$f")"
    printf '%s\n' "$@" >"$f.tmp.$$"
    mv "$f.tmp.$$" "$f"
    chmod 600 "$f"
}

# OpenCode reads these as env vars: shell/env.sh exports them for a shell, and
# the shared service gets them from `opencode service set env`.
write_private "$opencode_env" "NEURALWATT_API_KEY=$neuralwatt" "TINYFISH_API_KEY=$tinyfish"
opencode_marker=yes
# The remote defaults authenticate as the owner; each wrapper reads its own file
# and hands it to the CLI as OPENCODE_PASSWORD.
opencode_remote_marker=none
if [ -n "$opencode_password" ]; then
    write_private "$opencode_remote" "$opencode_password"
    opencode_remote_marker=yes
elif $prune; then
    rm -f "$opencode_remote"
    log "$cipher has no OPENCODE_SERVICE_PASSWORD; removed $opencode_remote"
fi
# The coding and assistant servers take separate passwords; a missing assistant
# key never falls back to the coding one.
opencode_assistant_marker=none
if [ -n "$assistant_password" ]; then
    write_private "$opencode_assistant" "$assistant_password"
    opencode_assistant_marker=yes
elif $prune; then
    rm -f "$opencode_assistant"
    log "$cipher has no OPENCODE_ASSISTANT_PASSWORD; removed $opencode_assistant"
fi
write_private "$ssh_key" "$ssh_key_value"
ssh_key_marker=yes
zellij_marker=none
if [ -n "$zellij_value" ]; then
    write_private "$zellij_token" "$zellij_value"
    zellij_marker=yes
elif $prune; then
    rm -f "$zellij_token"
    log "$cipher has no ZELLIJ_WEB_TOKEN; removed $zellij_token"
fi

# One file for every account: matcha-pass picks its key out by name, and a
# cipher with no MATCHA_PASS_* key leaves no file behind.
matcha_marker=none
matcha_keys=
# matcha is a desktop app; a headless identity host has no config to read.
case ",${MISE_ENV-}," in
    *,desktop-linux,*) matcha_keys=$(sed -n 's/^\(MATCHA_PASS_[A-Za-z0-9_]*\)=.*/\1/p' "$tmp" | sort -u) ;;
esac
if [ -n "$matcha_keys" ]; then
    mkdir -p "$(dirname "$matcha_pass")"
    rm -f "$matcha_pass.tmp.$$"
    for matcha_key in $matcha_keys; do
        matcha_value=$(value_of "$matcha_key")
        [ -n "$matcha_value" ] || continue
        printf '%s=%s\n' "$matcha_key" "$matcha_value" >>"$matcha_pass.tmp.$$"
    done
    if [ -s "$matcha_pass.tmp.$$" ]; then
        mv "$matcha_pass.tmp.$$" "$matcha_pass"
        chmod 600 "$matcha_pass"
        matcha_marker=yes
    else
        rm -f "$matcha_pass.tmp.$$"
    fi
fi
if [ "$matcha_marker" = none ] && $prune; then
    rm -f "$matcha_pass"
    log "$cipher has no MATCHA_PASS_*; removed $matcha_pass"
fi

# Only the desktop has Noctalia; a headless identity host writes no credential.
caldav_marker=none
case ",${MISE_ENV-}," in
    *,desktop-linux,*)
        caldav_value=$(value_of FASTMAIL_CALENDAR_APP_PASSWORD)
        if [ -n "$caldav_value" ]; then
            write_private "$caldav_password" "$caldav_value"
            caldav_marker=yes
        elif $prune; then
            rm -f "$caldav_password"
            log "$cipher has no FASTMAIL_CALENDAR_APP_PASSWORD; removed $caldav_password"
        fi
        ;;
esac

token_marker=$pat_name:none
if [ -n "$pat" ]; then
    write_private "$token" "$pat"
    token_marker=$pat_name
elif $prune; then
    rm -f "$token"
    log "$cipher has no $pat_name; removed $token"
else
    log "$cipher has no $pat_name; leaving $token in place (--prune removes it)"
fi

mkdir -p "$(dirname "$state")"
printf '%s %s %s %s %s %s %s %s %s\n' "$want" "$token_marker" "$ssh_key_marker" "$zellij_marker" \
    "$matcha_marker" "$opencode_marker" "$opencode_remote_marker" "$opencode_assistant_marker" \
    "$caldav_marker" >"$state"
log "wrote the OpenCode provider keys, the two server passwords and the desktop credentials"
