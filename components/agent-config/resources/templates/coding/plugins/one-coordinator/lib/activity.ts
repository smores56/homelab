import { isMissingSessionError } from "./state"

export type BlockedStatus = "waiting-permission" | "waiting-question" | "error"

export type LiveStatus = "busy" | "idle" | BlockedStatus | "missing" | "unknown"

export type WorkerStatusMap = Map<string, LiveStatus>

const OBSERVED_KEY = "__oneCoordinatorObservedStatus"

export function sharedWorkerStatusMap(): WorkerStatusMap {
  const store = globalThis as Record<string, unknown>
  if (!(store[OBSERVED_KEY] instanceof Map)) store[OBSERVED_KEY] = new Map<string, LiveStatus>()
  return store[OBSERVED_KEY] as WorkerStatusMap
}

export interface WorkerActivity {
  exists: boolean
  status: LiveStatus
  session: Record<string, any> | null
}

function listItems(value: unknown): unknown[] {
  if (Array.isArray(value)) return value
  if (value && typeof value === "object") {
    const data = (value as Record<string, unknown>).data
    if (Array.isArray(data)) return data
  }
  return []
}

export function isBlockedStatus(status: LiveStatus): boolean {
  return status === "waiting-permission" || status === "waiting-question" || status === "error"
}

export function isActiveStatus(status: LiveStatus): boolean {
  return (
    status === "busy" ||
    status === "waiting-permission" ||
    status === "waiting-question" ||
    status === "error"
  )
}

export async function probeWorker(ctx: any, sessionID: string): Promise<WorkerActivity> {
  let session: Record<string, any> | null = null
  try {
    session = await ctx.session.get({ sessionID })
  } catch (error) {
    if (isMissingSessionError(error)) {
      return { exists: false, status: "missing", session: null }
    }
    const value = error as Record<string, unknown> | null
    const message =
      value && typeof value.message === "string"
        ? value.message
        : error instanceof Error
          ? error.message
          : String(error ?? "")
    if (!message || /Session.*NotFound|Expected a string starting with "ses"/i.test(message)) {
      return { exists: false, status: "missing", session: null }
    }
    throw error
  }
  if (!session || typeof session !== "object") {
    return { exists: false, status: "missing", session: null }
  }

  try {
    const pendingPermissions = await ctx.permission.list({ sessionID })
    if (listItems(pendingPermissions).length > 0) {
      return { exists: true, status: "waiting-permission", session }
    }
  } catch {
    // A transient permission-list failure must not be read as idle.
  }

  try {
    const pendingForms = await ctx.session.form.list({ sessionID })
    if (listItems(pendingForms).length > 0) {
      return { exists: true, status: "waiting-question", session }
    }
  } catch {
    // Fall through to persisted status fields.
  }

  const time = session.time && typeof session.time === "object" ? session.time : {}
  const busy = typeof time.busy === "number" ? time.busy : 0
  const idle = typeof time.idle === "number" ? time.idle : 0
  if (busy > idle && session.outcome !== "failed") {
    return { exists: true, status: "busy", session }
  }
  if (session.outcome === "failed") {
    return { exists: true, status: "error", session }
  }
  return { exists: true, status: "idle", session }
}

export async function workerActivity(
  ctx: any,
  observed: WorkerStatusMap,
  sessionID: string,
): Promise<WorkerActivity> {
  const host = await probeWorker(ctx, sessionID)
  if (host.status === "missing") return host
  if (
    host.status === "waiting-permission" ||
    host.status === "waiting-question" ||
    host.status === "error" ||
    host.status === "busy"
  ) {
    observed.set(sessionID, host.status)
    return host
  }
  const live = observed.get(sessionID)
  if (live === "busy" || live === "waiting-permission" || live === "waiting-question" || live === "error") {
    return { ...host, status: live }
  }
  observed.set(sessionID, "idle")
  return host
}
