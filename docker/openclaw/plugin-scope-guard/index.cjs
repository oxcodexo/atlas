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
  "quiz_generate",
  "quiz_grade",
  "sandbox_run",
]);
const ASSESSMENT_READ_TOOLS = new Set([
  "quiz_get",
  "progress_get",
  "mastery_get",
  "review_status",
]);

module.exports = {
  id: "atlas-scope-guard",
  name: "ATLAS scope guard",
  description:
    "Blocks an agent from writing or reading assessments through another agent's scoped MCP prefix.",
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
