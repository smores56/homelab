# agent_media

The MCP sidecar that gives the sealed personal agent Immich albums, mail
folders and Sieve rules, and calendars, without handing it a credential.

## Why the credentials live here and not in the agent

The appliance agent (`units/materia/state/components/agent/agent-local.container`) has no
default route by design and mounts `/srv/photos` read-only. Immich needs an API
key and mail needs an app password; putting either in the agent's `config.json`
would sit it next to every tool the agent can reach. So the agent's MCP entry
names `http://agent-media:18010/mcp` with no header, and this
sidecar holds both credentials as Podman secrets mounted read-only at
`/run/secrets/agent-immich-api-key` and `/run/secrets/agent-thundermail-app-password`.

It joins `agent-local.network` to face the agent, `immich.network` for the
library API and `agent-collect.network` for the mail and calendar hosts. It
never joins `agent-egress.network`, and neither of the other two networks has a
route to it. The design is SDLC #1266.

## What exists today

The transport, the Immich album tools, the mail folder tools, the Sieve script
tools and the calendar tools. `POST /mcp` answers the MCP handshake
over JSON-RPC 2.0 (`initialize`, `ping`, `notifications/initialized`), lists the
enabled tools and calls them. A tool that is not enabled is refused as an
unknown tool, never as an empty success, and a tool that runs and fails is a
result with `isError` the model can read.

The album tools are `immich_album_list|create|rename|delete`,
`immich_album_add_asset|remove_asset` and `immich_asset_search`. Album delete
removes the album and keeps its assets; asset removal takes the asset out of
the album and leaves it in the library.

The mail folder tools are `mail_folder_list|create|rename|delete`, over IMAPS on
`mail.thundermail.com:993` with the same app password. INBOX and every folder the
server marks special-use (or that carries a system name such as Sent, Drafts,
Trash, Junk, Archive, Templates) is never renamed or deleted, and a delete is
refused while the folder holds messages or sub-folders. Folder names are ASCII:
carrying the modified UTF-7 spelling for a non-ASCII mailbox is a later task.
Every mutating call is audited as described under the state directory.

The calendar tools are `calendar_list|create|rename|delete` and
`calendar_event_list|create|update|delete`, over CalDAV with the same app password. The
configured URL (`https://mail.thundermail.com/dav/cal/`) is the discovery entry
point: the calendar home is the principal's `calendar-home-set`, which Stalwart
publishes as `/dav/cal/<account>/`, and the bare `/dav/cal/` is not a home. A calendar
delete needs it empty (no VEVENT, VTODO or VJOURNAL), refuses the scheduling
default -- discovered through the principal's scheduling inbox -- refuses the
delete outright when no default can be discovered, and refuses the last
remaining calendar. Events are `<uid>.ics` resources; an update or delete takes
an optional ETag, so a stale write is refused instead of overwriting, and an
update without one still requires the event to exist.

The Sieve tools are `sieve_script_list|get|put`, over ManageSieve on
`mail.thundermail.com:4190`, which is TLS from the first byte (no STARTTLS) with
SASL PLAIN on the same app password. `main` is the active script and includes
`managed` (`:optional`), `human-rules` and `agent-rules`; the agent writes only
`main` and `agent-rules`, and a write to either of the other two is refused by
name. `managed` is Stalwart's own script, generated from the account's managed
rules and reserved by the server; the operator provisions the other three once.
Every upload is compiled with `CHECKSCRIPT` first and an empty upload is
refused, so a syntax error or an empty body never reaches the server copy. A
`main` write is trusted to keep its includes: the agent owns that script. Every
upload refreshes the `sieve/` mirror before and after it: a pre-sync failure
refuses the write, and a post-sync failure is reported as `partial` and repaired
by the next mutation.

`GET /healthz` is the probe; every other route is a 404 or a 405 with a JSON
body. The stream half of streamable HTTP is not offered: the sidecar never sends
a server-initiated message, so `GET /mcp` is a 405.

## Run

```sh
python3 -m homelab.agent_media
```

`AGENT_MEDIA_HOST` defaults to `0.0.0.0`, which is the container's wildcard
address: the Quadlet publishes a loopback port, and a process bound to loopback
inside its own namespace would never see the DNATed traffic. `AGENT_MEDIA_PORT`
defaults to `18010` and a value that is not a TCP port is a startup error, not
a fallback.

`AGENT_MEDIA_ENABLED_TOOLS` is the explicit list (comma-separated); it is empty
by default, so a deployment that has not been reviewed for a tool cannot call
it. A name that is not registered is a startup error. The server's Quadlet
enables the seven album tools; an edited list reaches the process on restart, and
the change is reviewed here rather than in the agent's config.

`AGENT_MEDIA_STATE_DIR` defaults to `/var/lib/state/agent/media`. It holds
`audit.jsonl`, one line per mutating tool call naming the tool, its declared
targets and the outcome (`ok`, `failed`, or `partial` when the change landed
but its mirror could not be refreshed), and `sieve/` with a copy of every
Sieve script and an `active` file naming the active one. The sink is opened before the handler runs: a mutation
is refused when the directory is not writable, and a write that fails after the
change landed says so instead of inviting a retry. The directory is the
sidecar's state dataset; nothing else on the host reads it.

The two providers:

- Immich is `http://immich-server:2283` on `immich.network`.
- Thundermail is the mail and calendar host: IMAPS and submission on
  `mail.thundermail.com` (993/587), ManageSieve on 4190 over implicit TLS, and
  CalDAV at `https://mail.thundermail.com/dav/cal/`. The account is the
  provider's primary, `smores@thundermail.com`: a `sammohr.dev` alias is
  delivered mail, not a login.

The mail settings are `AGENT_MEDIA_MAIL_HOST` (`mail.thundermail.com`),
`AGENT_MEDIA_MAIL_PORT` (993), `AGENT_MEDIA_MAIL_USER`
(`smores@thundermail.com`) and `AGENT_MEDIA_MAIL_KEY_FILE`
(`/run/secrets/agent-thundermail-app-password`). The password is read per call;
a missing file is a tool error, so a revoked password turns the tools off
without touching any other client.

The Sieve settings are `AGENT_MEDIA_SIEVE_HOST`
(`mail.thundermail.com`), `AGENT_MEDIA_SIEVE_PORT` (4190),
`AGENT_MEDIA_SIEVE_USER` and `AGENT_MEDIA_SIEVE_KEY_FILE`, which default to the
same account and app password as mail.

The calendar settings are `AGENT_MEDIA_CALDAV_URL`
(`https://mail.thundermail.com/dav/cal/`), `AGENT_MEDIA_CALDAV_USER` and
`AGENT_MEDIA_CALDAV_KEY_FILE`, again the mail account and app password.

`AGENT_MEDIA_IMMICH_URL`
defaults to `http://immich-server:2283` and
`AGENT_MEDIA_IMMICH_KEY_FILE` to `/run/secrets/agent-immich-api-key`; the key is
read per call, so a rotation needs no restart, and a missing key is a tool error
rather than a startup failure.

## Tests

```sh
uv run --locked --all-packages pytest units/agent-media/tests
```
