RUN set -eux; \
    test -x /usr/bin/semodule || { echo "semodule is missing from the base: the image could not bake its policy store (SDLC #1374)" >&2; exit 1; }; \
    test -x /usr/bin/semanage || { echo "semanage is missing from the base: the Materia scripts directory could not be labelled bin_t (SDLC #1374)" >&2; exit 1; }; \
    test ! -e /usr/etc/selinux || { echo "/usr/etc/selinux is a shipped store: bootc treats a /usr/etc default as undefined behaviour (SDLC #1374)" >&2; exit 1; }; \
    semodule -N -X 400 -i /usr/share/selinux/homelab/homelab.cil; \
    semanage fcontext -N -a -t bin_t '/var/lib/materia/scripts(/.*)?' || semanage fcontext -N -m -t bin_t '/var/lib/materia/scripts(/.*)?'; \
    semodule -N --refresh; \
    test -f /etc/selinux/targeted/policy/policy.35 || { echo "the image store has no compiled policy.35 after the refresh (SDLC #1374)" >&2; exit 1; }; \
    semodule -lfull | grep -E '^[[:space:]]*400[[:space:]]+homelab([[:space:]]|$)' >/dev/null || { echo "homelab is not installed at priority 400 in the image store (SDLC #1374)" >&2; exit 1; }; \
    semanage fcontext -l | awk '$1 == "/var/lib/materia/scripts(/.*)?" && $NF ~ /:bin_t:/ { found = 1 } END { exit !found }' || { echo "the Materia scripts directory is not labelled bin_t in the image store (SDLC #1374)" >&2; exit 1; }
