# Materia's scripts directory is relabelled bin_t at boot by the edge's
# tmpfiles fragment (`Z /var/lib/materia/scripts - - - -`). The edge image
# carries no baked SELinux policy store and no policycoreutils; local port
# labels and controller stores are server-image concerns.
