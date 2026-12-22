# materia-runtime: the laptop controller installs executable scripts under
# /var/lib/materia/scripts and systemd runs them directly. /var inherits
# var_lib_t, which an enforcing host refuses to exec; label the tree bin_t in
# the image's policy store and assert the rule landed. The store is written
# through libsemanage's own tools with -N (no reload inside the build container),
# then refreshed; tmpfiles relabels the live tree at boot.
RUN set -eux; \
    test -x /usr/bin/semodule || { echo "semodule is missing from the base: the image could not bake its policy store" >&2; exit 1; }; \
    test -x /usr/bin/semanage || { echo "semanage is missing: the Materia scripts directory could not be labelled bin_t" >&2; exit 1; }; \
    test ! -e /usr/etc/selinux || { echo "/usr/etc/selinux is a shipped store: bootc treats a /usr/etc default as undefined behaviour" >&2; exit 1; }; \
    semanage fcontext -N -a -t bin_t '/var/lib/materia/scripts(/.*)?' || \
      semanage fcontext -N -m -t bin_t '/var/lib/materia/scripts(/.*)?'; \
    semodule -N --refresh; \
    test -f /etc/selinux/targeted/policy/policy.35 || { echo "the image has no compiled policy.35 after labelling the Materia scripts directory" >&2; exit 1; }; \
    semanage fcontext -l | awk '$1 == "/var/lib/materia/scripts(/.*)?" && $NF ~ /:bin_t:/ { found = 1 } END { exit !found }' || { echo "the Materia scripts directory is not labelled bin_t in the image store" >&2; exit 1; }
