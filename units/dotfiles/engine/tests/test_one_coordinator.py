"""Static contracts for the one-coordinator OpenCode plugin.

Runtime behavior is proved in scratch OpenCode scenarios; this suite holds the
deterministic static checks named by design:opencode-coordinator.
"""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

PLUGIN_REL = Path("units/dotfiles/common/state/home/.config/opencode/plugins/one-coordinator")
DOTFILES_TOML_REL = Path("units/dotfiles/engine/state/global/conf.d/dotfiles.toml")
OPENCODE_CONFIG_REL = Path("units/dotfiles/common/state/home/.config/opencode/opencode.json")


def plugin_dir(repo_root: Path) -> Path:
    return repo_root / PLUGIN_REL


def plugin_text(repo_root: Path, relative: str) -> str:
    return (plugin_dir(repo_root) / relative).read_text(encoding="utf-8")


def test_state_rpc_scaffold_and_rpc_registration(repo_root: Path) -> None:
    plugin = plugin_dir(repo_root)
    for relative in ("index.ts", "rpc.ts", "lib/state.ts"):
        assert (plugin / relative).is_file(), relative
    index = plugin_text(repo_root, "index.ts")
    assert re.search(r"ctx\.rpc\.register", index)
    rpc = plugin_text(repo_root, "rpc.ts")
    assert "Rpc.define" in rpc
    assert 'id: "one-coordinator"' in rpc
    assert "snapshot:" in rpc and "setCoordinator:" in rpc
    assert "changed:" in rpc and "invalid_target" in rpc


def test_state_is_plugin_storage_only(repo_root: Path) -> None:
    state = plugin_text(repo_root, "lib/state.ts")
    assert re.search(r"ctx\.storage", state)
    assert "STATE_KEY" in state and "one-coordinator.state" in state
    assert "report:" in state and "reportKey" in state
    assert "withStateMutation" in state
    # No repository or home-directory state file APIs in the plugin source.
    plugin = plugin_dir(repo_root)
    for path in plugin.rglob("*.ts"):
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"writeFile|appendFile|mkdir|createWriteStream|rename\(", text), path


def test_snapshot_is_preview_only(repo_root: Path) -> None:
    state = plugin_text(repo_root, "lib/state.ts")
    assert "buildSnapshot" in state
    assert "buildSnapshot" in plugin_text(repo_root, "lib/runtime.ts")
    snapshot_body = state.split("export function buildSnapshot", 1)[1].split(
        "export function isMissingSessionError", 1
    )[0]
    assert "body:" not in snapshot_body
    assert "reportBody:" not in snapshot_body
    assert "readReportBody" not in snapshot_body


def test_coordinator_target_validation_wiring(repo_root: Path) -> None:
    runtime = plugin_text(repo_root, "lib/runtime.ts")
    assert "validateCoordinatorTarget" in runtime
    assert "isWorkerSession" in runtime
    assert "isUsableCoordinatorSession" in runtime
    assert "reconcileCoordinatorPointer" in runtime
    assert "Session not found" in runtime
    assert "archived" in runtime
    assert "worker session" in runtime


def test_task_ledger_tools_are_gated_and_bounded(repo_root: Path) -> None:
    tools = plugin_text(repo_root, "lib/tools.ts")
    for tool in ("add_task", "list_tasks", "finish_task"):
        assert f'name: "{tool}"' in tools
    assert "assertCoordinator" in tools
    assert "withCoordinatorMutation" in tools
    assert "workerActivity" in tools
    assert "waiting-permission" in tools and "waiting-question" in tools
    assert "never deletes a session" in tools
    index = plugin_text(repo_root, "index.ts")
    assert "registerTools" in index


def test_delegate_workers_use_canonical_locks_permissions_and_bounded_prompts(
    repo_root: Path,
) -> None:
    tools = plugin_text(repo_root, "lib/tools.ts")
    for tool in ("delegate", "follow_up"):
        assert f'name: "{tool}"' in tools
    assert "canonicalExistingDirectory" in tools
    assert "pathsOverlap" in tools
    assert "workerPermissions" in tools
    assert 'action: "edit", resource: "*", effect: "ask"' in tools
    assert 'action: "shell", resource: "*", effect: "ask"' in tools
    assert 'action: "edit", resource: "*", effect: "deny"' in tools
    assert 'action: "shell", resource: "*", effect: "deny"' in tools
    assert "external_directory" in tools
    assert "location: { directory }" in tools
    assert "permissions: workerPermissions(mode)" in tools
    assert 'agent: mode === "write" ? "build" : "explore"' in tools
    assert "buildWorkerPrompt" in tools and "buildFollowUpPrompt" in tools
    assert "LIMITS.workerPrompt" in tools and "LIMITS.followUp" in tools
    assert "seenMessageIDs" in tools
    assert 'observed.set(workerSessionID, "busy")' in tools
    # The worker prompt must not reference global brief, other tasks or report text.
    prompt_section = tools.split("export function buildWorkerPrompt", 1)[1].split(
        "export function buildFollowUpPrompt", 1
    )[0]
    for forbidden in ("state.brief", "draft.brief", "state.tasks", "report.text", "preview"):
        assert forbidden not in prompt_section


def test_brief_and_note_tools_are_bounded_and_gated(repo_root: Path) -> None:
    tools = plugin_text(repo_root, "lib/tools.ts")
    for tool in ("set_brief", "remember", "recall", "forget"):
        assert f'name: "{tool}"' in tools
    assert "LIMITS.briefField" in tools and "LIMITS.briefListItems" in tools
    assert (
        "LIMITS.noteTitle" in tools and "LIMITS.noteText" in tools and "LIMITS.noteSource" in tools
    )
    assert "LIMITS.recallResults" in tools and "LIMITS.recallQuery" in tools
    assert "nextNoteID" in tools and "findNote" in tools
    assert "Updates only supplied fields" in tools
    recall_section = tools.split('name: "recall"', 1)[1].split('name: "forget"', 1)[0]
    assert "toLowerCase" in recall_section and "truncated" in recall_section
    forget_section = tools.split('name: "forget"', 1)[1]
    assert "Note not found" in forget_section


def test_active_block_hook_is_per_request_coordinator_only_and_bounded(repo_root: Path) -> None:
    context = plugin_text(repo_root, "lib/context.ts")
    assert re.search(r'session\.hook\("context"', context)
    assert "coordinatorSessionID !== event.sessionID" in context
    assert "buildActiveBlock" in context
    assert "event.system.push" in context
    assert "instructions.entry" not in context
    assert "compaction" not in context or "never" in context.lower()
    block_section = context.split("export function buildActiveBlock", 1)[1].split(
        "function isCoordinatorBlock", 1
    )[0]
    assert 'context key="coordinator.active"' in context
    assert "OPEN_TAG" in block_section
    assert "UNTRUSTED evidence" in context and "GUIDANCE" in block_section
    assert "LIMITS.activeBlock" in block_section
    assert (
        "list_tasks" in block_section
        and "recall" in block_section
        and "read_report" in block_section
    )
    for forbidden in ("report.preview", "note.text", "task.brief", "transcript"):
        assert forbidden not in block_section
    index = plugin_text(repo_root, "index.ts")
    assert "registerContextHook" in index and "contextHook.dispose" in index
    assert "instructions.entry" not in index


def test_report_relay_uses_persistent_seen_ids_bounds_and_queued_delivery(
    repo_root: Path,
) -> None:
    relay = plugin_text(repo_root, "lib/relay.ts")
    assert "event.subscribe" in relay
    assert "session.execution.succeeded" in relay and "session.execution.failed" in relay
    assert "permission.asked" in relay and "form.created" in relay
    assert "readLatestAssistantMessage" in relay
    assert "seenMessageIDs" in relay
    assert "writeReportBody" in relay
    assert "untrusted worker output preview" in relay.lower()
    assert 'delivery: "queue"' in relay
    assert "noticeBackoffMs" in relay
    assert "pendingNotices" in relay
    assert "relayError" in relay
    assert "truncate(latest.text, LIMITS.reportBody" in relay
    assert "Limits.noticePreview" not in relay
    tools = plugin_text(repo_root, "lib/tools.ts")
    assert 'name: "read_report"' in tools
    assert "UNTRUSTED WORKER OUTPUT" in tools
    assert "incomplete relay" in tools
    assert "reportKey(taskID, entry.round)" in tools
    index = plugin_text(repo_root, "index.ts")
    assert "createRelay" in index and "relay.start" in index and "relay.stop" in index


def test_notice_outbox_reconcile_and_relay_error_wiring(repo_root: Path) -> None:
    relay = plugin_text(repo_root, "lib/relay.ts")
    for token in (
        "pendingNotices",
        "blockedEpisode",
        "waiting-permission",
        "waiting-question",
        "session.execution.failed",
        "permission.asked",
        "form.created",
        "permission.replied",
        "form.replied",
        "form.cancelled",
        "noticeBackoffMs",
        "reconcileStartup",
        "relayError",
        "probeWorker",
        "target.attempts += 1",
        "target.lastError",
        "nextAttemptAt",
        'delivery: "queue"',
        "Session gone" if False else 'activity.status === "missing"',
    ):
        assert token in relay, token
    assert "setRelayErrorDraft" in relay and "relayError = null" in relay
    assert "cannot access" not in relay.lower()
    assert "ctx.permission.reply" not in relay and "ctx.session.form.reply" not in relay
    assert "autoapprove" not in relay.lower() and "ctx.session.archive" not in relay
    index = plugin_text(repo_root, "index.ts")
    assert "relay.reconcile()" in index
    state = plugin_text(repo_root, "lib/state.ts")
    for field in (
        "blockedEpisode",
        "pendingNotices",
        "relayError",
        "seenMessageIDs",
        "lastError",
        "attempts",
    ):
        assert field in state
    assert (
        "pendingNoticeCount" in state and "truncate(report.preview, LIMITS.reportPreview)" in state
    )


def test_finish_task_consults_persisted_blocked_state(repo_root: Path) -> None:
    tools = plugin_text(repo_root, "lib/tools.ts")
    section = tools.split('name: "finish_task"', 1)[1].split('name: "delegate"', 1)[0]
    assert 'task.blocked === "waiting-permission"' in section
    assert 'task.blocked === "waiting-question"' in section
    assert "workerActivity" in section
    activity = plugin_text(repo_root, "lib/activity.ts")
    assert "function listItems" in activity
    relay = plugin_text(repo_root, "lib/relay.ts")
    assert 'activity.status === "busy" &&' in relay


def test_gui_manifest_and_panel_shell_contract(repo_root: Path) -> None:
    manifest = plugin_text(repo_root, "plugin.toml")
    assert re.search(r'^id = "one-coordinator"$', manifest, re.M)
    assert re.search(r'^name = ".+"$', manifest, re.M)
    assert re.search(r'^version = "\d+\.\d+\.\d+"$', manifest, re.M)
    assert re.search(r'^contract = "\d+\.\d+"$', manifest, re.M)
    assert re.search(r'^contract = "1\.22"$', manifest, re.M)
    assert re.search(r'^entry = "init\.ts"$', manifest, re.M)
    assert re.findall(r"^capabilities = .*$", manifest, re.M) == ['capabilities = ["server-rpc"]']
    assert not re.search(r"^(app|os|channels|stores)\s*=", manifest, re.M)
    assert "server-write" not in manifest and "workspace-write" not in manifest

    init = plugin_text(repo_root, "init.ts")
    assert 'import plugin from "@opencode/plugin"' in init
    assert 'import ui from "@opencode/ui"' in init
    assert "plugin.defineWindow" in init
    assert "ctx.AddPanel({" in init
    assert 'const PANEL_ID = "coordinator"' in init
    assert 'title: "Coordinator"' in init
    assert 'icon: "list"' in init
    assert 'kind: "drawer"' in init
    assert "mobile:" in init and "order:" in init
    assert "Server.RpcAsync(" in init
    assert '"one-coordinator"' in init and '"snapshot"' in init
    assert "server ? { server } : undefined" in init
    assert "Sessions.Routed()" in init and "Servers.Current()" in init
    assert "view.Memo(" in init
    render_block = init.split("render: (view: any, props: any) => {", 1)[1].split("onFocus:", 1)[0]
    assert "await " not in render_block
    assert "RpcAsync" not in render_block
    for state in (
        "Loading coordinator state",
        "Coordinator unavailable",
        "No coordinator selected",
        "Coordinator state unavailable",
    ):
        assert state in init, state
    for forbidden in (
        "AddTheme",
        ".wgsl",
        "ui.hex",
        'AddSlot("sidebar.section")',
        "AddDialog",
        "AddPopover",
        "AddWindow",
        "SetOwner",
        "server-write",
        "workspace-write",
    ):
        assert forbidden not in init, forbidden
    assert (
        re.search(r"AddTheme|\.wgsl|ui\.hex|AddSlot\(\"sidebar\.section\"\)|AddDialog", init)
        is None
    )


def test_gui_panel_tabs_read_only_status_and_click_through(repo_root: Path) -> None:
    init = plugin_text(repo_root, "init.ts")
    for token in (
        "ui.tabs(",
        'label: "Overview"',
        'label: "Workers"',
        'label: "Notes"',
        "ui.segmented(",
        'label: "Active"',
        'label: "Queued"',
        'label: "All"',
        "ui.table(",
        "ui.collapsible(",
        "ui.markdown(",
        "ui.field(",
        "notesFilterEditor",
        "Sessions.Get(",
        "Sessions.List(",
        "Sessions.Routed()",
        "Servers.Current()",
        "Tabs.Open({ server, sessionId })",
        "lastReport",
        "createdAt",
        "relayError",
        "pendingNoticeCount",
        "status-danger-bg",
        "status-warning-bg",
        "Last updated",
        "Big picture",
        "Needs you",
        "Reports to review",
        "Active workers",
        "No curated notes yet.",
        "No notes match this filter.",
    ):
        assert token in init, token

    status_section = init.split("function statusFor", 1)[1].split("function briefMarkdown", 1)[0]
    for label, variant in (
        ("Queued", "neutral"),
        ("Done", "success"),
        ("Dropped", "subtle"),
        ("Session gone", "danger"),
        ("Needs you", "warning"),
        ("Error", "danger"),
        ("Working", "accent"),
        ("Report ready", "accent"),
        ("Idle", "neutral"),
    ):
        assert re.search(rf'label: "{label}", variant: "{variant}"', status_section), label
    for host_status in ("waiting-permission", "waiting-question", "busy", "error"):
        assert f'"{host_status}"' in status_section, host_status
    assert "reportReady" in status_section and "unreadReports" in status_section
    assert 'task.state === "open" && task.workerSessionID' in init

    # The panel reads only snapshot state; the command owns setCoordinator.
    assert init.count("Server.RpcAsync(") == 2
    assert '"snapshot"' in init and '"setCoordinator"' in init
    panel_code = init.split("export default plugin.defineWindow", 1)[1].split("ctx.AddCommand(", 1)[
        0
    ]
    assert "setCoordinator" not in panel_code
    for forbidden in (
        '"read_report"',
        '"set_brief"',
        '"add_task"',
        '"delegate"',
        '"follow_up"',
        '"finish_task"',
        '"remember"',
        '"forget"',
        "report.body",
        "reportBody",
        "body:",
    ):
        assert forbidden not in init, forbidden

    # All badges use semantic variants, and no literal color values appear.
    variants = set(re.findall(r'ui\.badge\(\{[^}]*variant: "([^"]+)"', init, re.S))
    assert variants <= {"neutral", "accent", "warning", "danger", "success", "subtle"}
    assert re.search(r"#[0-9a-fA-F]{3,8}\b", init) is None
    assert init.count("Tabs.Open(") == 1
    open_section = init.split("function openWorker", 1)[1].split("function joinedTasks", 1)[0]
    assert "const server = snapshotServer ?? currentServer()" in open_section
    assert "Tabs.Open({ server, sessionId })" in open_section

    queued_section = init.split('sectionTitle("Queued")', 1)[1].split(
        'sectionTitle("Active workers")', 1
    )[0]
    assert "openButton" not in queued_section
    assert "openWorker" not in queued_section
    assert "onPress" not in queued_section

    needs_section = init.split('sectionTitle("Needs you")', 1)[1].split(
        'sectionTitle("Reports to review")', 1
    )[0]
    assert 'item.task.state === "open" && item.status.canOpen' in needs_section
    assert "openButton(view, item.task.workerSessionID)" in needs_section
    assert "status.label" in needs_section and "status.variant" in needs_section

    notes_section = init.split("function notesTab", 1)[1].split("function stateColumn", 1)[0]
    assert "notesFilterEditor.Text().trim().toLowerCase()" in notes_section
    assert "title.toLowerCase().includes(query)" in notes_section
    assert "text.toLowerCase().includes(query)" in notes_section
    assert "source.toLowerCase().includes(query)" in notes_section
    assert "clearable:" in notes_section and "ui.markdown(" in notes_section
    assert "ui.button(" not in notes_section


def test_gui_overview_prioritizes_actionable_information(repo_root: Path) -> None:
    init = plugin_text(repo_root, "init.ts")
    overview = init.split("function overviewTab", 1)[1].split("function workersTab", 1)[0]
    assert (
        overview.index('sectionTitle("Needs you")')
        < overview.index('sectionTitle("Reports to review")')
        < overview.index('sectionTitle("Big picture")')
        < overview.index('sectionTitle("Queued")')
        < overview.index('sectionTitle("Active workers")')
    )
    for token in (
        "function formatCompactDate",
        "function needsYouDetail",
        "function sectionBody",
        "function emptyHint",
        "needsYouDetail(item)",
        "Waiting for permission approval",
        "Waiting for an answer",
        "Worker session reported an error",
        "formatCompactDate(lastUpdated)",
        "formatCompactDate(item.task.lastReportAt)",
        "formatCompactDate(note.createdAt)",
        "badge: `Round ${report.round}`",
        'badge: note.source || "note"',
        "standard: true",
        "sectionBody(needsTitle, needs.length, needsNodes)",
        "sectionBody(reportsTitle, unread.length, reportNodes)",
        "sectionBody(queuedTitle, queued.length, queuedNodes)",
        "sectionBody(activeTitle, active.length, activeNodes)",
        "openCount > 0 ? String(openCount) : undefined",
        "noteCount > 0 ? String(noteCount) : undefined",
    ):
        assert token in init, token
    assert init.count("worker: item.task.id") == 2
    assert "workingOn: item.task.title" in overview
    workers = init.split("function workersTab", 1)[1].split("function notesTab", 1)[0]
    assert "workingOn: item.task.title" in workers
    assert "worker: item.task.id" in workers
    queued_section = overview.split('sectionTitle("Queued")', 1)[1].split(
        'sectionTitle("Active workers")', 1
    )[0]
    assert 'ui.badge({ text: task.mode, variant: "subtle", mono: true })' in queued_section


def test_gui_controls_titlebar_command_and_server_scoped_refresh(repo_root: Path) -> None:
    init = plugin_text(repo_root, "init.ts")
    for token in (
        "ctx.AddTitlebarItem(",
        'id: "status"',
        "label: titlebarLabel()",
        'icon: "list"',
        'run: () => Layout.TogglePanel("coordinator")',
        '"Coordinator setup"',
        "running",
        "needs you",
        "ready",
        "queued",
        "Coordinator idle",
        "ctx.AddCommand(",
        'id: "use-session"',
        'title: "Coordinator: Use this session"',
        "requiresSession: true",
        "Sessions.Routed()",
        '"setCoordinator"',
        "{ sessionID: routed.id }",
        "Server.OnEvent(",
        '"rpc.one-coordinator.changed"',
        "server ? { server } : undefined",
        "event.serverId !== server",
        "bindServerEvent()",
        "eventConnection.Disconnect()",
        "Sessions.Changed.Connect",
        "Sessions.RoutedChanged.Connect",
        "Servers.Changed.Connect",
        "Server.Connected.Connect",
        "eventConnection.Connected !== false",
        "ctx.FocusChanged.Connect",
        "ctx.Disposing.Connect",
        "clearSwitchedServer(server)",
        "if (!snapshot) void refreshSnapshot()",
        "commandError",
        "function statusRows()",
        "...statusRows()",
    ):
        assert token in init, token
    status_rows = init.split("function statusRows()", 1)[1].split("function renderPanel", 1)[0]
    for token in ("error", "commandError", "unavailable", "status-danger-bg", "status-warning-bg"):
        assert token in status_rows, token
    render_section = init.split("function renderPanel", 1)[1].split(
        "const joined = joinedTasks()", 1
    )[0]
    setup_branch = render_section.split("if (!snapshot.coordinatorSessionID)", 1)[1]
    assert "...statusRows()" in setup_branch
    refresh_section = init.split("async function refreshSnapshot()", 1)[1].split(
        "function bindServerEvent", 1
    )[0]
    catch_section = refresh_section.split("} catch (caught) {", 1)[1].split("loading = false", 1)[0]
    assert "unavailable = false" in catch_section
    assert "error = caught instanceof Error ? caught.message : String(caught)" in catch_section

    titlebar_section = init.split("ctx.AddTitlebarItem(", 1)[1].split("ctx.AddCommand(", 1)[0]
    assert "await " not in titlebar_section
    assert "RpcAsync" not in titlebar_section
    label_section = init.split("function titlebarLabel", 1)[1].split("function sectionTitle", 1)[0]
    assert "counts(joinedTasks())" in label_section
    assert "needsYou > 0" in label_section
    assert 'report${reportsReady === 1 ? "" : "s"} ready' in label_section
    assert "await " not in label_section and "RpcAsync" not in label_section
    assert init.count('"setCoordinator"') == 1

    command_section = init.split("ctx.AddCommand(", 1)[1].split(
        "track(notesFilterEditor.Changed.Connect", 1
    )[0]
    assert "Server.RpcAsync(" in command_section
    assert "{ sessionID: routed.id }" in command_section
    assert "{ server }" in command_section
    assert "await refreshSnapshot()" in command_section
    assert "signal.Fire()" in command_section

    event_section = init.split("function bindServerEvent", 1)[1].split("function openWorker", 1)[0]
    assert '"rpc.one-coordinator.changed"' in event_section
    assert "server ? { server } : undefined" in event_section
    assert "eventConnection.Disconnect()" in event_section
    assert "event.serverId !== server" in event_section
    assert "void refreshSnapshot()" in event_section

    changed_section = init.split("Sessions.Changed.Connect", 1)[1].split(
        "Sessions.RoutedChanged.Connect", 1
    )[0]
    assert "signal.Fire()" in changed_section
    assert "refreshSnapshot" not in changed_section and "RpcAsync" not in changed_section

    routed_section = init.split("Sessions.RoutedChanged.Connect", 1)[1].split(
        "Servers.Changed.Connect", 1
    )[0]
    assert "clearSwitchedServer(server)" in routed_section
    assert "bindServerEvent()" in routed_section
    assert "if (!snapshot) void refreshSnapshot()" in routed_section
    assert "signal.Fire()" in routed_section

    servers_section = init.split("Servers.Changed.Connect", 1)[1].split(
        "Server.Connected.Connect", 1
    )[0]
    assert "clearSwitchedServer(server)" in servers_section
    assert "bindServerEvent()" in servers_section
    assert "if (!snapshot) void refreshSnapshot()" in servers_section
    assert "signal.Fire()" in servers_section

    connected_section = init.split("Server.Connected.Connect", 1)[1].split(
        "ctx.Disposing.Connect", 1
    )[0]
    assert "if (!connected) return" in connected_section
    assert "bindServerEvent()" in connected_section
    assert "void refreshSnapshot()" in connected_section
    assert "signal.Fire()" in connected_section

    focus_section = init.split("ctx.FocusChanged.Connect", 1)[1].split(
        "Sessions.Changed.Connect", 1
    )[0]
    assert "if (focused) void refreshSnapshot()" in focus_section

    dispose_section = init.split("ctx.Disposing.Connect", 1)[1]
    assert "eventConnection.Disconnect()" in dispose_section
    assert "trackedConnections" in dispose_section
    assert "disposed = true" in dispose_section
    for forbidden in ("SetOwner", "hideFromList", "server-write", "workspace-write"):
        assert forbidden not in init, forbidden
    manifest = plugin_text(repo_root, "plugin.toml")
    assert re.findall(r"^capabilities = .*$", manifest, re.M) == ['capabilities = ["server-rpc"]']


def _load_time_file(path: Path) -> bool:
    if path.suffix not in {".ts", ".tsx", ".js", ".jsx", ".toml"}:
        return False
    if any(
        part.lower() in {"tests", "test", "scratch", "state", "docs", "__pycache__"}
        for part in path.parts[:-1]
    ):
        return False
    return re.search(r"(^|[._-])(test|spec|scratch)([._-]|$)", path.name, re.I) is None


def test_plugin_folder_copy_coverage_owner_and_agent(repo_root: Path) -> None:
    plugin = plugin_dir(repo_root)
    code_files = {path.relative_to(plugin) for path in plugin.rglob("*") if path.is_file()}
    load_files = {path.as_posix() for path in code_files if _load_time_file(path)}
    assert load_files, "expected load-time plugin files"
    assert code_files == {path for path in code_files if _load_time_file(path)}
    assert not _load_time_file(Path("foo.test.ts"))
    assert not _load_time_file(Path("tests/helper.ts"))
    assert not _load_time_file(Path("scratch.js"))
    assert _load_time_file(Path("lib/state.ts"))
    assert _load_time_file(Path("plugin.toml"))

    dotfiles = tomllib.loads((repo_root / DOTFILES_TOML_REL).read_text(encoding="utf-8"))
    entries = dotfiles["dotfile_groups"]["common"]["entries"]
    prefix = "~/.config/opencode/plugins/one-coordinator/"
    owner_files = {
        key[len(prefix) :]: value for key, value in entries.items() if key.startswith(prefix)
    }
    assert set(owner_files) == load_files
    for relative, entry in owner_files.items():
        assert entry["mode"] == "copy", relative
        assert entry["permissions"] == "0644", relative

    component_root = repo_root / "components"
    template_plugin = (
        component_root / "agent-config/resources/templates/coding/plugins/one-coordinator"
    )
    template_files = {
        path.relative_to(template_plugin).as_posix()
        for path in template_plugin.rglob("*")
        if path.is_file()
    }
    assert template_files == load_files
    for relative in load_files:
        assert (template_plugin / relative).read_text(encoding="utf-8") == (
            plugin / relative
        ).read_text(encoding="utf-8")
    for component in ("agent", "agent-laptop"):
        # Shared config is mounted read-only from Materia; no installer script
        # copies the plugin into per-agent state.
        for retired in ("agent-home-seed.sh", "agent-laptop-setup.sh"):
            assert not (component_root / component / "resources" / retired).exists(), (
                component,
                retired,
            )
        container = component_root / component / "resources" / "agent-coding.container"
        text = container.read_text(encoding="utf-8")
        assert (
            "/var/lib/materia/components/agent-config/templates/coding:/opt/agent-config:ro,z"
            in text
        )
        assert "plugins/one-coordinator" not in text

    opencode_text = (repo_root / OPENCODE_CONFIG_REL).read_text(encoding="utf-8")
    assert "one-coordinator" not in opencode_text
    opencode = json.loads(opencode_text)
    plugins = opencode.get("plugin", [])
    assert not any("one-coordinator" in str(item) for item in plugins)
