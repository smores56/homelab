# github-capture

Tiny custom image carrying the pinned Python runtime, git, git-lfs,
`python-github-backup` wheel and credential-isolating git/askpass shims. The
Materia `host-jobs` component runs `github-capture.service` weekly
(Saturday 21:00) to mirror the GitHub account into `/srv/github`; the dataset
owner's uid/gid travels with the container and no token enters argv or
`.git/config`.

Build and publish inputs are the catalog row `github-capture` in
`packages/control/src/homelab/control/inventory/_catalog.py` and the matching pins in
`hosts/shared/pins.env`.
