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

test("allows cross-course reads through any scoped prefix", () => {
  for (const tool of [
    "source_search",
    "source_get_page",
    "wiki_get",
    "user_profile",
    "progress_get",
    "mastery_get",
  ]) {
    assert.equal(call(`atlas-codd__${tool}`, "ada"), undefined);
  }
});

test("allows an agent to write through its own prefix", () => {
  for (const tool of [
    "wiki_apply",
    "wiki_propose",
    "review_submit",
    "quiz_generate",
    "quiz_grade",
  ]) {
    assert.equal(call(`atlas-ada__${tool}`, "ada"), undefined);
  }
});

test("blocks every scoped write through another agent's prefix", () => {
  for (const tool of [
    "wiki_apply",
    "wiki_propose",
    "review_submit",
    "quiz_generate",
    "quiz_grade",
  ]) {
    const result = call(`atlas-codd__${tool}`, "ada");
    assert.equal(result.block, true);
    assert.match(result.blockReason, /Cross-scope write blocked/);
  }
});

test("fails closed when the calling agent is unknown", () => {
  const result = call("atlas-ada__wiki_apply");
  assert.equal(result.block, true);
  assert.match(result.blockReason, /calling agent is unknown/);
});

test("leaves native and read-only tools untouched", () => {
  assert.equal(call("sessions_spawn", "atlas"), undefined);
  assert.equal(call("atlas-ada__review_status", "atlas"), undefined);
});
