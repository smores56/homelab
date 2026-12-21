const STATE_KEY = "one-coordinator.state"
const REPORT_PREFIX = "report:"

export const LIMITS = {
  briefField: 2000,
  briefListItems: 20,
  briefListItem: 500,
  noteTitle: 200,
  noteText: 8000,
  noteSource: 500,
  taskTitle: 200,
  taskBrief: 8000,
  closingNote: 2000,
  reportBody: 16000,
  reportPreview: 800,
  noticePreview: 500,
  noticeError: 1000,
  workerPrompt: 12000,
  followUp: 4000,
  recallQuery: 200,
  recallResults: 20,
  activeBlock: 4000,
  activeBlockQueuedRows: 8,
  seenMessageIDs: 200,
}

export type TaskState = "queued" | "open" | "done" | "dropped"
export type TaskMode = "read" | "write"
export type BlockedCondition = "waiting-permission" | "waiting-question" | "error"
export type NoticeKind = "report" | "blocked" | "error"

export interface Brief {
  goal: string
  phase: string
  nextStep: string
  constraints: string[]
  decisions: string[]
}

export interface Note {
  id: string
  title: string
  text: string
  source: string
  createdAt: string
}

export interface TaskRecord {
  id: string
  title: string
  brief: string
  state: TaskState
  mode: TaskMode
  directory: string | null
  workerSessionID: string | null
  noteIDs: string[]
  createdAt: string
  updatedAt: string
  delegatedAt: string | null
  finishedAt: string | null
  closingNote: string | null
  round: number
  seenMessageIDs: string[]
  blocked: BlockedCondition | null
  blockedEpisode: BlockedCondition | null
  followUpBoundaryAt: string | null
}

export interface ReportIndexEntry {
  taskID: string
  round: number
  preview: string
  createdAt: string
  unread: boolean
  truncated: boolean
}

export interface PendingNotice {
  id: string
  kind: NoticeKind
  taskID: string
  round: number | null
  condition: BlockedCondition | null
  message: string | null
  createdAt: string
  attempts: number
  lastError: string | null
  nextAttemptAt: string
}

export interface RelayError {
  taskID: string | null
  sessionID: string | null
  message: string
  at: string
}

export interface CoordinatorState {
  version: 1
  coordinatorSessionID: string | null
  brief: Brief
  notes: Note[]
  tasks: TaskRecord[]
  reports: ReportIndexEntry[]
  pendingNotices: PendingNotice[]
  relayError: RelayError | null
}

export interface SnapshotNote extends Note {}

export interface SnapshotTask {
  id: string
  title: string
  state: TaskState
  mode: TaskMode
  directory: string | null
  workerSessionID: string | null
  noteIDs: string[]
  createdAt: string
  updatedAt: string
  delegatedAt: string | null
  finishedAt: string | null
  closingNote: string | null
  round: number
  blocked: BlockedCondition | null
  reportReady: boolean
  unreadReports: number
  lastReportAt: string | null
}

export interface SnapshotReport {
  taskID: string
  round: number
  preview: string
  createdAt: string
  unread: boolean
}

export interface SnapshotNotice {
  id: string
  taskID: string
  kind: NoticeKind
  round: number | null
  condition: BlockedCondition | null
  attempts: number
  lastError: string | null
  createdAt: string
}

export interface CoordinatorSnapshot {
  coordinatorSessionID: string | null
  brief: Brief
  notes: SnapshotNote[]
  tasks: SnapshotTask[]
  reports: SnapshotReport[]
  pendingNotices: SnapshotNotice[]
  pendingNoticeCount: number
  relayError: RelayError | null
  workerSessionIDs: string[]
}

export interface StorageLike {
  get(key: string): Promise<unknown>
  set(key: string, value: unknown): Promise<void>
  remove(key: string): Promise<void>
}

export interface StateMutationHelpers {
  storage: StorageLike
  now(): string
  writeReportBody(taskID: string, round: number, body: string): Promise<void>
  readReportBody(taskID: string, round: number): Promise<string | undefined>
}

export interface StateStore {
  read(): Promise<CoordinatorState>
  withStateMutation<T>(
    fn: (draft: CoordinatorState, helpers: StateMutationHelpers) => Promise<T> | T,
  ): Promise<T>
}

export function emptyBrief(): Brief {
  return { goal: "", phase: "", nextStep: "", constraints: [], decisions: [] }
}

export function emptyState(): CoordinatorState {
  return {
    version: 1,
    coordinatorSessionID: null,
    brief: emptyBrief(),
    notes: [],
    tasks: [],
    reports: [],
    pendingNotices: [],
    relayError: null,
  }
}

export function reportKey(taskID: string, round: number): string {
  return `${REPORT_PREFIX}${taskID}:${round}`
}

export function nowISO(): string {
  return new Date().toISOString()
}

export function truncate(text: string, max: number, marker = "\n...[truncated]"): string {
  if (text.length <= max) return text
  const keep = Math.max(0, max - marker.length)
  return `${text.slice(0, keep)}${marker}`.slice(0, max)
}

export function previewOf(text: string, max = LIMITS.reportPreview): string {
  const compact = text.replace(/\s+/g, " ").trim()
  return truncate(compact, max, "…[truncated]")
}

function asString(value: unknown, fallback = ""): string {
  return typeof value === "string" ? value : fallback
}

function asStringArray(value: unknown): string[] {
  if (!Array.isArray(value)) return []
  return value.filter((item): item is string => typeof item === "string")
}

function asNullableString(value: unknown): string | null {
  return typeof value === "string" && value.length > 0 ? value : null
}

function isTaskState(value: unknown): value is TaskState {
  return value === "queued" || value === "open" || value === "done" || value === "dropped"
}

function isTaskMode(value: unknown): value is TaskMode {
  return value === "read" || value === "write"
}

function isBlockedCondition(value: unknown): value is BlockedCondition {
  return value === "waiting-permission" || value === "waiting-question" || value === "error"
}

function isNoticeKind(value: unknown): value is NoticeKind {
  return value === "report" || value === "blocked" || value === "error"
}

export function normalizeState(raw: unknown): CoordinatorState {
  const base = emptyState()
  if (!raw || typeof raw !== "object") return base
  const value = raw as Record<string, unknown>
  const rawBrief =
    value.brief && typeof value.brief === "object" ? (value.brief as Record<string, unknown>) : {}
  const brief: Brief = {
    goal: truncate(asString(rawBrief.goal), LIMITS.briefField),
    phase: truncate(asString(rawBrief.phase), LIMITS.briefField),
    nextStep: truncate(asString(rawBrief.nextStep), LIMITS.briefField),
    constraints: asStringArray(rawBrief.constraints)
      .slice(0, LIMITS.briefListItems)
      .map((item) => truncate(item, LIMITS.briefListItem)),
    decisions: asStringArray(rawBrief.decisions)
      .slice(0, LIMITS.briefListItems)
      .map((item) => truncate(item, LIMITS.briefListItem)),
  }
  const notes: Note[] = Array.isArray(value.notes)
    ? value.notes.flatMap((item): Note[] => {
        if (!item || typeof item !== "object") return []
        const note = item as Record<string, unknown>
        const id = asString(note.id)
        if (!id) return []
        return [
          {
            id,
            title: truncate(asString(note.title), LIMITS.noteTitle),
            text: truncate(asString(note.text), LIMITS.noteText),
            source: truncate(asString(note.source), LIMITS.noteSource),
            createdAt: asString(note.createdAt),
          },
        ]
      })
    : []
  const tasks: TaskRecord[] = Array.isArray(value.tasks)
    ? value.tasks.flatMap((item): TaskRecord[] => {
        if (!item || typeof item !== "object") return []
        const task = item as Record<string, unknown>
        const id = asString(task.id)
        if (!id || !isTaskState(task.state)) return []
        return [
          {
            id,
            title: truncate(asString(task.title), LIMITS.taskTitle),
            brief: truncate(asString(task.brief), LIMITS.taskBrief),
            state: task.state,
            mode: isTaskMode(task.mode) ? task.mode : "read",
            directory: asNullableString(task.directory),
            workerSessionID: asNullableString(task.workerSessionID),
            noteIDs: asStringArray(task.noteIDs),
            createdAt: asString(task.createdAt),
            updatedAt: asString(task.updatedAt),
            delegatedAt: asNullableString(task.delegatedAt),
            finishedAt: asNullableString(task.finishedAt),
            closingNote: asNullableString(task.closingNote),
            round: typeof task.round === "number" && Number.isFinite(task.round) ? task.round : 0,
            seenMessageIDs: asStringArray(task.seenMessageIDs).slice(-LIMITS.seenMessageIDs),
            blocked: isBlockedCondition(task.blocked) ? task.blocked : null,
            blockedEpisode: isBlockedCondition(task.blockedEpisode) ? task.blockedEpisode : null,
            followUpBoundaryAt: asNullableString(task.followUpBoundaryAt),
          },
        ]
      })
    : []
  const reports: ReportIndexEntry[] = Array.isArray(value.reports)
    ? value.reports.flatMap((item): ReportIndexEntry[] => {
        if (!item || typeof item !== "object") return []
        const report = item as Record<string, unknown>
        const taskID = asString(report.taskID)
        const round = typeof report.round === "number" && Number.isFinite(report.round) ? report.round : 0
        if (!taskID || round < 1) return []
        const preview = truncate(asString(report.preview), LIMITS.reportPreview)
        return [
          {
            taskID,
            round,
            preview,
            createdAt: asString(report.createdAt),
            unread: report.unread !== false,
            truncated: report.truncated === true,
          },
        ]
      })
    : []
  const pendingNotices: PendingNotice[] = Array.isArray(value.pendingNotices)
    ? value.pendingNotices.flatMap((item): PendingNotice[] => {
        if (!item || typeof item !== "object") return []
        const notice = item as Record<string, unknown>
        const id = asString(notice.id)
        const taskID = asString(notice.taskID)
        if (!id || !taskID || !isNoticeKind(notice.kind)) return []
        const condition = isBlockedCondition(notice.condition) ? notice.condition : null
        return [
          {
            id,
            kind: notice.kind,
            taskID,
            round: typeof notice.round === "number" && Number.isFinite(notice.round) ? notice.round : null,
            condition,
            message: asNullableString(notice.message),
            createdAt: asString(notice.createdAt),
            attempts: typeof notice.attempts === "number" && Number.isFinite(notice.attempts) ? notice.attempts : 0,
            lastError: asNullableString(notice.lastError),
            nextAttemptAt: asString(notice.nextAttemptAt),
          },
        ]
      })
    : []
  const rawRelayError =
    value.relayError && typeof value.relayError === "object"
      ? (value.relayError as Record<string, unknown>)
      : null
  const relayError: RelayError | null = rawRelayError
    ? {
        taskID: asNullableString(rawRelayError.taskID),
        sessionID: asNullableString(rawRelayError.sessionID),
        message: truncate(asString(rawRelayError.message), LIMITS.noticeError),
        at: asString(rawRelayError.at),
      }
    : null
  return {
    version: 1,
    coordinatorSessionID: asNullableString(value.coordinatorSessionID),
    brief,
    notes,
    tasks,
    reports,
    pendingNotices,
    relayError,
  }
}

const MUTATION_QUEUE_KEY = "__oneCoordinatorStateMutationQueue"

function sharedTail(): Promise<void> {
  const store = globalThis as Record<string, unknown>
  if (!(store[MUTATION_QUEUE_KEY] instanceof Promise)) {
    store[MUTATION_QUEUE_KEY] = Promise.resolve()
  }
  return store[MUTATION_QUEUE_KEY] as Promise<void>
}

export function createStateStore(ctx: { storage: StorageLike }): StateStore {
  const storage = ctx.storage

  const helpers: StateMutationHelpers = {
    storage,
    now: nowISO,
    async writeReportBody(taskID, round, body) {
      await storage.set(reportKey(taskID, round), body)
    },
    async readReportBody(taskID, round) {
      const raw = await storage.get(reportKey(taskID, round))
      return typeof raw === "string" ? raw : undefined
    },
  }

  // The server loads a plugin instance per active location while storage is
  // plugin-scoped. Always read the durable document and share the mutation
  // queue across instances so one server keeps one state and one writer order.
  const load = async (): Promise<CoordinatorState> => {
    const raw = await storage.get(STATE_KEY)
    return normalizeState(raw)
  }

  return {
    async read() {
      return structuredClone(await load())
    },
    async withStateMutation(fn) {
      const previous = sharedTail().catch(() => undefined)
      let release!: () => void
      const gate = new Promise<void>((resolve) => {
        release = resolve
      })
      const next = previous.then(() => gate)
      ;(globalThis as Record<string, unknown>)[MUTATION_QUEUE_KEY] = next
      await previous
      try {
        const base = await load()
        const draft = structuredClone(base)
        const result = await fn(draft, helpers)
        await storage.set(STATE_KEY, draft)
        return result
      } finally {
        release()
      }
    },
  }
}

export function nextTaskID(state: CoordinatorState): string {
  let max = 0
  for (const task of state.tasks) {
    const match = /^t(\d+)$/.exec(task.id)
    if (match) max = Math.max(max, Number(match[1]))
  }
  return `t${max + 1}`
}

export function nextNoteID(state: CoordinatorState): string {
  let max = 0
  for (const note of state.notes) {
    const match = /^n(\d+)$/.exec(note.id)
    if (match) max = Math.max(max, Number(match[1]))
  }
  return `n${max + 1}`
}

export function nextNoticeID(state: CoordinatorState): string {
  let max = 0
  for (const notice of state.pendingNotices) {
    const match = /^notice-(\d+)$/.exec(notice.id)
    if (match) max = Math.max(max, Number(match[1]))
  }
  return `notice-${max + 1}`
}

export function findTask(state: CoordinatorState, taskID: string): TaskRecord | undefined {
  return state.tasks.find((task) => task.id === taskID)
}

export function findNote(state: CoordinatorState, noteID: string): Note | undefined {
  return state.notes.find((note) => note.id === noteID)
}

export function isWorkerSession(state: CoordinatorState, sessionID: string): boolean {
  return state.tasks.some((task) => task.workerSessionID === sessionID)
}

export function reportsForTask(state: CoordinatorState, taskID: string): ReportIndexEntry[] {
  return state.reports.filter((report) => report.taskID === taskID).sort((a, b) => a.round - b.round)
}

export function unreadReportsForTask(state: CoordinatorState, taskID: string): ReportIndexEntry[] {
  return reportsForTask(state, taskID).filter((report) => report.unread)
}

export function buildSnapshot(state: CoordinatorState): CoordinatorSnapshot {
  const tasks: SnapshotTask[] = state.tasks.map((task) => {
    const unread = unreadReportsForTask(state, task.id)
    const all = reportsForTask(state, task.id)
    const last = all.length > 0 ? all[all.length - 1] : undefined
    return {
      id: task.id,
      title: task.title,
      state: task.state,
      mode: task.mode,
      directory: task.directory,
      workerSessionID: task.workerSessionID,
      noteIDs: [...task.noteIDs],
      createdAt: task.createdAt,
      updatedAt: task.updatedAt,
      delegatedAt: task.delegatedAt,
      finishedAt: task.finishedAt,
      closingNote: task.closingNote,
      round: task.round,
      blocked: task.blocked,
      reportReady: unread.length > 0,
      unreadReports: unread.length,
      lastReportAt: last ? last.createdAt : null,
    }
  })
  const reports: SnapshotReport[] = state.reports.map((report) => ({
    taskID: report.taskID,
    round: report.round,
    preview: truncate(report.preview, LIMITS.reportPreview),
    createdAt: report.createdAt,
    unread: report.unread,
  }))
  const pendingNotices: SnapshotNotice[] = state.pendingNotices.map((notice) => ({
    id: notice.id,
    taskID: notice.taskID,
    kind: notice.kind,
    round: notice.round,
    condition: notice.condition,
    attempts: notice.attempts,
    lastError: notice.lastError,
    createdAt: notice.createdAt,
  }))
  return {
    coordinatorSessionID: state.coordinatorSessionID,
    brief: {
      goal: state.brief.goal,
      phase: state.brief.phase,
      nextStep: state.brief.nextStep,
      constraints: [...state.brief.constraints],
      decisions: [...state.brief.decisions],
    },
    notes: state.notes.map((note) => ({ ...note })),
    tasks,
    reports,
    pendingNotices,
    pendingNoticeCount: pendingNotices.length,
    relayError: state.relayError ? { ...state.relayError } : null,
    workerSessionIDs: state.tasks
      .map((task) => task.workerSessionID)
      .filter((id): id is string => typeof id === "string" && id.length > 0),
  }
}

export function isMissingSessionError(error: unknown): boolean {
  if (!error || typeof error !== "object") return false
  const value = error as Record<string, unknown>
  const tag = typeof value._tag === "string" ? value._tag : ""
  const name = typeof value.name === "string" ? value.name : ""
  if (/Session[._]?NotFound/i.test(tag) || /Session[._]?NotFound/i.test(name)) return true
  const message = typeof value.message === "string" ? value.message : String(error)
  return /session.*not found|not found.*session/i.test(message)
}

export function isUsableCoordinatorSession(session: unknown): boolean {
  if (!session || typeof session !== "object") return false
  const value = session as Record<string, unknown>
  const time = value.time && typeof value.time === "object" ? (value.time as Record<string, unknown>) : {}
  return typeof time.archived !== "number" || time.archived <= 0
}
