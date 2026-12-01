# Pre-switch hooks

Every executable here runs, in filename order, before `deploy-update platform`
runs `bootc switch` -- the server and the edge both run that role. A hook that
exits non-zero stops the update: the switch is the first mutation, so a failed
hook leaves the host on its current deployment.

The directory contains no hooks in the tree. `#1106` adds the stale `/etc` Quadlet
retirement and shadow check here, before the reboot, because the generator has
already run for the current boot and will not reread a removed file afterwards.
