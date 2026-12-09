# shellcheck shell=bash
# shellcheck disable=SC2016,SC2034,SC2154  # helpers and globals come from the entrypoint
# The runtime image installs three package names and refuses every other
# name. Caddy is the loopback proxy in front of the Syncthing GUI (design #897,
# T1); git-core is the capture driver's own verifier, which asks git after every
# run whether each mirror is one. The tool itself runs in agent-runtime and
# carries its own git-lfs there (SDLC #1240). Everything else the image
# ships is a file -- a hash-pinned binary, a rootfs copy, a build-stage artifact --
# so any other package name would be the package layer this image keeps out. Graph and signature questions are answered by the GitHub API and bootc's
# own policy, which is why the discarded sudo-build stage's dnf run is not the
# image's.
#
# The last `FROM ${BASE_IMAGE}` is the image, and it may be named (`AS runtime`);
# the earlier one is a discarded build stage, so taking the first match -- or
# refusing to match a named stage -- looks for a package install in the wrong half
# of the file, or fails a correct edit.
runtime_stage_dnf() { # <containerfile> -- the dnf lines after the image's FROM
  local line
  line=$(grep -nE '^FROM \$\{BASE_IMAGE\}([[:space:]]+AS[[:space:]]+[A-Za-z0-9_.-]+)?[[:space:]]*$' "$1" |
    tail -n 1 | cut -d: -f1)
  [[ -n $line ]] || return 1
  awk -v start="$line" 'NR > start && /dnf/' "$1"
}
# The install is matched whole, not by the package name alone: `install caddy git`
# installs both, and any name this does not list is what it refuses. greenboot is
# listed because it is not a convenience: it owns boot_success/boot_counter and
# the after-boot rollback this host's upgrades depend on (SDLC #939).
runtime_installs_only_caddy() { # <containerfile>
  local dnf_lines line bad=0
  dnf_lines=$(runtime_stage_dnf "$1") || return 1
  while IFS= read -r line; do
    [[ $line == *[![:space:]]* ]] || continue
    case $line in
      # The one install, exactly as the Containerfile writes it.
      *'--setopt=install_weak_deps=False install caddy greenboot git-core;'*) ;;
      # The cleanup that follows it: removing the cache is not a second package.
      *'dnf5 clean all;'* | *'rm -rf /var/cache/dnf /var/cache/libdnf5'*) ;;
      *) bad=1 ;;
    esac
  done <<<"$dnf_lines"
  ((! bad))
}
check "the runtime stage installs only the proxy, git and boot's own packages" \
  runtime_installs_only_caddy hosts/server/Containerfile
stage_fixture=$(mktemp -d)
printf 'FROM ${BASE_IMAGE} AS sudo-build\nRUN dnf install -y git\nFROM ${BASE_IMAGE} AS runtime\nCOPY hosts/server/rootfs/ /\n' \
  >"$stage_fixture/Containerfile"
if runtime_installs_only_caddy "$stage_fixture/Containerfile"; then
  ok "a named final stage is still the runtime stage"
else
  bad "a named final stage is still the runtime stage"
fi
printf '    dnf5 -y --setopt=install_weak_deps=False install caddy greenboot git-core; \\\n' \
  >>"$stage_fixture/Containerfile"
if runtime_installs_only_caddy "$stage_fixture/Containerfile"; then
  ok "the runtime stage's three package names are accepted"
else
  bad "the runtime stage's own package set is accepted"
fi
# A name this list does not carry is what the guard exists to refuse, so the
# fixture uses one: `pam` is not a dependency of anything here, and adding it to
# the allowlist would be the package layer coming back.
printf '    dnf5 -y --setopt=install_weak_deps=False install caddy greenboot git-core pam; \\\n' \
  >>"$stage_fixture/Containerfile"
if runtime_installs_only_caddy "$stage_fixture/Containerfile"; then
  bad "an unlisted package name in the runtime stage is refused"
else
  ok "an unlisted package name in the runtime stage is refused"
fi
rm -rf "$stage_fixture"

# The publish split (SDLC #1234, T8): a change that can only reach the runtime
# plane rebuilds the extension, and a change that can change what boots rebuilds
# the image. scripts/check/publish-scope.sh is the one place that decides which a
# path is -- it derives both sets from this tree's Containerfile and payload
# manifest -- so this section asks it rather than re-deriving the globs here, and
# the whole tree is held to both workflows' filters in one pass.
if out=$(scripts/check/publish-scope.sh --host server --check 2>&1); then
  ok "the publish filters are the tree's boot contract and runtime plane"
else
  bad "the publish filters are the tree's boot contract and runtime plane"
  printf '%s\n' "$out" >&2
fi

# The deploy plane is boot contract by construction -- the update units, the
# counter, the host facts and the boot ciphertext are what a deploy switches to
# -- so a file it ships that the classifier calls neither (or runtime alone) is a
# deploy that would land on a host still running the previous build's copy,
# because the image is the only delivery for it.
deploy_files=()
while IFS= read -r file; do deploy_files+=("$file"); done < <(
  printf '%s\n' scripts/deploy-*.sh \
    hosts/server/rootfs/usr/share/homelab/deploy-units.txt \
    lib/systemd/units/platform-update.service.in lib/systemd/units/platform-update.timer.in \
    lib/systemd/units/sysext-update.service.in lib/systemd/units/sysext-update.timer.in \
    lib/systemd/units/sysext-boot.service.in \
    lib/systemd/units/boot-counter-arm.service.in lib/systemd/units/boot-counter.service.in \
    lib/systemd/units/boot-rw.service.in \
    lib/systemd/units/deploy-page@.service.in lib/hosts.d/server.env \
    secrets/boot.json
)
present=()
unpublished=
for file in "${deploy_files[@]}"; do
  if [[ -e $file ]]; then present+=("$file"); else unpublished+="$file(missing) "; fi
done
# One call for the whole set: the classifier prints `<scope>\t<path>` per path,
# and the paths it calls neither are the ones the deploy plane cannot ship.
while IFS=$'\t' read -r scope file; do
  case $scope in
    boot | both) ;;
    *) unpublished+="$file " ;;
  esac
done < <(scripts/check/publish-scope.sh --host server "${present[@]}" 2>/dev/null || true)
if [[ -n $unpublished ]]; then
  bad "every file the deploy plane ships is boot contract: $unpublished"
else
  ok "every file the deploy plane ships is boot contract"
fi

# Every timer this tree ships must be started, or it silently never fires. The
# platform plane's timer is rendered at build time and is not in this glob:
# scripts/check/plane-graph.sh holds it against the enable list instead.
#
# A timer the payload ships (SDLC #1239) is not in the image, so the image cannot
# enable it: the tmpfiles symlink below is what starts it once the extension has
# merged, and it is asserted there. A timer in neither place fails here.
for timer in hosts/server/units/systemd/*.timer; do
  unit=${timer#hosts/server/units/systemd/}
  if payload_ships "$sysext_manifest" "/usr/lib/systemd/system/$unit"; then
    continue
  fi
  pattern="^[[:space:]]*${unit//./\\.}([[:space:]]|;)"
  check "image enables $unit" grep -qE "$pattern" hosts/server/Containerfile
done

# A unit the payload ships is started the only way an image that does not ship it
# can start it: a tmpfiles symlink whose target is the /usr path the merge
# installs. The target is read from the unit's own [Install] section rather than
# assumed -- an `L` line pointing at the wrong target directory starts nothing --
# and a unit with no [Install] section is pulled in by another unit, so it needs
# no link of its own.
manifest_rows=$(tsv_rows "$sysext_manifest" 2) || bad "the payload manifest is well formed"
while IFS=$'\t' read -r source dest; do
  [[ -n $source ]] || continue
  case $dest in /usr/lib/systemd/system/*) ;; *) continue ;; esac
  unit=${dest#/usr/lib/systemd/system/}
  targets=$(sed -n 's/^WantedBy=//p' "$source" | tr ' ' '\n' | sed '/^$/d')
  if [[ -z $targets ]]; then
    ok "the payload ships $unit (started by another unit, not enabled)"
    continue
  fi
  for target in $targets; do
    check "the extension's symlink starts $unit" \
      grep -qxF "L /etc/systemd/system/$target.wants/$unit - - - - $dest" "$sysext_tmpfiles"
  done
done <<<"$manifest_rows"

# Serve topology (review finding G1 of design #748). The wallpaper library is the
# fourth core route and the only one that is not a loopback port: an absolute
# directory target on 443 makes Serve publish it as static files, and a client
# that carries no credential fetches it as `<tailnet>/wallpapers/`. The route
# therefore has to be declared here rather than in a runbook.
serve_script=hosts/server/scripts/tailscale-serve.sh
check "Serve declares the wallpaper library as static files" \
  has "serve --bg --https=443 --set-path=/wallpapers \"\$wallpapers\"" "$serve_script"
check "the wallpaper library is the dataset mount point" has 'WALLPAPERS_DIR:-/srv/wallpapers' "$serve_script"
# Declarative in this script is not declarative in tailscaled: a handler keeps
# answering after the declaration that made it is gone, so a port that a later
# version stops declaring -- the two host ports the edge read before it used the
# Services -- is turned off here or it lingers for good.
check "a port that left core_routes is turned off on the next run" \
  has 'serve --https="$port" off' "$serve_script"
# The same for the other map: a Service whose declaration is gone keeps its handler
# until something clears it, and `svc:agent-ui` answered a Caddy that no longer
# exists long after its Service left the tailnet. A host `off` cannot retire a
# Service, so the pin is on `clear` and on the index it is compared with.
check "a Service that left the declarations is cleared on the next run" \
  has 'serve clear "$name"' "$serve_script"
check "the Services reconcile reads the declared index" \
  has 'declared_services=(' "$serve_script"
if grep -qE -- '--set-path=/wallpapers[^ ]* .*off' "$serve_script"; then
  bad "pruning never removes the wallpaper route"
else
  ok "pruning never removes the wallpaper route"
fi
check "the Serve unit is ordered after the wallpapers dataset is ready" \
  grep -qE '^After=.*zfs-ready@raw-wallpapers\.service' hosts/server/units/systemd/tailscale-serve.service

# The web terminal (#954, #1058) is machine-owned but still a user unit: SELinux
# refuses a system service an exec into a home file, and every pane is the
# owner's shell. The extension ships the binary and the units; the image writes
# their wants links from tmpfiles and lingers the owner so the manager starts
# with no login.
zellij_unit=hosts/server/rootfs/usr/lib/systemd/user/zellij-web.service
check "the terminal unit execs the extension binary" \
  grep -qx 'ExecStart=/usr/bin/zellij web --ip 127.0.0.1 --port 8082' "$zellij_unit"
check "the terminal pane finds the owner's shell through the shims" \
  grep -q '%h/.local/share/mise/shims' "$zellij_unit"
check "the terminal unit execs no home path" \
  bash -c '! grep -E "^Exec(Start|StartPost)=" "$1" | grep -qE "%h/|/home/|\$HOME"' _ "$zellij_unit"
missing=''
for unit in zellij-web.service zellij-main.service zellij-main.timer; do
  payload_ships hosts/server/sysext/payload.tsv "/usr/lib/systemd/user/$unit" ||
    missing+="$unit "
done
if [[ -z $missing ]]; then
  ok "the extension ships the terminal user units"
else
  bad "the extension ships the terminal user units" "missing: $missing"
fi
missing=''
for link in default.target.wants/zellij-web.service timers.target.wants/zellij-main.timer; do
  grep -qF "L /etc/systemd/user/$link" \
    hosts/server/rootfs/etc/tmpfiles.d/homelab.conf || missing+="$link "
done
if [[ -z $missing ]]; then
  ok "the image writes the terminal wants links from tmpfiles"
else
  bad "the image writes the terminal wants links from tmpfiles" "missing: $missing"
fi
check "the image enables no terminal unit at build time" \
  bash -c '! grep -qE "systemctl --global enable zellij-" "$1"' _ hosts/server/Containerfile
check "the terminal unit pins the owner" \
  grep -qx 'ConditionUser=smores' "$zellij_unit"
check "the pinned owner is the one the image lingers" \
  bash -c 'u=$(sed -n "s/^ConditionUser=//p" "$1"); grep -qx "f /var/lib/systemd/linger/$u 0644 root root -" "$2"' \
  _ "$zellij_unit" hosts/server/rootfs/etc/tmpfiles.d/homelab.conf
check "the image lingers the owner so the terminal starts at boot" \
  has 'f /var/lib/systemd/linger/smores 0644 root root -' hosts/server/rootfs/etc/tmpfiles.d/homelab.conf
if [[ -e hosts/server/units/systemd/zellij-web.service ]]; then
  bad "the terminal has no system unit"
else
  ok "the terminal has no system unit"
fi

# The phone app's OpenCode server (runbook §7.3) is the owner's too, but its
# binary is deliberately not a shipped artifact: the operator installs it with
# OpenCode's curl installer, which is also the upgrade path, and the unit skips
# a host that has not run it. What the tree can hold is the unit shape and the
# enablement the image writes for it.
opencode_unit=hosts/server/rootfs/usr/lib/systemd/user/opencode.service
opencode_update=hosts/server/rootfs/usr/lib/systemd/user/opencode-update.service
opencode_timer=hosts/server/rootfs/usr/lib/systemd/user/opencode-update.timer
check "the OpenCode unit runs the owner's installed server" \
  grep -qx "ExecStart=/bin/sh -c 'exec %h/.opencode/bin/opencode serve --service'" "$opencode_unit"
check "the OpenCode unit pins the owner" \
  grep -qx 'ConditionUser=smores' "$opencode_unit"
check "the OpenCode unit skips a host that has not run the installer" \
  grep -qx 'ConditionPathExists=%h/.opencode/bin/opencode' "$opencode_unit"
check "the OpenCode unit resolves the owner's tools through the shims" \
  grep -q '%h/.local/share/mise/shims' "$opencode_unit"
check "the OpenCode update service is the installer's own upgrade" \
  grep -qx "ExecStart=-/bin/sh -c 'exec %h/.opencode/bin/opencode upgrade --method curl'" "$opencode_update"
check "the OpenCode update timer fires weekly" \
  grep -qx 'OnCalendar=Sun \*-\*-\* 04:00:00' "$opencode_timer"
check "the OpenCode update timer pins the owner" \
  grep -qx 'ConditionUser=smores' "$opencode_timer"
missing=''
for unit in opencode.service opencode-update.service opencode-update.timer; do
  payload_ships hosts/server/sysext/payload.tsv "/usr/lib/systemd/user/$unit" ||
    missing+="$unit "
done
if [[ -z $missing ]]; then
  ok "the extension ships the OpenCode user units"
else
  bad "the extension ships the OpenCode user units" "missing: $missing"
fi
missing=''
for link in default.target.wants/opencode.service timers.target.wants/opencode-update.timer; do
  grep -qF "L /etc/systemd/user/$link" \
    hosts/server/rootfs/etc/tmpfiles.d/homelab.conf || missing+="$link "
done
if [[ -z $missing ]]; then
  ok "the image writes the OpenCode wants links from tmpfiles"
else
  bad "the image writes the OpenCode wants links from tmpfiles" "missing: $missing"
fi

# The web terminal's panes have no session of their own to forward an agent, so
# the touch factor needs a stable name for whatever sshd last published.
agent_sock=hosts/server/rootfs/usr/libexec/ssh-agent-sock
check "the agent socket publisher is shipped executable" test -x "$agent_sock"
check "the agent socket publisher lives under the user runtime dir" \
  grep -q 'XDG_RUNTIME_DIR' "$agent_sock"
check "the agent socket publisher is handed the directory, not a home path" \
  grep -qx 'Environment=AGENT_DIR=%h/.ssh/agent' \
  hosts/server/rootfs/usr/lib/systemd/user/ssh-agent-sock.service
check "the terminal pane gets the stable agent path" \
  grep -qx 'Environment=SSH_AUTH_SOCK=%t/agent-forwarded' "$zellij_unit"
check "the agent path unit watches the directory sshd fills" \
  grep -qx 'PathChanged=%h/.ssh/agent' \
  hosts/server/rootfs/usr/lib/systemd/user/ssh-agent-sock.path
check "the agent path unit is enabled globally" \
  grep -q 'systemctl --global enable ssh-agent-sock.path' hosts/server/Containerfile

# shellcheck source=quadlet-images.sh disable=SC1091
source scripts/quadlet-images.sh
# A table entry is used either as a Quadlet's Image= or as an argument of a
# hand-written unit that runs podman itself (the collectors), and both name the
# signed mirror at its floating tag, never a digest (SDLC #1282). The mirror moves
# `:latest` in our namespace when the row's upstream hold moves, and the run that
# picks it up is `AutoUpdate=registry` in the Quadlet or `--pull=always` on the
# podman command line -- without one of those the tag is resolved once and a
# published image never reaches this host.
#
# A hand-written unit names its image one of two ways: on its own continuation
# line of a `podman run`, or once, in an `Environment=<NAME>_IMAGE=...` the
# program behind the unit then names as a variable -- the collectors since
# SDLC #1021, the Restic driver since SDLC #1234. Both are anchored matches: a
# comment that mentions the reference is not a run, and a variable is not a
# digest nobody defined. The search reads the tree's units, not the image's
# installed tree, so a unit the payload ships (SDLC #1241) is read the same way:
# its source file is still where the reference is named.
for name in $(app_image_names); do
  ref=$(app_image_ref "$name")
  pattern="^[[:space:]]+$(printf '%s' "$ref" | sed 's/\./\\./g')[[:space:]]+\\\\$"
  defined="^Environment=[A-Z][A-Z0-9_]*_IMAGE=$(printf '%s' "$ref" | sed 's/\./\\./g')$"
  if grep -qF -- "Image=$ref" hosts/server/units/quadlet/*.container ||
    grep -qE "$pattern" hosts/server/units/systemd/*.service hosts/server/units/systemd/*.service.d/*.conf ||
    grep -qE "$defined" hosts/server/units/systemd/*.service; then
    ok "$name runs the signed mirror at :latest"
  else
    bad "$name runs the signed mirror at :latest"
  fi
done
# The other half: a Quadlet that names a floating tag and does not ask Podman to
# re-resolve it starts whatever the last deploy left locally and never an update.
quadlet_autoupdates() { # quadlet
  grep -qxF 'AutoUpdate=registry' "$1"
}
for quadlet in hosts/server/units/quadlet/*.container; do
  if ! grep -qE '^Image=ghcr\.io/smores56/homelab-platform/' "$quadlet"; then
    bad "$quadlet names our namespace's image"
    continue
  fi
  if quadlet_autoupdates "$quadlet"; then
    ok "$quadlet re-resolves its tag"
  else
    bad "$quadlet re-resolves its tag"
  fi
done
autoupdate_fixture=$(mktemp -d)
printf '[Container]\nImage=ghcr.io/smores56/homelab-platform/x:latest\n' >"$autoupdate_fixture/x.container"
if quadlet_autoupdates "$autoupdate_fixture/x.container"; then
  bad "a Quadlet without AutoUpdate=registry is refused"
else
  ok "a Quadlet without AutoUpdate=registry is refused"
fi
rm -rf "$autoupdate_fixture"
# Agent deployments (#711). The hosted proxy is the one program that holds a
# provider credential, so the checks that matter are that it is the program its
# own image ships, that its upstream cannot be moved at runtime, and that the GPU
# device is declared with the SELinux type the driver needs.
check "the runtime image installs the agent proxy" \
  has 'apps/agent_proxy/proxy.py /usr/libexec/apps/agent_proxy/proxy.py' images/agent-runtime/Containerfile
check "the runtime image installs the shared proxy core" \
  has 'apps/_shared/proxy_core.py /usr/libexec/apps/_shared/proxy_core.py' images/agent-runtime/Containerfile
check "the runtime image makes the agent proxy executable" \
  has 'chmod 0755 /usr/libexec/apps/agent_proxy/proxy.py' images/agent-runtime/Containerfile
# `COPY hosts/server/rootfs/ /` is what puts these in the image, so a template that is
# missing from the tree is missing from the image.
check "image rootfs carries the agent config templates" \
  test -s hosts/server/rootfs/usr/share/homelab/agent/local-config.json -a -s hosts/server/rootfs/usr/share/homelab/agent/general-config.json
for template in local-config.json general-config.json; do
  # The image ships them through `COPY hosts/server/rootfs/ /`, so a template that is not
  # tracked here is not in the image either.
  check "the agent template $template exists" test -s "hosts/server/rootfs/usr/share/homelab/agent/$template"
  # The proxy holds the only hosted credential and the local model authenticates
  # nothing, so a template that names any key but the placeholder is a leak.
  if jq -e '[.providers[]?.apiKey // "none"] | all(. == "none")' \
    "hosts/server/rootfs/usr/share/homelab/agent/$template" >/dev/null; then
    ok "the agent template $template carries no real api key"
  else
    bad "the agent template $template carries no real api key"
  fi
done
# The search-key boundary: the agent names the local proxy, the proxy names the
# pinned upstream, and nothing but the proxy unit holds the key.
check "the tinyfish image installs the proxy" \
  has 'apps/tinyfish_proxy/proxy.py /app/apps/tinyfish_proxy/proxy.py' apps/tinyfish_proxy/image/Containerfile
check "the tinyfish image installs the shared proxy core" \
  has 'apps/_shared/proxy_core.py /app/apps/_shared/proxy_core.py' apps/tinyfish_proxy/image/Containerfile
check "the tinyfish proxy pins its upstream" \
  has 'UPSTREAM_HOST = "agent.tinyfish.ai"' apps/tinyfish_proxy/proxy.py
check "the tinyfish proxy serves the MCP path only" \
  has 'UPSTREAM_PATH = "/mcp"' apps/tinyfish_proxy/proxy.py
if grep -qE 'environ\[.*(UPSTREAM|HOST)|os\.environ\.get\("TINYFISH_PROXY_UPSTREAM' apps/tinyfish_proxy/proxy.py; then
  bad "the tinyfish proxy's upstream is not configurable at runtime"
else
  ok "the tinyfish proxy's upstream is not configurable at runtime"
fi
check "the personal config names the media sidecar" \
  jq -e '.tools.mcp_servers["agent-media"].url == "http://agent-media:18010/mcp"' \
  hosts/server/rootfs/usr/share/homelab/agent/local-config.json
if jq -e '.tools.mcp_servers["agent-media"]' \
  hosts/server/rootfs/usr/share/homelab/agent/general-config.json >/dev/null 2>&1; then
  bad "the general config never names the media sidecar"
else
  ok "the general config never names the media sidecar"
fi
check "the sidecar's config and Quadlet name the same tools" \
  [ "$(jq -r '.tools.mcp_servers["agent-media"].enabled_tools | join(",")' \
    hosts/server/rootfs/usr/share/homelab/agent/local-config.json)" = \
  "$(sed -n 's/^Environment=AGENT_MEDIA_ENABLED_TOOLS=//p' hosts/server/units/quadlet/agent-media.container)" ]
for template in local-config.json general-config.json; do
  check "the $template names the tinyfish proxy, not the provider" \
    grep -qF 'http://tinyfish-proxy:18009/mcp' "hosts/server/rootfs/usr/share/homelab/agent/$template"
  if grep -qF 'agent.tinyfish.ai' "hosts/server/rootfs/usr/share/homelab/agent/$template"; then
    bad "the $template never names the tinyfish upstream"
  else
    ok "the $template never names the tinyfish upstream"
  fi
  check "the $template routes web tools through the MCP server" \
    jq -e '.tools.web.enable == false and (.tools.mcp_servers.tinyfish.enabled_tools | index("fetch_content"))' \
    "hosts/server/rootfs/usr/share/homelab/agent/$template"
done
key_mentioning=$(grep -l 'tinyfish-api-key' hosts/server/units/quadlet/*.container "${agent_templates[@]}" 2>/dev/null |
  sort | paste -sd' ')
if [[ $key_mentioning == hosts/server/units/quadlet/tinyfish-proxy.container ]]; then
  ok "only the tinyfish proxy names the search key"
else
  bad "only the tinyfish proxy names the search key" "${key_mentioning:-none}"
fi
check "the proxy pins its upstream as a constant" has 'UPSTREAM_HOST = "api.neuralwatt.com"' apps/agent_proxy/proxy.py
# A runtime knob for the host would be the same hole as a request field.
if grep -qE 'environ\[.*(UPSTREAM|PROVIDER)' apps/agent_proxy/proxy.py ||
  grep -qE 'os\.environ\.get\("AGENT_PROXY_UPSTREAM' apps/agent_proxy/proxy.py; then
  bad "the proxy's upstream is not configurable at runtime"
else
  ok "the proxy's upstream is not configurable at runtime"
fi
check "the proxy reads its key from a file" has 'DEFAULT_KEY_FILE = "/run/secrets/agent-hosted-key"' apps/agent_proxy/proxy.py
check "the model container requires the CDI spec unit" \
  grep -qE '^Requires=.*nvidia-cdi\.service' hosts/server/units/quadlet/agent-model.container
check "the model container is ordered after the CDI spec unit" \
  grep -qE '^After=.*nvidia-cdi\.service' hosts/server/units/quadlet/agent-model.container
check "the CDI unit runs the documented command" \
  has 'nvidia-ctk cdi generate --output=/etc/cdi/nvidia.yaml' hosts/server/units/systemd/nvidia-cdi.service
for unit in nvidia-cdi.service selinux-nvidia-map.service; do
  check "image enables $unit" has "$unit" hosts/server/Containerfile
done
# shellcheck disable=SC2016  # the matched text is a line of the seed script
probe "agent config seeding is idempotent" grep -qF 'cp -n "$template" "$config"' hosts/server/scripts/agent-config-seed.sh
# The hledger projection's account mapping is seeded from the image the same way,
# so the template is what an operator's copy starts from and must ship with it.
check "image rootfs carries the hledger account mapping" \
  test -s hosts/server/rootfs/usr/share/homelab/agent/hledger-accounts.json
# shellcheck disable=SC2016  # the matched text is a line of the seed script
probe "the hledger mapping is seeded once and never overwritten" \
  grep -qF 'cp -n "$template_dir/hledger-accounts.json"' hosts/server/scripts/agent-config-seed.sh
# The seed work moved from an ExecStart one-liner into the script, because splicing
# a token into a YAML file from a unit line would put it in the process table. The
# script is the runtime image's and the unit that runs it rides the extension
# (SDLC #1241), so this image installs neither.
check "the runtime image installs the seed script" \
  has 'hosts/server/scripts/agent-config-seed.sh /usr/libexec/agent-config-seed' images/agent-runtime/Containerfile
check "the seed quadlet runs the installed script" \
  has 'Entrypoint=/usr/libexec/agent-config-seed' hosts/server/units/quadlet/agent-config.container

# The collectors and the hosted proxy live in the agent-runtime image
# (images/agent-runtime/Containerfile, publish-images.yml),
# not here: this image must carry no copy of them, which is what keeps an agent-code
# change off the OS rebuild path. The units import them from the image and mount
# nothing from the host, so there is no second copy to drift.
for path in 'apps/agent_proxy' 'apps/_shared' \
  'lib/python/data_plane' '/usr/lib/data-plane' '/usr/libexec/apps/agent_proxy'; do
  check "the host image ships no $path" lacks "$path" hosts/server/Containerfile
done
check "the proxy unit mounts no host copy of its program" \
  lacks 'Volume=/usr/libexec/apps/agent_proxy' hosts/server/units/quadlet/agent-proxy.container
for unit in hosts/server/units/systemd/agent-collect@.service \
  hosts/server/units/systemd/agent-collect@sync.service.d/10-collect.conf; do
  check "$unit mounts no host copy of the tree" lacks '--volume /usr/lib/data-plane' "$unit"
done
check "the runtime image installs the facade libraries" \
  has 'lib/python/data_plane/collectors/ /usr/lib/data-plane/python/data_plane/collectors/' \
  images/agent-runtime/Containerfile
check "the runtime image installs the proxy" \
  has 'apps/agent_proxy/proxy.py /usr/libexec/apps/agent_proxy/proxy.py' images/agent-runtime/Containerfile
check "the runtime image installs the shared proxy core" \
  has 'apps/_shared/proxy_core.py /usr/libexec/apps/_shared/proxy_core.py' images/agent-runtime/Containerfile
# The suite sits beside the code it tests (#1081), so one COPY of a tree that
# contains it is enough to ship it. The image must copy no test tree at all.
if grep -qE '^COPY.*/tests' images/agent-runtime/Containerfile; then
  bad "the runtime image ships no test suite"
else
  ok "the runtime image ships no test suite"
fi
check "the browsing gate's proxy ships in the extension" \
  payload_ships "$sysext_manifest" '/usr/share/containers/systemd/agent-egress-proxy.container'
check "Syncthing's sync port is permitted on the tailscale zone" \
  has '<port port="22000" protocol="tcp"/>' hosts/server/rootfs/etc/firewalld/zones/tailscale.xml
check "Syncthing's QUIC port is permitted on the tailscale zone" \
  has '<port port="22000" protocol="udp"/>' hosts/server/rootfs/etc/firewalld/zones/tailscale.xml
# The public edge (design #725) proxies the `svc:immich` and `svc:opds` Services,
# so it needs no port of its own and the zone is Syncthing's two. A `<port>` no
# route stands behind is an opening on the tailnet zone that nothing would
# notice, so the set is pinned whole rather than one retired entry at a time.
# Nothing answers an inbound deploy, so no port for one may come back (#1018).
zone_ports=$(grep -oE '<port port="[0-9]+" protocol="[a-z]+"/>' \
  hosts/server/rootfs/etc/firewalld/zones/tailscale.xml | tr '\n' ' ')
if [[ $zone_ports == '<port port="22000" protocol="tcp"/> <port port="22000" protocol="udp"/> ' ]]; then
  ok "the tailscale zone opens only Syncthing's two ports"
else
  bad "the tailscale zone opens only Syncthing's two ports" "$zone_ports"
fi

check "the image ships no per-uid manager drop-in" lacks 'user@1001.service.d' hosts/server/Containerfile
check "the image ships no per-uid slice drop-in" lacks 'user-1001.slice.d' hosts/server/Containerfile
check "the cache quota finishes before a user manager can start" \
  grep -q '^Before=.*systemd-logind.service' hosts/server/units/systemd/cache-quota.service

# The COPY-coverage half of the publish split is scripts/check/publish-scope.sh's
# above: it derives the image's set from these same COPY lines, subtracts the
# payload rows the build prunes back out, and fails in both directions -- a tree
# the Containerfile copies and the filter does not name (the data plane was absent
# once, and a collector fix merged without ever being built), and a tree the
# filter names and the build does not read (how `apps/**` made every app commit
# reboot the host).

# A COPY source that no longer exists fails the image build, and nothing else in
# this gate reads the line: a deleted file left in the block is invisible here
# and fatal in the publish job. Only relative tokens are sources; the
# destination is absolute, and a `--from=` stage's paths belong to another
# image layer.
copy_sources_exist() { # <containerfile>
  local src bad=0
  while IFS= read -r src; do
    [[ -n $src ]] || continue
    if [[ ! -e $src ]]; then
      printf 'COPY source does not exist: %s\n' "$src" >&2
      bad=1
    fi
  done < <(awk '/^COPY /{f=1} f{print} f && !/\\$/{f=0}' "$1" |
    grep -v -- '--from=' |
    tr " \t\\" "\n" |
    grep -E '^(scripts|hosts|lib|secrets|images)/' |
    sort -u)
  return "$bad"
}
check "every COPY source in the server Containerfile exists" copy_sources_exist hosts/server/Containerfile
check "every COPY source in the edge Containerfile exists" copy_sources_exist hosts/edge/Containerfile

# Repository-wide CI rules that new files must not evade.
probe "workflow actions are SHA-pinned" scripts/check/action-pins.sh
probe "PR workflows hold no secrets" scripts/check/pr-secret-boundary.sh
# The boot verdict is its own list (SDLC #1378, T3). greenboot-units.txt names
# only the image-owned units: a data fault must not spend the boot counter,
# because a rollback boots into the same LUKS or pool failure until the counter
# runs out. A unit that Requires= a data unit is in the same position. The two
# lists must therefore differ by exactly that set, so a unit that silently
# leaves one of them fails here.
greenboot_units=hosts/server/rootfs/usr/share/homelab/greenboot-units.txt
deploy_units=hosts/server/rootfs/usr/share/homelab/deploy-units.txt
verdict_data_units=(sops-decrypt.service crypttab-fix.service data-init.service
  zpool.service zfs-ready@state.service quadlet-secrets.service
  user-password.service)
if [[ ! -r $greenboot_units ]]; then
  bad "the boot verdict has a list: $greenboot_units is missing"
else
  subset=1
  while IFS= read -r unit; do
    case $unit in '' | '#'*) continue ;; esac
    grep -qxF -- "$unit" "$deploy_units" || subset=0
  done <"$greenboot_units"
  if ((subset)); then
    ok "the required units are a subset of the deploy wait list"
  else
    bad "greenboot-units.txt names a unit deploy-units.txt does not"
  fi
  expected=$(printf '%s\n' "${verdict_data_units[@]}" | LC_ALL=C sort)
  difference=$(
    comm -13 \
      <(grep -vE '^[[:space:]]*(#|$)' "$greenboot_units" | LC_ALL=C sort) \
      <(grep -vE '^[[:space:]]*(#|$)' "$deploy_units" | LC_ALL=C sort)
  )
  if [[ $difference == "$expected" ]]; then
    ok "the boot counter judges no data unit and no unit that requires one"
  else
    bad "the two verdict lists differ by something other than the data set: $(printf '%s ' "$difference")"
  fi
fi

if ((fail)); then
  echo "server image static checks failed" >&2
  exit 1
fi
echo "server image static checks passed"
