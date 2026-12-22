import { sharedWorkerStatusMap, type WorkerStatusMap } from "./activity"
import {
  buildSnapshot,
  findTask,
  isMissingSessionError,
  isUsableCoordinatorSession,
  isWorkerSession,
  type CoordinatorSnapshot,
  type CoordinatorState,
  type StateMutationHelpers,
  type StateStore,
} from "./state"

export class CoordinatorTargetError extends Error {
  constructor(message: string) {
    super(message)
    this.name = "CoordinatorTargetError"
  }
}

export interface SessionLookup {
  exists: boolean
  session: Record<string, any> | null
  missing: boolean
}

export interface CoordinatorRuntime {
  ctx: any
  store: StateStore
  observed: WorkerStatusMap
  setEmitter(emit: () => Promise<void>): void
  emitChanged(): Promise<void>
  setNoticeFlusher(flush: () => Promise<void>): void
  flushPendingNotices(): Promise<void>
  readState(): Promise<CoordinatorState>
  mutate<T>(
    fn: (draft: CoordinatorState, helpers: StateMutationHelpers) => Promise<T> | T,
  ): Promise<T>
  lookupSession(sessionID: string): Promise<SessionLookup>
  validateCoordinatorTarget(state: CoordinatorState, sessionID: string): Promise<Record<string, any>>
  reconcileCoordinatorPointer(): Promise<boolean>
  snapshot(): Promise<CoordinatorSnapshot>
  setCoordinator(sessionID: string): Promise<CoordinatorSnapshot>
}

export function createRuntime(ctx: any, store: StateStore): CoordinatorRuntime {
  let emitter: (() => Promise<void>) | null = null
  let noticeFlusher: (() => Promise<void>) | null = null

  const runtime: CoordinatorRuntime = {
    ctx,
    store,
    observed: sharedWorkerStatusMap(),
    setEmitter(emit) {
      emitter = emit
    },
    async emitChanged() {
      if (!emitter) return
      try {
        await emitter()
      } catch (error) {
        console.error("one-coordinator: failed to emit changed event", error)
      }
    },
    setNoticeFlusher(flush) {
      noticeFlusher = flush
    },
    async flushPendingNotices() {
      if (!noticeFlusher) return
      try {
        await noticeFlusher()
      } catch (error) {
        console.error("one-coordinator: notice flush failed", error)
      }
    },
    async readState() {
      return runtime.store.read()
    },
    async mutate(fn) {
      const result = await runtime.store.withStateMutation(fn)
      await runtime.emitChanged()
      return result
    },
    async lookupSession(sessionID) {
      try {
        const session = await ctx.session.get({ sessionID })
        if (!session || typeof session !== "object") {
          return { exists: false, session: null, missing: true }
        }
        return { exists: true, session, missing: false }
      } catch (error) {
        if (isMissingSessionError(error)) {
          return { exists: false, session: null, missing: true }
        }
        const value = error as Record<string, unknown> | null
        const message =
          value && typeof value.message === "string"
            ? value.message
            : error instanceof Error
              ? error.message
              : String(error ?? "")
        if (!message || /Expected a string starting with "ses"/.test(message)) {
          return { exists: false, session: null, missing: true }
        }
        throw error
      }
    },
    async validateCoordinatorTarget(state, sessionID) {
      if (typeof sessionID !== "string" || sessionID.trim().length === 0) {
        throw new CoordinatorTargetError("Coordinator target session ID is required")
      }
      let lookup: SessionLookup
      try {
        lookup = await runtime.lookupSession(sessionID)
      } catch (error) {
        const message = error instanceof Error ? error.message : String(error)
        throw new CoordinatorTargetError(`Could not validate session ${sessionID}: ${message}`)
      }
      if (!lookup.exists || !lookup.session) {
        throw new CoordinatorTargetError(`Session not found: ${sessionID}`)
      }
      if (!isUsableCoordinatorSession(lookup.session)) {
        throw new CoordinatorTargetError(`Session is archived: ${sessionID}`)
      }
      if (isWorkerSession(state, sessionID)) {
        throw new CoordinatorTargetError(
          `Session ${sessionID} is a worker session owned by one-coordinator and cannot be the coordinator`,
        )
      }
      return lookup.session
    },
    async reconcileCoordinatorPointer() {
      const state = await runtime.readState()
      const sessionID = state.coordinatorSessionID
      if (!sessionID) return false
      let lookup: SessionLookup
      try {
        lookup = await runtime.lookupSession(sessionID)
      } catch (error) {
        console.error("one-coordinator: failed to check coordinator session", error)
        return false
      }
      const stale = !lookup.exists || !lookup.session || !isUsableCoordinatorSession(lookup.session)
      if (!stale) return false
      await runtime.mutate((draft) => {
        if (draft.coordinatorSessionID === sessionID) draft.coordinatorSessionID = null
      })
      return true
    },
    async snapshot() {
      await runtime.reconcileCoordinatorPointer()
      return buildSnapshot(await runtime.readState())
    },
    async setCoordinator(sessionID) {
      await runtime.mutate(async (draft) => {
        await runtime.validateCoordinatorTarget(draft, sessionID)
        draft.coordinatorSessionID = sessionID
      })
      await runtime.flushPendingNotices()
      return buildSnapshot(await runtime.readState())
    },
  }

  return runtime
}

export { findTask }
