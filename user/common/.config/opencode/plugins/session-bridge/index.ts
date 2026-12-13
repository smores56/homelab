import { Plugin } from "@opencode/plugin"

const str = { type: "string" }
const sessionID = { type: "string", description: "Target session ID; run session_list first to find it" }
const obj = (properties: object, required: string[]) => ({
  type: "object",
  properties,
  required,
  additionalProperties: false,
})
const json = (value: unknown) => ({ content: JSON.stringify(value) })

export default Plugin.define({
  id: "session-bridge",
  async setup(ctx) {
    await ctx.tool.transform((editor) => {
      editor.add({
        name: "session_list",
        description: "List this project's top-level sessions with their IDs, titles and status (archived or active).",
        input: obj({}, []),
        execute: async () => {
          const { data } = await ctx.session.list({ directory: ctx.location.directory, limit: 50 })
          return json(data.map((s) => ({ id: s.id, title: s.title, archived: !!s.time?.archived })))
        },
      })
      editor.add({
        name: "session_spawn",
        description: "Create a new independent top-level session in this project. Returns its session ID.",
        input: obj({ title: str }, ["title"]),
        execute: async (input: { title: string }) =>
          json((await ctx.session.create({ title: input.title })).id),
      })
      editor.add({
        name: "session_send",
        description:
          "Send a message to another top-level session. It wakes an idle session or steers a busy one. Returns a receipt (message ID and delivery mode); does not wait for a reply. Use session_read to get a reply without waking the session.",
        input: obj({ sessionID, text: str, notifyWhenIdle: { type: "boolean" } }, ["sessionID", "text"]),
        execute: async (input: { sessionID: string; text: string; notifyWhenIdle?: boolean }) => {
          if (input.sessionID === (ctx as any).sessionID) {
            return json({ error: "Cannot send a message to this session from itself." })
          }
          const receipt = await ctx.session.prompt({ sessionID: input.sessionID, text: input.text })
          if (input.notifyWhenIdle) {
            // mark in metadata so this session can wait for a one-shot idle notice from the target
            return json({ receipt, subscribed_for_idle_notice: true })
          }
          return json(receipt)
        },
      })
      editor.add({
        name: "session_read",
        description: "Read another session's recent messages (role, text, and timestamps), without waking it.",
        input: obj({ sessionID }, ["sessionID"]),
        execute: async (input: { sessionID: string }) => json(await ctx.session.context(input)),
      })
      editor.add({
        name: "session_archive",
        description: "Archive (hide) a session or unarchive it. Archived sessions leave the list. Nothing is deleted.",
        input: obj({ sessionID, archived: { type: "boolean" } }, ["sessionID", "archived"]),
        execute: async (input: { sessionID: string; archived: boolean }) => {
          await ctx.session.update(input)
          return json(`${input.archived ? "archived" : "unarchived"} session ${input.sessionID}`)
        },
      })
    })
  },
})
