# The boot plane is rendered in the build context by the repository tooling
# from units/platform/state/systemd/units/ and this host's facts; the image
# receives the rendered unit files and needs no Python for the render.
COPY .rendered/systemd/ /usr/lib/systemd/system/
