const { test } = require("node:test");
const assert = require("node:assert/strict");
const { readChatStream } = require("../app/static/js/chat_stream.js");

const finalData = { session: { id: 7 }, user_message: { id: 10 }, assistant_message: { content: "Привет 🐍" } };
const line = (event) => JSON.stringify(event) + "\n";
const response = (chunks, cancel = () => {}) => new Response(new ReadableStream({
  start(controller) { chunks.forEach((chunk) => controller.enqueue(chunk)); controller.close(); },
  cancel,
}));

test("UTF-8 and NDJSON split at every byte; final frame without newline", async () => {
  const encoded = new TextEncoder().encode(
    line({ type: "delta", text: "Привет " }) + line({ type: "delta", text: "🐍" }) +
    JSON.stringify({ type: "done", data: finalData }),
  );
  let text = "";
  const result = await readChatStream(response(Array.from(encoded, (byte) => Uint8Array.of(byte))), (part) => { text += part; });
  assert.equal(text, "Привет 🐍");
  assert.deepEqual(result, finalData);
});

test("first text is delivered while the response is still open", async () => {
  let controller;
  const result = readChatStream(new Response(new ReadableStream({ start(value) { controller = value; } })), (text) => {
    assert.equal(text, "Сразу");
    controller.enqueue(new TextEncoder().encode(line({ type: "done", data: finalData })));
  });
  controller.enqueue(new TextEncoder().encode(line({ type: "delta", text: "Сразу" })));
  assert.deepEqual(await result, finalData);
});

test("truncated stream is an error", async () => {
  await assert.rejects(readChatStream(response([new TextEncoder().encode(line({ type: "delta", text: "часть" }))])), /оборвалось/);
});

test("error frame after a delta is propagated", async () => {
  await assert.rejects(readChatStream(response([new TextEncoder().encode(
    line({ type: "delta", text: "часть" }) + line({ type: "error", message: "Таймаут" }),
  )])), /Таймаут/);
});

test("malformed and HTTP errors are rejected", async () => {
  await assert.rejects(readChatStream(response([new TextEncoder().encode("{bad}\n")])), /повреждённый/);
  await assert.rejects(readChatStream(new Response('{"detail":"Нет модели"}', { status: 503 })), /Нет модели/);
});

test("abort releases the reader and remains an AbortError", async () => {
  let controller;
  const pending = readChatStream(new Response(new ReadableStream({ start(value) { controller = value; } })));
  controller.error(new DOMException("Aborted", "AbortError"));
  await assert.rejects(pending, { name: "AbortError" });
});
