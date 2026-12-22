COPY units/platform/state/greenboot/required.d/10-health.sh \
     /etc/greenboot/check/required.d/10-health.sh
COPY units/platform/state/greenboot/assertions.d/{{HOST}}/10-health.sh \
     /etc/greenboot/assertions.d/10-health.sh
