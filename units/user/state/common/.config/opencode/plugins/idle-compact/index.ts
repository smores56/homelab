import { Plugin } from "@opencode/plugin"

const IDLE_MS = 50 * 60 * 1000

export default Plugin.define({
  id: "idle-compact",
  setup(ctx) {
    const timers = new Map<string, ReturnType<typeof setTimeout>>()
    // Only turns that ran a model step re-arm the timer; a compaction-only
    // execution must not trigger another compaction 50 minutes later.
    const ranStep = new Set<string>()
    const controller = new AbortController()

    const clearTimer = (sessionID: string) => {
      const timer = timers.get(sessionID)
      if (timer === undefined) return
      clearTimeout(timer)
      timers.delete(sessionID)
    }

    const scheduleCompaction = (sessionID: string) => {
      clearTimer(sessionID)
      const timer = setTimeout(() => {
        timers.delete(sessionID)
        void ctx.session.compact({ sessionID }).catch((error) => {
          console.error(`idle-compact: failed to compact ${sessionID}`, error)
        })
      }, IDLE_MS)
      timers.set(sessionID, timer)
    }

    const listen = async () => {
      for await (const event of ctx.event.subscribe({
        signal: controller.signal,
        types: [
          "session.execution.started",
          "session.step.started",
          "session.execution.succeeded",
          "session.execution.failed",
          "session.execution.interrupted",
        ],
      })) {
        const { sessionID } = event.data
        if (event.type === "session.execution.started") {
          clearTimer(sessionID)
          ranStep.delete(sessionID)
        } else if (event.type === "session.step.started") {
          ranStep.add(sessionID)
        } else if (ranStep.delete(sessionID)) {
          scheduleCompaction(sessionID)
        } else {
          clearTimer(sessionID)
        }
      }
    }

    void listen().catch((error) => {
      if (!controller.signal.aborted) console.error("idle-compact: event listener failed", error)
    })

    return () => {
      controller.abort()
      for (const timer of timers.values()) clearTimeout(timer)
      timers.clear()
    }
  },
})
