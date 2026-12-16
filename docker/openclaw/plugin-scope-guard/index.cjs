"use strict";

// OpenClaw merges every enabled workspace MCP bundle into every agent, so a
// tutor can see the other courses' server prefixes. Wiki and source reads
// across courses are intended; writes and assessment reads are not. This guard
// runs before every tool call and rejects a scoped write or assessment read
// whose prefix does not match the calling agent.
//
// The study service enforces the token's scope as the second layer: even if
// this guard were removed, a token can only write and read assessments in its
// own course (ATLAS can read all progress). The guard keeps one agent from
// borrowing another agent's token in the first place.

const SCOPED_TOOL = /^atlas-([a-z0-9_-]+)__(.+)$/;
const WRITE_TOOLS = new Set([
  "wiki_apply",
  "wiki_propose",
  "review_submit",
  "review_decide",
  "quiz_generate",
  "quiz_grade",
  "quiz_progress_save",
  "sandbox_run",
]);
// A review decision is the human approval of a proposal and durable quiz
// progress is ATLAS-orchestrated state, so only ATLAS may write them. The study
// service also rejects a non-ATLAS token; this rule stops a tutor from
// borrowing the ATLAS prefix (or its own) at the gateway first.
const ATLAS_ONLY_WRITE_TOOLS = new Set(["review_decide", "quiz_progress_save"]);
const ASSESSMENT_READ_TOOLS = new Set([
  "quiz_get",
  "quiz_attempts",
  "quiz_progress_get",
  "progress_get",
  "mastery_get",
  "review_status",
]);

module.exports = {
  id: "atlas-scope-guard",
  name: "ATLAS scope guard",
  description:
    "Blocks an agent from writing, deciding approvals, or reading assessments through another agent's scoped MCP prefix.",
  configSchema: {
    type: "object",
    additionalProperties: false,
    properties: {},
  },
  register(api) {
    api.on(
      "before_tool_call",
      (event, ctx) => {
        const match = SCOPED_TOOL.exec(event.toolName);
        if (!match) return;
        const [, scope, tool] = match;
        const isWrite = WRITE_TOOLS.has(tool);
        if (!isWrite && !ASSESSMENT_READ_TOOLS.has(tool)) return;

        const kind = isWrite ? "write" : "assessment read";
        const agentId = ctx && typeof ctx.agentId === "string" ? ctx.agentId.trim() : "";
        if (!agentId) {
          return {
            block: true,
            blockReason:
              `Cross-scope ${kind} blocked: the calling agent is unknown, so the scope guard cannot verify the target.`,
          };
        }
        if (ATLAS_ONLY_WRITE_TOOLS.has(tool) && (scope !== "atlas" || agentId !== "atlas")) {
          return {
            block: true,
            blockReason:
              `ATLAS-only write blocked: ${event.toolName} may be called only by the atlas agent through its own prefix.`,
          };
        }
        if (scope === agentId) return;

        const rule = isWrite
          ? `may write only to atlas-${agentId}__*; wiki and source reads remain cross-course.`
          : `may read assessments only through atlas-${agentId}__*; wiki and source reads remain cross-course.`;
        return {
          block: true,
          blockReason:
            `Cross-scope ${kind} blocked: ${agentId} ${rule} ` +
            `${event.toolName} belongs to ${scope}.`,
        };
      },
      { priority: 1000 },
    );
  },
};
