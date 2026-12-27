import { Plugin } from "@opencode/plugin"
import { OneCoordinatorRpc } from "./rpc"
import { registerContextHook } from "./lib/context"
import { createRelay } from "./lib/relay"
import { createRuntime, CoordinatorTargetError } from "./lib/runtime"
import { createStateStore } from "./lib/state"
import { registerTools } from "./lib/tools"

export default Plugin.define({
  id: "one-coordinator",
  async setup(ctx: any) {
    const store = createStateStore(ctx)
    await store.read()
    const runtime = createRuntime(ctx, store)

    const registration = await ctx.rpc.register(OneCoordinatorRpc, {
      snapshot: async () => runtime.snapshot(),
      setCoordinator: async (input: { sessionID: string }, context: any) => {
        try {
          return await runtime.setCoordinator(input.sessionID)
        } catch (error) {
          if (error instanceof CoordinatorTargetError) {
            return context.error("invalid_target", error.message, { message: error.message })
          }
          throw error
        }
      },
    })

    runtime.setEmitter(async () => {
      await registration.events.emit("changed", {})
    })
    await registerTools(ctx, runtime, { observed: runtime.observed })
    const contextHook = await registerContextHook(ctx, runtime)
    const relay = createRelay(ctx, runtime)
    await relay.start()
    const startupTimer = setTimeout(() => {
      void relay.reconcile()
    }, 0)
    await runtime.reconcileCoordinatorPointer()

    return async () => {
      clearTimeout(startupTimer)
      await relay.stop()
      await contextHook.dispose()
      await registration.dispose()
    }
  },
})
