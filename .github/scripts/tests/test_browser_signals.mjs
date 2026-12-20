import assert from "node:assert/strict";
import { EventEmitter } from "node:events";
import test from "node:test";
import { observeTransport, probeBrowser } from "../streamlit_browser.mjs";

const origin = "https://careerhub.test";

function open(page, url) {
  const socket = new EventEmitter();
  socket.url = () => url;
  page.emit("websocket", socket);
  return socket;
}

test("only received Streamlit data establishes transport activity", () => {
  const page = new EventEmitter();
  const state = observeTransport(page, origin);
  for (const url of [
    "wss://other.test/_stcore/stream", "wss://careerhub.test/events",
    "ws://careerhub.test/_stcore/stream", "wss://careerhub.test:9090/_stcore/stream",
  ]) open(page, url).emit("framereceived", { payload: "private" });
  assert.equal(state.socket, "not-observed");
  const stream = open(page, "wss://careerhub.test/~/+/_stcore/stream?session=private");
  assert.equal(state.socket, "opened");
  stream.emit("socketerror", "private");
  assert.equal(state.socket, "error");
  open(page, "wss://careerhub.test/_stcore/stream").emit("framereceived", { payload: "private" });
  assert.deepEqual(state, { socket: "received" });
});

test("a foreign top-level landing page cannot pass the browser check", async () => {
  const page = new EventEmitter();
  const foreign = { url: () => "https://other.test/?secret=private" };
  page.mainFrame = () => foreign;
  page.goto = async () => {
    page.emit("framenavigated", foreign);
    return { status: () => 200, ok: () => true };
  };
  const browser = { newContext: async () => ({ newPage: async () => page, close: async () => {} }) };
  const result = await probeBrowser(browser, origin);
  assert.equal(result.status, "unexpected-origin");
  assert.equal(result.httpStatus, 200);
  assert.ok(!JSON.stringify(result).includes("private"));
});
