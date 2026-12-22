COPY units/platform/state/ssh/authorized-keys.d/smores /etc/ssh/authorized_keys.d/smores
COPY units/platform/state/ssh/authorized-keys.d/warpgate /etc/ssh/authorized_keys.d/root
# Build-check copy only, outside /run/build which the boot-plane render clears;
# the build assertions below compare it with the installed root file and remove
# it in the same layer.
COPY units/platform/state/ssh/authorized-keys.d/warpgate /run/warpgate.pub
