import { Rpc } from "@opencode/plugin/rpc"

const nullableString = { anyOf: [{ type: "string" }, { type: "null" }] } as const
const nullableInteger = { anyOf: [{ type: "integer" }, { type: "null" }] } as const
const stringArray = { type: "array", items: { type: "string" } } as const
const blockedEnum = { enum: ["waiting-permission", "waiting-question", "error", null] } as const

const briefSchema = {
  type: "object",
  properties: {
    goal: { type: "string" },
    phase: { type: "string" },
    nextStep: { type: "string" },
    constraints: stringArray,
    decisions: stringArray,
  },
  required: ["goal", "phase", "nextStep", "constraints", "decisions"],
  additionalProperties: false,
} as const

const noteSchema = {
  type: "object",
  properties: {
    id: { type: "string" },
    title: { type: "string" },
    text: { type: "string" },
    source: { type: "string" },
    createdAt: { type: "string" },
  },
  required: ["id", "title", "text", "source", "createdAt"],
  additionalProperties: false,
} as const

const taskSchema = {
  type: "object",
  properties: {
    id: { type: "string" },
    title: { type: "string" },
    state: { enum: ["queued", "open", "done", "dropped"] },
    mode: { enum: ["read", "write"] },
    directory: nullableString,
    workerSessionID: nullableString,
    noteIDs: stringArray,
    createdAt: { type: "string" },
    updatedAt: { type: "string" },
    delegatedAt: nullableString,
    finishedAt: nullableString,
    closingNote: nullableString,
    round: { type: "integer" },
    blocked: blockedEnum,
    reportReady: { type: "boolean" },
    unreadReports: { type: "integer" },
    lastReportAt: nullableString,
  },
  required: [
    "id",
    "title",
    "state",
    "mode",
    "directory",
    "workerSessionID",
    "noteIDs",
    "createdAt",
    "updatedAt",
    "delegatedAt",
    "finishedAt",
    "closingNote",
    "round",
    "blocked",
    "reportReady",
    "unreadReports",
    "lastReportAt",
  ],
  additionalProperties: false,
} as const

const reportSchema = {
  type: "object",
  properties: {
    taskID: { type: "string" },
    round: { type: "integer" },
    preview: { type: "string" },
    createdAt: { type: "string" },
    unread: { type: "boolean" },
  },
  required: ["taskID", "round", "preview", "createdAt", "unread"],
  additionalProperties: false,
} as const

const noticeSchema = {
  type: "object",
  properties: {
    id: { type: "string" },
    taskID: { type: "string" },
    kind: { enum: ["report", "blocked", "error"] },
    round: nullableInteger,
    condition: blockedEnum,
    attempts: { type: "integer" },
    lastError: nullableString,
    createdAt: { type: "string" },
  },
  required: ["id", "taskID", "kind", "round", "condition", "attempts", "lastError", "createdAt"],
  additionalProperties: false,
} as const

const relayErrorSchema = {
  anyOf: [
    {
      type: "object",
      properties: {
        taskID: nullableString,
        sessionID: nullableString,
        message: { type: "string" },
        at: { type: "string" },
      },
      required: ["taskID", "sessionID", "message", "at"],
      additionalProperties: false,
    },
    { type: "null" },
  ],
} as const

const snapshotSchema = {
  type: "object",
  properties: {
    coordinatorSessionID: nullableString,
    brief: briefSchema,
    notes: { type: "array", items: noteSchema },
    tasks: { type: "array", items: taskSchema },
    reports: { type: "array", items: reportSchema },
    pendingNotices: { type: "array", items: noticeSchema },
    pendingNoticeCount: { type: "integer" },
    relayError: relayErrorSchema,
    workerSessionIDs: stringArray,
  },
  required: [
    "coordinatorSessionID",
    "brief",
    "notes",
    "tasks",
    "reports",
    "pendingNotices",
    "pendingNoticeCount",
    "relayError",
    "workerSessionIDs",
  ],
  additionalProperties: false,
} as const

export const OneCoordinatorRpc = Rpc.define({
  id: "one-coordinator",
  methods: {
    snapshot: {
      input: { type: "object", properties: {}, additionalProperties: false },
      output: snapshotSchema,
    },
    setCoordinator: {
      input: {
        type: "object",
        properties: { sessionID: { type: "string" } },
        required: ["sessionID"],
        additionalProperties: false,
      },
      output: snapshotSchema,
      errors: {
        invalid_target: {
          type: "object",
          properties: { message: { type: "string" } },
          required: ["message"],
          additionalProperties: false,
        },
      },
    },
  },
  events: {
    changed: {
      schema: { type: "object", additionalProperties: false },
    },
  },
})
