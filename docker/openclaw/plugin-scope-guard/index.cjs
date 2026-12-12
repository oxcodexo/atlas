"use strict";

// OpenClaw merges every enabled workspace MCP bundle into every agent, so a
// tutor can see the other courses' server prefixes. Reads across courses are
// intended; writes are not. This guard runs before every tool call and rejects
// a scoped write whose prefix does not match the calling agent.
//
// The study service enforces the token's write scope as the second layer: even
// if this guard were removed, a token can only write its own course. The guard
// keeps one agent from borrowing another agent's token in the first place.

const SCOPED_TOOL = /^atlas-([a-z0-9_-]+)__(.+)$/;
const WRITE_TOOLS = new Set([
  "wiki_apply",
  "wiki_propose",
  "review_submit",
  "quiz_generate",
  "quiz_grade",
]);

module.exports = {
  id: "atlas-scope-guard",
  name: "ATLAS scope guard",
  description: "Blocks an agent from writing through another agent's scoped MCP prefix.",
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
        if (!WRITE_TOOLS.has(tool)) return;

        const agentId = ctx && typeof ctx.agentId === "string" ? ctx.agentId.trim() : "";
        if (!agentId) {
          return {
            block: true,
            blockReason:
              "Cross-scope write blocked: the calling agent is unknown, so the scope guard cannot verify the write target.",
          };
        }
        if (scope === agentId) return;

        return {
          block: true,
          blockReason:
            `Cross-scope write blocked: ${agentId} may write only to atlas-${agentId}__*; ` +
            `${event.toolName} belongs to ${scope}. Reads across courses are allowed.`,
        };
      },
      { priority: 1000 },
    );
  },
};
