import plugin from "@opencode/plugin"
import ui from "@opencode/ui"

interface Brief {
  goal: string
  phase: string
  nextStep: string
  constraints: string[]
  decisions: string[]
}

interface SnapshotTask {
  id: string
  title: string
  state: "queued" | "open" | "done" | "dropped"
  mode: "read" | "write"
  directory: string | null
  workerSessionID: string | null
  noteIDs: string[]
  createdAt: string
  updatedAt: string
  delegatedAt: string | null
  finishedAt: string | null
  closingNote: string | null
  round: number
  blocked: string | null
  reportReady: boolean
  unreadReports: number
  lastReportAt: string | null
}

interface SnapshotReport {
  taskID: string
  round: number
  preview: string
  createdAt: string
  unread: boolean
}

interface SnapshotNotice {
  id: string
  taskID: string
  kind: "report" | "blocked" | "error"
  round: number | null
  condition: string | null
  attempts: number
  lastError: string | null
  createdAt: string
}

interface SnapshotNote {
  id: string
  title: string
  text: string
  source: string
  createdAt: string
}

interface Snapshot {
  coordinatorSessionID: string | null
  brief: Brief
  notes: SnapshotNote[]
  tasks: SnapshotTask[]
  reports: SnapshotReport[]
  pendingNotices: SnapshotNotice[]
  pendingNoticeCount: number
  relayError: { taskID: string | null; sessionID: string | null; message: string; at: string } | null
  workerSessionIDs: string[]
}

interface TaskStatus {
  label: string
  variant: "neutral" | "accent" | "warning" | "danger" | "success" | "subtle"
  needsYou: boolean
  canOpen: boolean
  works: boolean
}

interface JoinedTask {
  task: SnapshotTask
  session: any | null
  status: TaskStatus
}

const PANEL_ID = "coordinator"
const REPORT_PREVIEW_LIMIT = 800
const MONTH_NAMES = [
  "Jan",
  "Feb",
  "Mar",
  "Apr",
  "May",
  "Jun",
  "Jul",
  "Aug",
  "Sep",
  "Oct",
  "Nov",
  "Dec",
]

function errorMessage(payload: any, fallback: string): string {
  if (payload && typeof payload === "object") {
    if (typeof payload.message === "string" && payload.message.length > 0) return payload.message
    if (typeof payload.error === "string" && payload.error.length > 0) return payload.error
    if (payload.error && typeof payload.error === "object") {
      if (typeof payload.error.message === "string" && payload.error.message.length > 0) {
        return payload.error.message
      }
    }
  }
  return fallback
}

function statusFor(task: SnapshotTask, session: any | null): TaskStatus {
  if (task.state === "queued") {
    return { label: "Queued", variant: "neutral", needsYou: false, canOpen: false, works: false }
  }
  if (task.state === "done") {
    return { label: "Done", variant: "success", needsYou: false, canOpen: false, works: false }
  }
  if (task.state === "dropped") {
    return { label: "Dropped", variant: "subtle", needsYou: false, canOpen: false, works: false }
  }
  if (!session) {
    return { label: "Session gone", variant: "danger", needsYou: true, canOpen: false, works: false }
  }
  const status = session.status
  if (status === "waiting-permission" || status === "waiting-question") {
    return { label: "Needs you", variant: "warning", needsYou: true, canOpen: true, works: false }
  }
  if (status === "error") {
    return { label: "Error", variant: "danger", needsYou: true, canOpen: true, works: false }
  }
  if (status === "busy" || (!status && session.busy === true)) {
    return { label: "Working", variant: "accent", needsYou: false, canOpen: true, works: true }
  }
  if (task.reportReady || task.unreadReports > 0) {
    return { label: "Report ready", variant: "accent", needsYou: false, canOpen: true, works: false }
  }
  return { label: "Idle", variant: "neutral", needsYou: false, canOpen: true, works: false }
}

function briefMarkdown(brief: Brief | undefined): string | null {
  if (!brief) return null
  const lines: string[] = []
  if (brief.goal) lines.push(`### Goal\n${brief.goal}`)
  if (brief.phase) lines.push(`**Phase:** ${brief.phase}`)
  if (brief.nextStep) lines.push(`**Next step:** ${brief.nextStep}`)
  if (brief.constraints.length > 0) {
    lines.push(`**Constraints**\n${brief.constraints.map((item) => `- ${item}`).join("\n")}`)
  }
  if (brief.decisions.length > 0) {
    lines.push(`**Decisions**\n${brief.decisions.map((item) => `- ${item}`).join("\n")}`)
  }
  return lines.length > 0 ? lines.join("\n\n") : null
}

function formatDate(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === "") return "—"
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return String(value)
  return date.toLocaleString()
}

function formatCompactDate(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === "") return "—"
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return String(value)
  const now = new Date()
  const sameDay =
    date.getFullYear() === now.getFullYear() &&
    date.getMonth() === now.getMonth() &&
    date.getDate() === now.getDate()
  if (sameDay) {
    const hours = String(date.getHours()).padStart(2, "0")
    const minutes = String(date.getMinutes()).padStart(2, "0")
    return `${hours}:${minutes}`
  }
  const day = `${MONTH_NAMES[date.getMonth()]} ${date.getDate()}`
  return date.getFullYear() === now.getFullYear() ? day : `${day}, ${date.getFullYear()}`
}

function emptyHint(text: string): any {
  return ui.text(text, { size: 12, color: "text-weak", wrap: true })
}

function sectionBody(titleNode: any, count: number | undefined, children: any[]): any {
  const header: any[] = [titleNode]
  if (count !== undefined && count > 0) {
    header.push(ui.badge({ text: String(count), variant: "neutral", mono: true }))
  }
  return ui.col({ w: "full", gap: 6 }, [
    ui.row({ w: "full", gap: 6, align: "center" }, header),
    ...children,
  ])
}

function needsYouDetail(item: JoinedTask): string {
  const status = item.session?.status
  const parts: string[] = []
  if (item.task.state === "open" && !item.session) {
    parts.push("Worker session is no longer available")
  } else if (status === "waiting-permission") {
    parts.push("Waiting for permission approval")
  } else if (status === "waiting-question") {
    parts.push("Waiting for an answer")
  } else if (status === "error") {
    parts.push("Worker session reported an error")
  } else {
    parts.push(item.status.label)
  }
  if (item.task.directory) parts.push(item.task.directory)
  return parts.join(" · ")
}

function boundedPreview(text: string): string {
  if (text.length <= REPORT_PREVIEW_LIMIT) return text
  return `${text.slice(0, REPORT_PREVIEW_LIMIT - 1)}…`
}

function warningRows(snapshot: Snapshot): any[] {
  const rows: any[] = []
  if (snapshot.relayError) {
    rows.push(
      ui.row(
        {
          fill: "status-danger-bg",
          border: "border-weak",
          borderWidth: 1,
          radius: 6,
          pad: 8,
          gap: 8,
          align: "center",
          w: "full",
        },
        [
          ui.badge({ text: "Relay error", variant: "danger" }),
          ui.text(snapshot.relayError.message, {
            size: 12,
            color: "text-strong",
            grow: 1,
            wrap: true,
          }),
        ],
      ),
    )
  }
  if (snapshot.pendingNoticeCount > 0) {
    const first = snapshot.pendingNotices[0]
    const count = snapshot.pendingNoticeCount
    const noun = count === 1 ? "notice" : "notices"
    const detail = first?.lastError
      ? `${count} ${noun} pending · ${first.lastError}`
      : `${count} ${noun} waiting to be delivered`
    rows.push(
      ui.row(
        {
          fill: "status-warning-bg",
          border: "border-weak",
          borderWidth: 1,
          radius: 6,
          pad: 8,
          gap: 8,
          align: "center",
          w: "full",
        },
        [
          ui.badge({ text: "Pending", variant: "warning" }),
          ui.text(detail, { size: 12, color: "text-strong", grow: 1, wrap: true }),
        ],
      ),
    )
  }
  return rows
}

export default plugin.defineWindow((ctx) => {
  const { Server, Sessions, Servers, Tabs, Layout } = ctx.services
  const signal = ctx.CreateSignal()
  const notesFilterEditor = ctx.CreateEditor("")
  const trackedConnections: any[] = []

  let snapshot: Snapshot | null = null
  let snapshotServer: string | null = null
  let loading = false
  let unavailable = false
  let error: string | null = null
  let commandError: string | null = null
  let lastUpdated: number | null = null
  let disposed = false
  let requestGeneration = 0
  let activeTab = "overview"
  let workerFilter = "active"
  let eventConnection: any = null
  let eventServer: string | null = null
  const expanded = new Set<string>()

  function track(connection: any): any {
    if (connection) trackedConnections.push(connection)
    return connection
  }

  function currentServer(): string | null {
    const routed = Sessions.Routed()
    if (routed && typeof routed.serverId === "string") return routed.serverId
    const current = Servers.Current()
    return typeof current === "string" ? current : null
  }

  function clearSwitchedServer(server: string | null) {
    if (snapshot && snapshotServer !== server) {
      snapshot = null
      snapshotServer = null
      unavailable = false
      error = null
      commandError = null
      lastUpdated = null
      expanded.clear()
    }
  }

  async function refreshSnapshot() {
    if (disposed) return
    const server = currentServer()
    clearSwitchedServer(server)
    const generation = ++requestGeneration
    loading = true
    signal.Fire()
    try {
      const response = await Server.RpcAsync(
        "one-coordinator",
        "snapshot",
        {},
        server ? { server } : undefined,
      )
      if (disposed || generation !== requestGeneration) return
      if (!response || response.ok !== true) {
        const payload = response ? response.json : null
        if (payload && payload.type === "rpc.unavailable") {
          unavailable = true
          error = null
        } else {
          unavailable = false
          error = errorMessage(
            payload,
            response?.error || `Coordinator request failed (HTTP ${response?.status ?? 0})`,
          )
        }
        loading = false
        signal.Fire()
        return
      }
      const payload = response.json
      const next =
        payload && typeof payload === "object" ? payload.output ?? payload.data ?? payload : null
      if (
        !next ||
        typeof next !== "object" ||
        !Array.isArray(next.tasks) ||
        !Array.isArray(next.notes) ||
        !Array.isArray(next.reports)
      ) {
        unavailable = false
        error = "Coordinator returned an unexpected snapshot."
        loading = false
        signal.Fire()
        return
      }
      snapshot = next as Snapshot
      snapshotServer = server
      unavailable = false
      error = null
      lastUpdated = Date.now()
    } catch (caught) {
      if (disposed || generation !== requestGeneration) return
      unavailable = false
      error = caught instanceof Error ? caught.message : String(caught)
    }
    loading = false
    if (!disposed) signal.Fire()
  }

  function bindServerEvent() {
    const server = currentServer()
    if (eventConnection && eventServer === server && eventConnection.Connected !== false) return
    if (eventConnection) {
      eventConnection.Disconnect()
      eventConnection = null
    }
    eventServer = server
    if (disposed) return
    eventConnection = Server.OnEvent(
      "rpc.one-coordinator.changed",
      server ? { server } : undefined,
    ).Connect((event: any) => {
      if (server && event && event.serverId && event.serverId !== server) return
      void refreshSnapshot()
    })
  }

  function openWorker(sessionId: string | null | undefined) {
    if (!sessionId) return
    const server = snapshotServer ?? currentServer()
    if (!server) return
    Tabs.Open({ server, sessionId })
  }

  function joinedTasks(): JoinedTask[] {
    if (!snapshot) return []
    const server = snapshotServer ?? currentServer()
    const listed = Sessions.List(server ? { server } : undefined) || []
    const listedMap = new Map<string, any>()
    for (const item of listed) {
      if (item && typeof item.id === "string") listedMap.set(item.id, item)
    }
    return snapshot.tasks.map((task) => {
      let session: any | null = null
      if (task.state === "open" && task.workerSessionID) {
        session =
          Sessions.Get(task.workerSessionID, server ?? undefined) ??
          listedMap.get(task.workerSessionID) ??
          null
      }
      return { task, session, status: statusFor(task, session) }
    })
  }

  function counts(joined: JoinedTask[]) {
    const working = joined.filter((item) => item.status.works).length
    const needsYou = joined.filter((item) => item.status.needsYou).length
    const queued = joined.filter((item) => item.task.state === "queued").length
    const reportsReady = joined.filter(
      (item) =>
        item.task.state === "open" && (item.task.reportReady || item.task.unreadReports > 0),
    ).length
    return { working, needsYou, queued, reportsReady }
  }

  function titlebarLabel(): string {
    if (!snapshot || !snapshot.coordinatorSessionID) return "Coordinator setup"
    const { working, needsYou, queued, reportsReady } = counts(joinedTasks())
    const parts: string[] = []
    if (needsYou > 0) parts.push(`${needsYou} needs you`)
    if (reportsReady > 0) parts.push(`${reportsReady} report${reportsReady === 1 ? "" : "s"} ready`)
    if (working > 0) parts.push(`${working} running`)
    if (queued > 0) parts.push(`${queued} queued`)
    return parts.length > 0 ? parts.join(" · ") : "Coordinator idle"
  }

  function sectionTitle(text: string): any {
    return ui.text(text, { size: 12, weight: "semibold", color: "text-strong" })
  }

  function openButton(view: any, sessionId: string): any {
    return ui.button({
      text: "Open",
      size: "small",
      variant: "outline",
      onPress: view.Handler(() => openWorker(sessionId)),
    })
  }

  function overviewTab(view: any, joined: JoinedTask[]): any[] {
    if (!snapshot) return []
    const summary = counts(joined)
    const nodes: any[] = []
    nodes.push(
      ui.col(
        {
          w: "full",
          gap: 8,
          pad: 10,
          fill: "surface-1",
          border: "border-weak",
          borderWidth: 1,
          radius: 8,
        },
        [
          ui.row({ gap: 6, wrap: true, align: "center" }, [
            ui.badge({
              text: `${summary.needsYou} needs you`,
              variant: summary.needsYou > 0 ? "warning" : "subtle",
              standard: true,
            }),
            ui.badge({
              text: `${summary.reportsReady} report${summary.reportsReady === 1 ? "" : "s"} ready`,
              variant: summary.reportsReady > 0 ? "accent" : "subtle",
              standard: true,
            }),
            ui.badge({
              text: `${summary.working} working`,
              variant: summary.working > 0 ? "accent" : "subtle",
              standard: true,
            }),
            ui.badge({
              text: `${summary.queued} queued`,
              variant: summary.queued > 0 ? "neutral" : "subtle",
              standard: true,
            }),
          ]),
          ui.text(
            lastUpdated ? `Last updated ${formatCompactDate(lastUpdated)}` : "Not updated yet",
            { size: 11, color: "text-weak" },
          ),
        ],
      ),
    )
    nodes.push(...warningRows(snapshot))

    const needsTitle = sectionTitle("Needs you")
    const needs = joined.filter((item) => item.status.needsYou)
    const needsNodes: any[] = []
    if (needs.length === 0) {
      needsNodes.push(emptyHint("No workers need you."))
    } else {
      for (const item of needs) {
        const rowChildren: any[] = [
          ui.col({ grow: 1, gap: 5 }, [
            ui.row({ gap: 6, align: "center", wrap: true }, [
              ui.badge({ text: item.status.label, variant: item.status.variant }),
              ui.text(`[${item.task.id}] ${item.task.title}`, {
                size: 12,
                weight: "semibold",
                color: "text-strong",
                grow: 1,
                wrap: true,
              }),
            ]),
            ui.text(needsYouDetail(item), { size: 11, color: "text-weak", wrap: true }),
          ]),
        ]
        if (item.task.state === "open" && item.status.canOpen && item.task.workerSessionID) {
          rowChildren.push(openButton(view, item.task.workerSessionID))
        }
        needsNodes.push(
          ui.row(
            {
              key: `needs:${item.task.id}`,
              fill: "surface-1",
              border: "border-weak",
              borderWidth: 1,
              radius: 6,
              pad: 10,
              gap: 8,
              align: "center",
              w: "full",
            },
            rowChildren,
          ),
        )
      }
    }
    nodes.push(sectionBody(needsTitle, needs.length, needsNodes))

    const reportsTitle = sectionTitle("Reports to review")
    const unread = snapshot.reports.filter((report) => report.unread)
    const reportNodes: any[] = []
    if (unread.length === 0) {
      reportNodes.push(emptyHint("No unread reports."))
    } else {
      for (const report of unread) {
        const key = `report:${report.taskID}:${report.round}`
        const task = snapshot.tasks.find((item) => item.id === report.taskID)
        const joinedTask = joined.find((item) => item.task.id === report.taskID)
        const preview = boundedPreview(report.preview || "(empty preview)")
        const metaChildren: any[] = [
          ui.text(
            `Bounded worker preview · round ${report.round} · ${formatDate(report.createdAt)}`,
            { size: 11, color: "text-weak", grow: 1, wrap: true },
          ),
        ]
        if (
          task &&
          joinedTask &&
          joinedTask.task.state === "open" &&
          joinedTask.status.canOpen &&
          task.workerSessionID
        ) {
          metaChildren.push(openButton(view, task.workerSessionID))
        }
        reportNodes.push(
          ui.collapsible(
            {
              key,
              title: `[${report.taskID}] ${task ? task.title : "Report"}`,
              badge: `Round ${report.round}`,
              open: expanded.has(key),
              size: "small",
              onToggle: view.Handler((event: any) => {
                if (event.open) expanded.add(key)
                else expanded.delete(key)
                signal.Fire()
              }),
            },
            [
              ui.markdown({ source: preview, size: "small" }),
              ui.row({ w: "full", gap: 8, align: "center", wrap: true }, metaChildren),
            ],
          ),
        )
      }
    }
    nodes.push(sectionBody(reportsTitle, unread.length, reportNodes))

    const briefTitle = sectionTitle("Big picture")
    const brief = briefMarkdown(snapshot.brief)
    nodes.push(
      sectionBody(briefTitle, undefined, [
        brief
          ? ui.col(
              {
                w: "full",
                pad: 10,
                fill: "surface-1",
                border: "border-weak",
                borderWidth: 1,
                radius: 6,
              },
              [ui.markdown({ source: brief, size: "small" })],
            )
          : emptyHint("The coordinator has not set a brief yet."),
      ]),
    )

    const queuedTitle = sectionTitle("Queued")
    const queued = snapshot.tasks.filter((task) => task.state === "queued")
    const queuedNodes: any[] = []
    if (queued.length === 0) {
      queuedNodes.push(emptyHint("No queued tasks."))
    } else {
      for (const task of queued) {
        const metaChildren: any[] = [
          ui.badge({ text: task.mode, variant: "subtle", mono: true }),
        ]
        if (task.directory) {
          metaChildren.push(
            ui.text(task.directory, { size: 11, color: "text-weak", grow: 1, wrap: true }),
          )
        }
        queuedNodes.push(
          ui.col(
            {
              key: `queued:${task.id}`,
              w: "full",
              gap: 5,
              pad: 8,
              fill: "surface-1",
              border: "border-weak",
              borderWidth: 1,
              radius: 6,
            },
            [
              ui.text(`[${task.id}] ${task.title}`, {
                size: 12,
                color: "text-strong",
                wrap: true,
              }),
              ui.row({ w: "full", gap: 6, align: "center", wrap: true }, metaChildren),
            ],
          ),
        )
      }
    }
    nodes.push(sectionBody(queuedTitle, queued.length, queuedNodes))

    const activeTitle = sectionTitle("Active workers")
    const active = joined.filter((item) => item.task.state === "open")
    const activeNodes: any[] = []
    if (active.length === 0) {
      activeNodes.push(emptyHint("No open workers."))
    } else {
      const rows = active.map((item) => ({
        id: item.task.id,
        worker: item.task.id,
        workingOn: item.task.title,
        status: item.status.label,
        directory: item.task.directory ?? "—",
        sessionId: item.task.workerSessionID ?? "",
        openable: item.task.state === "open" && item.status.canOpen ? "yes" : "no",
      }))
      activeNodes.push(
        ui.table({
          columns: [
            { key: "worker", title: "Worker", minW: 52, mono: true },
            { key: "workingOn", title: "Working on", minW: 130 },
            { key: "status", title: "Status", minW: 78 },
            { key: "directory", title: "Directory", minW: 110 },
          ],
          rows,
          rowKey: "id",
          compact: true,
          onRowPress: view.Handler((event: any) => {
            const row = event.row
            if (row && row.openable === "yes" && row.sessionId) openWorker(String(row.sessionId))
          }),
        }),
      )
    }
    nodes.push(sectionBody(activeTitle, active.length, activeNodes))
    return nodes
  }

  function workersTab(view: any, joined: JoinedTask[]): any[] {
    const nodes: any[] = []
    const filtered = joined.filter((item) => {
      if (workerFilter === "active") return item.task.state === "open"
      if (workerFilter === "queued") return item.task.state === "queued"
      return true
    })
    nodes.push(
      ui.row({ w: "full", gap: 8, align: "center", justify: "between", wrap: true }, [
        ui.segmented({
          value: workerFilter,
          showLabels: true,
          items: [
            { id: "active", label: "Active" },
            { id: "queued", label: "Queued" },
            { id: "all", label: "All" },
          ],
          onChange: view.Handler((event: any) => {
            if (event.value) workerFilter = event.value
            signal.Fire()
          }),
        }),
        ui.text(`${filtered.length} of ${joined.length}`, {
          size: 11,
          color: "text-weak",
          tabular: true,
        }),
      ]),
    )
    if (filtered.length === 0) {
      nodes.push(emptyHint("No tasks match this filter."))
      return nodes
    }
    const rows = filtered.map((item) => ({
      id: item.task.id,
      worker: item.task.id,
      workingOn: item.task.title,
      status: item.status.label,
      directory: item.task.directory ?? "—",
      lastReport: formatCompactDate(item.task.lastReportAt),
      sessionId: item.task.workerSessionID ?? "",
      openable: item.task.state === "open" && item.status.canOpen ? "yes" : "no",
    }))
    nodes.push(
      ui.table({
        columns: [
          { key: "worker", title: "Worker", minW: 52, mono: true },
          { key: "workingOn", title: "Working on", minW: 120 },
          { key: "status", title: "Status", minW: 78 },
          { key: "directory", title: "Directory", minW: 100 },
          { key: "lastReport", title: "Last report", minW: 80 },
        ],
        rows,
        rowKey: "id",
        compact: true,
        onRowPress: view.Handler((event: any) => {
          const row = event.row
          if (row && row.openable === "yes" && row.sessionId) openWorker(String(row.sessionId))
        }),
      }),
    )
    return nodes
  }

  function notesTab(view: any): any[] {
    if (!snapshot) return []
    const nodes: any[] = []
    const notes = snapshot.notes || []
    if (notes.length === 0) {
      nodes.push(emptyHint("No curated notes yet."))
      return nodes
    }
    nodes.push(
      ui.field({
        editor: notesFilterEditor,
        placeholder: "Filter notes by title, source or text…",
        size: "small",
        icon: "search",
        clearable: notesFilterEditor.Text().length > 0,
      }),
    )
    const query = notesFilterEditor.Text().trim().toLowerCase()
    const filtered = notes.filter((note) => {
      if (!query) return true
      return (
        note.title.toLowerCase().includes(query) ||
        note.text.toLowerCase().includes(query) ||
        note.source.toLowerCase().includes(query)
      )
    })
    nodes.push(
      ui.text(
        query
          ? `${filtered.length} of ${notes.length} matching`
          : `${notes.length} note${notes.length === 1 ? "" : "s"}`,
        { size: 11, color: "text-weak", tabular: true },
      ),
    )
    if (filtered.length === 0) {
      nodes.push(emptyHint("No notes match this filter."))
      return nodes
    }
    for (const note of filtered) {
      const key = `note:${note.id}`
      nodes.push(
        ui.collapsible(
          {
            key,
            title: note.title,
            badge: note.source || "note",
            open: expanded.has(key),
            size: "small",
            onToggle: view.Handler((event: any) => {
              if (event.open) expanded.add(key)
              else expanded.delete(key)
              signal.Fire()
            }),
          },
          [
            ui.col({ w: "full", gap: 6 }, [
              ui.text(`Source: ${note.source} · ${formatCompactDate(note.createdAt)}`, {
                size: 11,
                color: "text-weak",
                wrap: true,
              }),
              ui.markdown({ source: note.text, size: "small" }),
            ]),
          ],
        ),
      )
    }
    return nodes
  }

  function stateColumn(children: any[]): any {
    return ui.col(
      { w: "full", h: "full", pad: 16, gap: 10, fill: "bg-base", scrollY: true },
      children,
    )
  }

  function stateCard(children: any[]): any {
    return ui.col(
      {
        w: "full",
        gap: 8,
        pad: 12,
        fill: "surface-1",
        border: "border-weak",
        borderWidth: 1,
        radius: 8,
      },
      children,
    )
  }

  function statusRows(): any[] {
    const rows: any[] = []
    if (error) {
      rows.push(
        ui.row(
          {
            fill: "status-warning-bg",
            border: "border-weak",
            borderWidth: 1,
            radius: 6,
            pad: 8,
            gap: 8,
            align: "center",
            w: "full",
          },
          [
            ui.badge({ text: "Refresh failed", variant: "warning" }),
            ui.text(error, { size: 12, color: "text-strong", grow: 1, wrap: true }),
          ],
        ),
      )
    }
    if (commandError) {
      rows.push(
        ui.row(
          {
            fill: "status-danger-bg",
            border: "border-weak",
            borderWidth: 1,
            radius: 6,
            pad: 8,
            gap: 8,
            align: "center",
            w: "full",
          },
          [
            ui.badge({ text: "Command failed", variant: "danger" }),
            ui.text(commandError, { size: 12, color: "text-strong", grow: 1, wrap: true }),
          ],
        ),
      )
    }
    if (unavailable) {
      rows.push(
        ui.row(
          {
            fill: "status-warning-bg",
            border: "border-weak",
            borderWidth: 1,
            radius: 6,
            pad: 8,
            gap: 8,
            align: "center",
            w: "full",
          },
          [
            ui.badge({ text: "Unavailable", variant: "warning" }),
            ui.text("Coordinator server is unavailable; showing the last snapshot.", {
              size: 12,
              color: "text-strong",
              grow: 1,
              wrap: true,
            }),
          ],
        ),
      )
    }
    return rows
  }

  function renderPanel(view: any, props: any): any {
    if (!snapshot && loading) {
      return ui.col({ w: "full", h: "full", pad: 16, gap: 8, fill: "bg-base", center: true }, [
        ui.loader({ size: 18 }),
        ui.text("Loading coordinator state…", { size: 12, color: "text-weak" }),
      ])
    }
    if (!snapshot && unavailable) {
      return stateColumn([
        stateCard([
          ui.badge({ text: "Offline", variant: "warning" }),
          ui.text("Coordinator unavailable", {
            size: 14,
            weight: "semibold",
            color: "text-strong",
          }),
          ui.text(
            "The one-coordinator plugin is not available on this server. Confirm the plugin is loaded and try again.",
            { size: 12, color: "text-weak", wrap: true },
          ),
        ]),
      ])
    }
    if (!snapshot && error) {
      return stateColumn([
        stateCard([
          ui.badge({ text: "Error", variant: "danger" }),
          ui.text("Coordinator state unavailable", {
            size: 14,
            weight: "semibold",
            color: "text-strong",
          }),
          ui.text(error, { size: 12, color: "text-weak", wrap: true }),
        ]),
      ])
    }
    if (!snapshot) {
      return ui.col({ w: "full", h: "full", pad: 16, gap: 8, fill: "bg-base", center: true }, [
        ui.loader({ size: 18 }),
        ui.text("Loading coordinator state…", { size: 12, color: "text-weak" }),
      ])
    }
    if (!snapshot.coordinatorSessionID) {
      return stateColumn([
        stateCard([
          ui.badge({ text: "Setup", variant: "neutral" }),
          ui.text("No coordinator selected", {
            size: 14,
            weight: "semibold",
            color: "text-strong",
          }),
          ui.text(
            "Open a session in a neutral folder, then run “Coordinator: Use this session” to select it. This panel is read-only; use the coordinator to change tasks, notes and workers.",
            { size: 12, color: "text-weak", wrap: true },
          ),
        ]),
        ...statusRows(),
      ])
    }

    const joined = joinedTasks()
    const nodes: any[] = [...statusRows()]
    const openCount = joined.filter((item) => item.task.state === "open").length
    const noteCount = snapshot.notes.length
    nodes.push(
      ui.tabs({
        value: activeTab,
        size: "small",
        items: [
          { id: "overview", label: "Overview" },
          {
            id: "workers",
            label: "Workers",
            badge: openCount > 0 ? String(openCount) : undefined,
          },
          { id: "notes", label: "Notes", badge: noteCount > 0 ? String(noteCount) : undefined },
        ],
        onChange: view.Handler((event: any) => {
          if (event.value) activeTab = event.value
          signal.Fire()
        }),
      }),
    )
    if (activeTab === "workers") {
      nodes.push(...workersTab(view, joined))
    } else if (activeTab === "notes") {
      nodes.push(...notesTab(view))
    } else {
      nodes.push(...overviewTab(view, joined))
    }
    return ui.col(
      { w: "full", h: "full", gap: 12, pad: 12, scrollY: true, fill: "bg-base" },
      nodes,
    )
  }

  ctx.AddPanel({
    id: PANEL_ID,
    title: "Coordinator",
    description: "Global coordinator overview",
    icon: "list",
    order: 90,
    mobile: { title: "Coordinator", order: 90, kind: "drawer", icon: "list" },
    render: (view: any, props: any) => {
      const version = `${signal.Version()}:${props.sessionId}:${props.width}:${props.active}:${
        snapshotServer ?? ""
      }:${snapshot ? snapshot.coordinatorSessionID ?? "none" : "empty"}:${loading ? 1 : 0}:${
        unavailable ? 1 : 0
      }:${error ?? ""}:${commandError ?? ""}:${activeTab}:${workerFilter}:${notesFilterEditor.Version()}`
      return view.Memo("coordinator-panel", version, () => renderPanel(view, props))
    },
    onFocus: () => {
      void refreshSnapshot()
    },
  })

  ctx.AddTitlebarItem({
    id: "status",
    show: () => ({
      label: titlebarLabel(),
      title: "Coordinator overview",
      icon: "list",
    }),
    run: () => Layout.TogglePanel("coordinator"),
  })

  ctx.AddCommand({
    id: "use-session",
    title: "Coordinator: Use this session",
    description: "Select this session as the one global coordinator for its server.",
    requiresSession: true,
    run: async () => {
      const routed = Sessions.Routed()
      if (!routed || typeof routed.id !== "string") return
      const server = routed.serverId
      if (!server) return
      try {
        const response = await Server.RpcAsync(
          "one-coordinator",
          "setCoordinator",
          { sessionID: routed.id },
          { server },
        )
        if (!response || response.ok !== true) {
          commandError = errorMessage(
            response ? response.json : null,
            response?.error || `Could not select the coordinator (HTTP ${response?.status ?? 0})`,
          )
        } else {
          commandError = null
          error = null
        }
      } catch (caught) {
        commandError = caught instanceof Error ? caught.message : String(caught)
      }
      await refreshSnapshot()
      signal.Fire()
    },
  })

  track(notesFilterEditor.Changed.Connect(() => {
    signal.Fire()
  }))
  track(ctx.FocusChanged.Connect((focused: boolean) => {
    if (focused) void refreshSnapshot()
  }))
  track(Sessions.Changed.Connect(() => {
    signal.Fire()
  }))
  track(Sessions.RoutedChanged.Connect((session: any) => {
    const server =
      session && typeof session.serverId === "string" ? session.serverId : currentServer()
    clearSwitchedServer(server)
    bindServerEvent()
    if (!snapshot) void refreshSnapshot()
    signal.Fire()
  }))
  track(Servers.Changed.Connect(() => {
    const server = currentServer()
    clearSwitchedServer(server)
    bindServerEvent()
    if (!snapshot) void refreshSnapshot()
    signal.Fire()
  }))
  track(Server.Connected.Connect((connected: boolean) => {
    if (!connected) return
    bindServerEvent()
    void refreshSnapshot()
    signal.Fire()
  }))
  track(ctx.Disposing.Connect(() => {
    disposed = true
    requestGeneration += 1
    if (eventConnection) {
      eventConnection.Disconnect()
      eventConnection = null
    }
    for (const connection of trackedConnections) {
      try {
        connection.Disconnect()
      } catch {
        // The host may already have disconnected the listener.
      }
    }
    trackedConnections.length = 0
  }))

  bindServerEvent()
  void refreshSnapshot()
})
