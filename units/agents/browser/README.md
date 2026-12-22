# browser

Derived browser image for the Materia `agent` component's
`browser.container` (devtools CDP on loopback `127.0.0.1:9222`).

`image/Containerfile` derives from upstream `chromedp/headless-shell` and bakes
the Noto Sans CJK font package into the image, proving `fontconfig` sees it at
build time. The server bootc image installs no CJK font package and the browser
Quadlet mounts no host font directory; publishing this built image signs it and
updates it like the other application images.
