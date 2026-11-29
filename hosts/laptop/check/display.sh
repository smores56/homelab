# shellcheck shell=bash
# shellcheck disable=SC2016,SC2034,SC2154  # the driver's globals, and the single-quoted literals these greps match
#
# display: the DP EDID re-probe that keeps niri off 640x480.

# The dock's DP link can be up before its EDID reads, which leaves niri on
# 640x480 until the hub is re-plugged. The unit has to finish before greetd
# starts niri, and has to be a oneshot or that ordering is empty.
unit=rootfs/usr/lib/systemd/system/smorespro-dp-edid-reprobe.service
dropin=rootfs/usr/lib/systemd/system/greetd.service.d/10-dp-edid-reprobe.conf
if grep -qx 'ExecStart=/usr/libexec/smorespro/dp-edid-reprobe' "$unit" 2>/dev/null \
    && grep -qx 'Type=oneshot' "$unit" \
    && grep -qx 'Before=greetd.service' "$unit" \
    && grep -qx 'WantedBy=graphical.target' "$unit" \
    && ! grep -qE '^[A-Za-z]+=.*systemd-udev-settle' "$unit" \
    && grep -qx 'Wants=smorespro-dp-edid-reprobe.service' "$dropin" \
    && grep -qx 'After=smorespro-dp-edid-reprobe.service' "$dropin" \
    && grep -qE '^ +smorespro-dp-edid-reprobe\.service \\$' Containerfile; then
  ok "the DP EDID re-probe is a boot oneshot that greetd always waits for"
else
  bad "the DP EDID re-probe is a boot oneshot that greetd always waits for"
fi

# The script is the whole recovery: only a connector without a valid EDID is
# probed, and a probe that never works must fail the unit, not exit 0.
script=rootfs/usr/libexec/smorespro/dp-edid-reprobe
# shellcheck disable=SC2016 # the literal $connector must appear in the script
if [[ -x $script ]] \
    && grep -qF 'echo detect >"$connector/status"' "$script" \
    && grep -qx 'readonly edid_header=00ffffffffffff00' "$script" \
    && grep -qx 'exit 1' "$script"; then
  ok "the re-probe writes detect only without a valid EDID and fails loudly"
else
  bad "the re-probe writes detect only without a valid EDID and fails loudly"
fi
