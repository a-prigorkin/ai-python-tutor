const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { JSDOM } = require("jsdom");

const tick = () => new Promise((resolve) => setImmediate(resolve));
const deferred = () => {
  let resolve, reject;
  const promise = new Promise((yes, no) => { resolve = yes; reject = no; });
  return { promise, resolve, reject };
};
const read = (name) => fs.readFileSync(path.join(__dirname, "../app/static/js", name), "utf8");

async function page(html, script, setup = () => {}) {
  const dom = new JSDOM(html, { url: "http://localhost/", runScripts: "outside-only" });
  await new Promise((resolve) => dom.window.addEventListener("load", resolve, { once: true }));
  const window = dom.window;
  window.eval(read("main.js"));
  const calls = [];
  window.PythonTeacherApp.showNotice = () => {};
  window.PythonTeacherApp.fetchJSON = (url, options) => {
    const item = { url, options, ...deferred() };
    calls.push(item);
    return item.promise;
  };
  window.PythonTeacherApp.createModelPicker = () => ({ busy: false, ready: true, setLocked() {} });
  window.confirm = () => true;
  setup(window);
  window.eval(read(script));
  window.document.dispatchEvent(new window.Event("DOMContentLoaded"));
  const el = (id) => window.document.getElementById(id);
  const input = (id, value) => { el(id).value = value; el(id).dispatchEvent(new window.Event("input")); };
  const submit = (id) => el(id).dispatchEvent(new window.Event("submit", { cancelable: true }));
  return { dom, window, calls, el, input, submit };
}

const exerciseHtml = `
<form id="exercise-generate-form"><input id="exercise-topic" value="Loops"><input id="exercise-difficulty" value="Легко"><button id="generate-exercise-button">Создать</button></form>
<form id="exercise-check-form"><input id="exercise-id" value="1"><textarea id="exercise-solution"></textarea><button id="check-exercise-button">Проверить</button></form>
<div id="exercise-card"></div><div id="exercise-title">A</div><div id="exercise-description"></div><div id="exercise-hint"></div>
<div id="exercise-topic-badge"></div><div id="exercise-difficulty-badge"></div><div id="exercise-feedback"></div><div id="practice-feedback-state"></div>
<div id="recent-exercises-list"><button id="a" class="recent-card" data-exercise-id="1" data-title="A"></button><button id="b" class="recent-card" data-exercise-id="2" data-title="B"></button></div>`;
const attempt = (solution = "pass", label = "grade A") => ({ attempt: { exercise_id: 1, solution, feedback_html: `<p>${label}</p>`, is_correct: true } });

test("exercise A response cannot grade B; each card retains its exact draft", async () => {
  const p = await page(exerciseHtml, "exercises.js");
  p.input("exercise-solution", "\n    print(1)  \n");
  p.submit("exercise-check-form");
  assert.equal(p.calls[0].options.body.solution, "\n    print(1)  \n");
  p.el("b").click();
  p.input("exercise-solution", "draft B");
  p.calls[0].resolve(attempt("\n    print(1)  \n"));
  await tick();
  assert.doesNotMatch(p.el("exercise-feedback").textContent, /grade A/);
  p.el("a").click();
  assert.equal(p.el("exercise-solution").value, "\n    print(1)  \n");
  assert.match(p.el("exercise-feedback").textContent, /grade A/);
  p.el("b").click();
  assert.equal(p.el("exercise-solution").value, "draft B");
  p.dom.window.close();
});

test("editing a solution invalidates its pending grade", async () => {
  const p = await page(exerciseHtml, "exercises.js");
  p.input("exercise-solution", "pass");
  p.submit("exercise-check-form");
  p.input("exercise-solution", "print(2)");
  p.calls[0].resolve(attempt());
  await tick();
  assert.doesNotMatch(p.el("exercise-feedback").textContent, /grade A/);
  assert.equal(p.el("check-exercise-button").disabled, false);
  p.dom.window.close();
});

test("generation preserves a draft edited while waiting", async () => {
  const p = await page(exerciseHtml, "exercises.js");
  p.submit("exercise-generate-form");
  p.input("exercise-solution", "new unsaved solution");
  p.calls[0].resolve({ exercise: { id: 3, title: "C", description: "C", difficulty: "Легко", topic: "x", hint: "x" } });
  await tick();
  assert.equal(p.el("exercise-id").value, "1");
  assert.equal(p.el("exercise-solution").value, "new unsaved solution");
  assert.ok(p.window.document.querySelector('[data-exercise-id="3"]'));
  p.dom.window.close();
});

const codeHtml = `<div data-code-assistant-root></div><div id="code-result"></div>
<button id="explain" class="code-action-button" data-endpoint="/explain">Explain</button>
<button id="debug" class="code-action-button" data-endpoint="/debug">Debug</button>`;

for (const order of ["old-first", "new-first"]) {
  test(`code tools apply only the latest action (${order})`, async () => {
    const p = await page(codeHtml, "code.js", (window) => {
      window.PythonTeacherApp.pythonLab = { getCode: () => "\n  print(1)\n" };
    });
    p.el("explain").click();
    p.el("debug").click();
    assert.equal(p.calls[0].options.body.code, "\n  print(1)\n");
    assert.equal(p.calls[0].options.signal.aborted, true);
    if (order === "old-first") {
      p.calls[0].resolve({ result_html: "old" });
      await tick();
      assert.equal(p.el("debug").disabled, true);
      p.calls[1].resolve({ result_html: "new" });
    } else {
      p.calls[1].resolve({ result_html: "new" });
      await tick();
      p.calls[0].reject(new Error("old failure"));
    }
    await tick();
    assert.equal(p.el("code-result").textContent, "new");
    assert.equal(p.el("debug").disabled, false);
    p.dom.window.close();
  });
}

test("a tool response is not presented as a review of edited code", async () => {
  let source = "print(1)";
  const p = await page(codeHtml, "code.js", (window) => {
    window.PythonTeacherApp.pythonLab = { getCode: () => source };
  });
  p.el("explain").click();
  source = "print(2)";
  p.calls[0].resolve({ result_html: "old code review" });
  await tick();
  assert.doesNotMatch(p.el("code-result").textContent, /old code review/);
  p.dom.window.close();
});

const chatHtml = `<div id="chat-workspace" data-active-session-id="7">
<form id="chat-form"><textarea id="chat-message"></textarea><button id="chat-submit-button">Отправить</button></form>
<div id="chat-generation-status" hidden><span class="chat-loading-spinner"></span><strong data-generation-label></strong></div><div id="chat-messages"></div><button id="chat-stop-button"></button><div id="chat-session-list"></div></div>`;
const finalChat = (blocks = []) => ({
  session: { id: 7, title: "A", message_count: 2, last_message_at: "2026-11-06T12:00:00Z" },
  user_message: { id: 10, role: "user", content: "Вопрос", created_at: "2026-11-06T12:00:00Z" },
  assistant_message: { id: 11, role: "assistant", content: "Ответ", rendered_html: "Ответ", code_blocks: blocks, created_at: "2026-11-06T12:00:00Z" },
});

test("normal submit shows the thinking indicator before the network responds", async () => {
  const request = deferred();
  let sent;
  const p = await page(chatHtml, "chat.js", (window) => {
    window.console.info = () => {};
    window.fetch = (url, options) => { sent = JSON.parse(options.body); return request.promise; };
    window.PythonTeacherStream = { readChatStream: async (value) => value };
  });
  p.input("chat-message", "Проверка отправки");
  p.submit("chat-form");
  assert.equal(sent.message, "Проверка отправки");
  assert.match(p.el("chat-generation-status").textContent, /Думаю над ответом/);
  assert.equal(p.el("chat-generation-status").hidden, false);
  assert.ok(p.window.document.querySelector(".chat-loading-spinner"));
  assert.equal(p.el("chat-submit-button").disabled, true);
  assert.equal(p.el("chat-message").value, "");
  request.resolve(finalChat());
  await tick();
  assert.equal(p.el("chat-generation-status").hidden, true);
  assert.equal(p.el("chat-submit-button").disabled, false);
  p.dom.window.close();
});

test("an incompatible cached helper produces a notice and preserves the draft", async () => {
  const notices = [];
  let requests = 0;
  const p = await page(chatHtml, "chat.js", (window) => {
    // Reproduce a new chat.js loaded alongside main.js from before the review.
    delete window.PythonTeacherApp.formatTimestamp;
    window.PythonTeacherApp.showNotice = (...args) => notices.push(args);
    window.fetch = () => { requests += 1; throw new Error("must not reach network"); };
  });
  p.input("chat-message", "Черновик до ошибки интерфейса");
  p.submit("chat-form");
  await tick();
  assert.equal(requests, 0);
  assert.equal(notices.length, 1);
  assert.match(notices[0][0], /formatTimestamp/);
  assert.equal(p.el("chat-message").value, "Черновик до ошибки интерфейса");
  assert.equal(p.el("chat-submit-button").disabled, false);
  assert.equal(p.el("chat-stop-button").hidden, true);
  p.dom.window.close();
});

for (const result of ["success", "error", "abort"]) {
  test(`external execution explanation preserves composer on ${result}`, async () => {
    const request = deferred();
    let sent;
    const p = await page(chatHtml, "chat.js", (window) => {
      window.console.info = () => {};
      window.fetch = (url, options) => { sent = JSON.parse(options.body); return request.promise; };
      window.PythonTeacherStream = { readChatStream: async (value) => value };
    });
    p.input("chat-message", "Independent draft");
    const pending = p.window.PythonTeacherApp.chatWorkspace.submitExternalMessage("Объясни ошибку", { executionId: 99 });
    assert.equal(sent.session_id, 7);
    assert.equal(sent.execution_id, 99);
    assert.equal(p.el("chat-message").value, "Independent draft");
    p.input("chat-message", "New draft while waiting");
    if (result === "success") request.resolve(finalChat());
    else request.reject(result === "abort" ? new DOMException("Aborted", "AbortError") : new Error("HTTP 503"));
    await pending.catch(() => {});
    assert.equal(p.el("chat-message").value, "New draft while waiting");
    p.dom.window.close();
  });
}

test("Python blocks retain exact text and only Python gets editor actions", async () => {
  const source = "\n    print(42)  \n\n";
  const loaded = [];
  const p = await page(chatHtml, "chat.js", (window) => {
    window.console.info = () => {};
    window.fetch = async () => finalChat([{ language: "python", code: source }, { language: "bash", code: "echo hi" }, { language: "py", code: "print(2)\n" }]);
    window.PythonTeacherStream = { readChatStream: async (value) => value };
    window.PythonTeacherApp.pythonLab = { setSessionContext() {}, loadCode: async (...args) => { loaded.push(args); } };
  });
  await p.window.PythonTeacherApp.chatWorkspace.submitExternalMessage("Пример");
  const buttons = p.window.document.querySelectorAll("[data-chat-load-code]");
  assert.equal(buttons.length, 2);
  buttons[0].click();
  await tick();
  assert.equal(loaded[0][0], source);
  assert.equal(loaded[0][1].source.messageId, 11);
  assert.equal(loaded[0][1].source.blockIndex, 0);
  p.dom.window.close();
});

test("switching to a saved conversation restores its code transfer actions", async () => {
  const source = "\n  saved code\n";
  let loaded;
  const p = await page(chatHtml, "chat.js", (window) => {
    window.PythonTeacherApp.pythonLab = { setSessionContext() {}, loadCode: async (code) => { loaded = code; } };
  });
  p.el("chat-session-list").innerHTML = '<button id="saved" data-chat-session-switch="8">Saved</button>';
  p.el("saved").click();
  p.calls[0].resolve({ session: { id: 8, title: "Saved", message_count: 1, created_at: "2026-11-06T12:00:00Z" }, messages: [
    { id: 9, role: "assistant", rendered_html: "Saved", created_at: "2026-11-06T12:00:00Z", code_blocks: [{ language: "python", code: source }] },
  ] });
  await tick();
  p.window.document.querySelector("[data-chat-load-code]").click();
  await tick();
  assert.equal(loaded, source);
  p.dom.window.close();
});

test("replacing an edited lab source can be cancelled or backed up and restored", async () => {
  const p = await page(`<section data-python-lab><textarea data-python-editor id="editor"></textarea><div data-python-status></div><div data-python-result></div>
  <button data-python-action="run"></button><button data-python-action="clear"></button><button id="restore" data-python-action="restore" hidden></button></section>`, "python_lab.js");
  p.input("editor", "\n  unsaved source\n");
  p.window.confirm = () => false;
  assert.equal(await p.window.PythonTeacherApp.pythonLab.loadCode("print(1)\n"), false);
  assert.equal(p.el("editor").value, "\n  unsaved source\n");
  p.window.confirm = () => true;
  await p.window.PythonTeacherApp.pythonLab.loadCode("print(1)\n");
  assert.equal(p.el("editor").value, "print(1)\n");
  p.el("restore").click();
  assert.equal(p.el("editor").value, "\n  unsaved source\n");
  p.dom.window.close();
});

test("UTC timestamps render consistently in UTC and UTC±5", async () => {
  const oldTZ = process.env.TZ;
  const p = await page("", "main.js");
  try {
    // Fixed offsets avoid depending on the Node distribution's IANA tzdata age.
    for (const [zone, expected] of [["UTC", "12:00"], ["Etc/GMT-5", "17:00"], ["Etc/GMT+5", "07:00"]]) {
      process.env.TZ = zone;
      assert.equal(p.window.PythonTeacherApp.formatTimestamp("2026-11-06T12:00:00Z"), expected);
    }
  } finally {
    if (oldTZ === undefined) delete process.env.TZ; else process.env.TZ = oldTZ;
    p.dom.window.close();
  }
});

test("new conversation preserves a code draft, clears output only on success, and restores it", async () => {
  const p = await page(`<section data-python-lab><textarea data-python-editor id="editor"></textarea><div data-python-guide id="guide"></div><div data-python-status id="status">Initial</div><div data-python-result id="result"></div>
  <button data-python-action="run"></button><button data-python-action="clear"></button><button data-python-action="restore" id="restore" hidden></button></section>`, "python_lab.js");
  p.input("editor", "\nprint('draft')\n");
  p.el("result").textContent="old stdout\n";
  const lab=p.window.PythonTeacherApp.pythonLab;
  assert.equal(lab.prepareNewSession(), true);
  assert.equal(p.el("editor").value,"\nprint('draft')\n");
  assert.equal(p.el("result").textContent,"old stdout\n");
  lab.setNavigationLocked(true);
  assert.equal(p.el("editor").readOnly,true);
  assert.equal(await lab.loadCode("print('replace')"),false);
  lab.clearForNewSession(); lab.setNavigationLocked(false);
  assert.equal(p.el("editor").value,"");
  assert.equal(p.el("result").textContent,"");
  assert.equal(p.el("guide").hidden,false);
  p.el("restore").click();
  assert.equal(p.el("editor").value,"\nprint('draft')\n");
  const storagePrototype=Object.getPrototypeOf(p.window.localStorage);
  storagePrototype.setItem=()=>{throw new Error("disk full");};
  assert.equal(lab.prepareNewSession(),false);
  assert.equal(p.el("editor").value,"\nprint('draft')\n");
  p.dom.window.close();
});

test("an old Python run cannot overwrite a new conversation's empty output", async () => {
  const p = await page(`<section data-python-lab data-session-id="1"><textarea data-python-editor id="editor"></textarea><div data-python-status id="status">Initial</div><div data-python-result id="result"></div>
  <button data-python-action="run"></button><button data-python-action="clear"></button></section>`, "python_lab.js");
  const lab=p.window.PythonTeacherApp.pythonLab;
  p.input("editor","print('old')");
  const pending=lab.runCode();
  lab.setSessionContext({id:2}); lab.clearForNewSession();
  p.calls[0].resolve({success:true,stdout:"old\n",stderr:"",message:"Код выполнен успешно."});
  await pending;
  assert.equal(p.el("status").textContent,"Initial");
  assert.equal(p.el("result").textContent,"");
  p.dom.window.close();
});

test("generation status changes on visible text and disappears on cancellation", async () => {
  let deliver;
  const stream=deferred();
  const p=await page(chatHtml,"chat.js",window=>{
    window.console.info=()=>{};
    window.fetch=async()=>({});
    window.PythonTeacherStream={readChatStream:async(response,onDelta)=>{deliver=onDelta;return stream.promise;}};
  });
  p.input("chat-message","Question"); p.submit("chat-form"); await tick();
  assert.match(p.el("chat-generation-status").textContent,/Думаю/);
  deliver(" "); assert.match(p.el("chat-generation-status").textContent,/Думаю/);
  deliver("Ответ"); assert.match(p.el("chat-generation-status").textContent,/Пишу ответ/);
  stream.reject(new DOMException("Aborted","AbortError")); await tick();
  assert.equal(p.el("chat-generation-status").hidden,true);
  assert.equal(p.el("chat-message").value,"Question");
  p.dom.window.close();
});
