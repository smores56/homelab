# agents

Non-owning group for the first-party machine-scope agent stack:

- `agent-egress` -- allowlist CONNECT egress proxy package and image.
- `agent-jmap` -- secret-free-at-rest Fastmail JMAP adapter package and image.
- `agent-runtime` -- shared Python 3.14 runtime image for agent workloads.
- `assistant` -- personal assistant OpenCode runtime image derived from
  `agent-runtime`.
- `data-plane` -- portable, service-independent collector libraries and tests, including the Fastmail IMAP mail stream and CalDAV calendar collectors.

Each child directory is a full unit with its own `unit.toml`, canonical slots and
unit documentation; `agent-runtime` and `assistant` are image-only contexts,
while the others carry application or library source, tests and images as
applicable. The agent topology and deployment are owned by the native Materia
`agent` component and the server docs, not by this group directory.

This directory is a group, not a unit: it is a non-owning, scope-homogeneous
container holding only these child units and this README. It has no `unit.toml`,
`mise.toml`, `pyproject.toml`, `state/`, tests or tasks, and all children share
`scope = "machine"`. Canonical unit IDs and task IDs are path-based, for example
`units/agents/agent-jmap` and `//units/agents/agent-jmap:test`. Cross-cutting
units (`homelab`, `platform`, `python-base`, `materia`, `secrets`, `tofu`,
`recovery`, `tooling`) stay flat under `units/`; group rules are stated once in
[`docs/conventions.md`](../../docs/conventions.md#groups-and-unit-identity).
