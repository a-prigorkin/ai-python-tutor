(function (root) {
  "use strict";

  const readChatStream = async (response, onDelta = () => {}) => {
    if (!response.ok) {
      const payload = await response.json().catch(() => ({}));
      const detail = Array.isArray(payload.detail) ? payload.detail.map((item) => item.msg).join("; ") : payload.detail;
      throw new Error(typeof detail === "string" ? detail : "Не удалось отправить сообщение.");
    }
    if (!response.body) throw new Error("Браузер не поддерживает потоковые ответы.");

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    const parseLine = (line) => {
      if (!line.trim()) return null;
      let event;
      try {
        event = JSON.parse(line);
      } catch {
        throw new Error("Получен повреждённый ответ сервера.");
      }
      if (event?.type === "error") throw new Error(event.message || "Не удалось получить ответ.");
      if (event?.type === "delta" && typeof event.text === "string") {
        onDelta(event.text);
        return null;
      }
      if (event?.type === "done" && event.data?.session && event.data?.assistant_message && event.data?.user_message) {
        return event.data;
      }
      throw new Error("Получен неизвестный формат ответа сервера.");
    };

    try {
      while (true) {
        const { value, done } = await reader.read();
        buffer += done ? decoder.decode() : decoder.decode(value, { stream: true });
        let newline;
        while ((newline = buffer.indexOf("\n")) !== -1) {
          const line = buffer.slice(0, newline);
          buffer = buffer.slice(newline + 1);
          const result = parseLine(line);
          if (result) return result;
        }
        if (buffer.length > 2 * 1024 * 1024) throw new Error("Ответ сервера слишком большой.");
        if (done) {
          const result = parseLine(buffer);
          if (result) return result;
          throw new Error("Соединение оборвалось до завершения ответа. Повторите сообщение.");
        }
      }
    } finally {
      await reader.cancel().catch(() => {});
      reader.releaseLock();
    }
  };

  root.PythonTeacherStream = { readChatStream };
  if (typeof module !== "undefined" && module.exports) module.exports = { readChatStream };
})(globalThis);
