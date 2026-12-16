"use strict";

const assert = require("node:assert/strict");
const test = require("node:test");

const plugin = require("./index.cjs");

function beforeToolCall() {
  let handler;
  const api = {
    on(event, callback) {
      assert.equal(event, "before_tool_call");
      handler = callback;
    },
  };
  plugin.register(api);
  assert.equal(typeof handler, "function");
  return handler;
}

const handler = beforeToolCall();

function call(toolName, agentId) {
  return handler({ toolName }, agentId === undefined ? {} : { agentId });
}

const ASSESSMENT_READ_TOOLS = [
  "quiz_get",
  "quiz_attempts",
  "quiz_progress_get",
  "progress_get",
  "mastery_get",
  "review_status",
];

test("allows cross-course wiki and source reads through any scoped prefix", () => {
  for (const tool of ["source_search", "source_get_page", "wiki_get", "wiki_index"]) {
    assert.equal(call(`atlas-codd__${tool}`, "ada"), undefined);
  }
  assert.equal(call("atlas-codd__user_profile", "ada"), undefined);
});

test("allows an agent to write through its own prefix", () => {
  for (const tool of [
    "wiki_apply",
    "wiki_propose",
    "review_submit",
    "quiz_generate",
    "quiz_grade",
    "sandbox_run",
  ]) {
    assert.equal(call(`atlas-ada__${tool}`, "ada"), undefined);
  }
});

test("allows assessment reads through the caller's own prefix", () => {
  for (const tool of ASSESSMENT_READ_TOOLS) {
    assert.equal(call(`atlas-ada__${tool}`, "ada"), undefined);
  }
  assert.equal(call("atlas-atlas__quiz_get", "atlas"), undefined);
  assert.equal(call("atlas-atlas__quiz_attempts", "atlas"), undefined);
  assert.equal(call("atlas-atlas__quiz_progress_get", "atlas"), undefined);
  assert.equal(call("atlas-atlas__progress_get", "atlas"), undefined);
  assert.equal(call("atlas-atlas__mastery_get", "atlas"), undefined);
  assert.equal(call("atlas-atlas__review_status", "atlas"), undefined);
});

test("allows only ATLAS to decide review items or save quiz progress", () => {
  for (const tool of ["review_decide", "quiz_progress_save"]) {
    assert.equal(call(`atlas-atlas__${tool}`, "atlas"), undefined);

    for (const agentId of ["ada", "euler", "turing", "codd", "shannon", "berners"]) {
      const own = call(`atlas-${agentId}__${tool}`, agentId);
      assert.equal(own.block, true);
      assert.match(own.blockReason, /ATLAS-only write blocked/);

      const borrowed = call(`atlas-atlas__${tool}`, agentId);
      assert.equal(borrowed.block, true);
      assert.match(borrowed.blockReason, /ATLAS-only write blocked/);
    }

    const wrongAtlasPrefix = call(`atlas-ada__${tool}`, "atlas");
    assert.equal(wrongAtlasPrefix.block, true);
    assert.match(wrongAtlasPrefix.blockReason, /ATLAS-only write blocked/);

    const unknown = call(`atlas-atlas__${tool}`);
    assert.equal(unknown.block, true);
    assert.match(unknown.blockReason, /calling agent is unknown/);
  }
});

test("blocks every scoped write through another agent's prefix", () => {
  for (const tool of [
    "wiki_apply",
    "wiki_propose",
    "review_submit",
    "quiz_generate",
    "quiz_grade",
    "sandbox_run",
  ]) {
    const result = call(`atlas-codd__${tool}`, "ada");
    assert.equal(result.block, true);
    assert.match(result.blockReason, /Cross-scope write blocked/);
  }
});

test("blocks assessment reads through another agent's prefix", () => {
  for (const tool of ASSESSMENT_READ_TOOLS) {
    const result = call(`atlas-codd__${tool}`, "ada");
    assert.equal(result.block, true);
    assert.match(result.blockReason, /Cross-scope assessment read blocked/);
  }
});

test("fails closed when the calling agent is unknown", () => {
  for (const tool of ["wiki_apply", "review_decide", "progress_get"]) {
    const result = call(`atlas-ada__${tool}`);
    assert.equal(result.block, true);
    assert.match(result.blockReason, /calling agent is unknown/);
  }
});

test("leaves native and wiki read-only tools untouched", () => {
  assert.equal(call("sessions_spawn", "atlas"), undefined);
  assert.equal(call("atlas-ada__wiki_get", "atlas"), undefined);
});
