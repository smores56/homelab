#!/bin/sh
# Start the virtual display Firefox Sync needs, then become the browser.
#
# BrowserGlue only initializes the Sync service from the
# `browser-first-window-ready` observer, and `--headless` never fires it: the
# browser runs, opens Places and sits signed in, but Sync never starts (measured
# on Waterfox 6.7.9, 2026-12-04). Xvfb gives it a window no panel shows.
#
# The display number is fixed because the container is the only client and a
# restart gets a fresh namespace; `-nolisten tcp` keeps it off any socket. No
# authority file: nothing else can reach this display. `exec` makes the browser
# PID 1, so the container ends when it does.
set -eu
Xvfb :99 -screen 0 1280x1024x24 -nolisten tcp &
sleep 2
DISPLAY=:99
export DISPLAY
exec "$@"
