document.addEventListener("DOMContentLoaded", () => {
  const codeAssistantRoot = document.querySelector("[data-code-assistant-root]");
  const resultBox = document.getElementById("code-result");
  const actionButtons = Array.from(document.querySelectorAll(".code-action-button"));
  const summaryBox = document.getElementById("code-analysis-summary");
  const historyBox = document.getElementById("code-analysis-history");

  if (!codeAssistantRoot || !resultBox || !actionButtons.length || !window.PythonTeacherApp) return;

  const getCode = () => window.PythonTeacherApp.pythonLab?.getCode() || "";
  const historyItems = [];
  let requestId = 0;
  let controller = null;

  const formatClock = () =>
    new Date().toLocaleTimeString("ru-RU", {
      hour: "2-digit",
      minute: "2-digit",
    });

  const setResultHtml = (html) => {
    resultBox.innerHTML = html;
  };

  const getTextSize = (html) => {
    const probe = document.createElement("div");
    probe.innerHTML = html;
    return (probe.textContent || "").trim().length;
  };

  const updateSummary = ({ tool = "Ожидание", status = "idle", note = "Пока запросов не было", size = 0, tone = "default" }) => {
    if (!summaryBox) return;
    summaryBox.innerHTML = `
      <article class="code-analysis-card code-analysis-card-${tone}">
        <span class="metric-label">Последний режим</span>
        <strong>${window.PythonTeacherApp.escapeHtml(tool)}</strong>
        <p class="muted">${window.PythonTeacherApp.escapeHtml(note)}</p>
      </article>
      <article class="code-analysis-card">
        <span class="metric-label">Статус</span>
        <strong>${window.PythonTeacherApp.escapeHtml(status)}</strong>
        <p class="muted">Текущее состояние AI-разбора</p>
      </article>
      <article class="code-analysis-card">
        <span class="metric-label">Размер ответа</span>
        <strong>${window.PythonTeacherApp.escapeHtml(String(size))}</strong>
        <p class="muted">символов</p>
      </article>
    `;
  };

  const renderHistory = () => {
    if (!historyBox) return;
    if (!historyItems.length) {
      historyBox.innerHTML = `
        <div class="python-history-empty">
          <span class="mini-pill">История пуста</span>
          <p class="muted">После первого AI-разбора здесь появятся короткие записи.</p>
        </div>
      `;
      return;
    }

    historyBox.innerHTML = historyItems
      .map(
        (item) => `
          <article class="python-history-item python-history-item-${item.tone}">
            <div class="python-history-main">
              <strong>${window.PythonTeacherApp.escapeHtml(item.title)}</strong>
              <span class="mini-pill">${window.PythonTeacherApp.escapeHtml(item.time)}</span>
            </div>
            <p>${window.PythonTeacherApp.escapeHtml(item.description)}</p>
            <div class="python-history-meta">
              ${item.meta
                .map((entry) => `<span class="mini-pill">${window.PythonTeacherApp.escapeHtml(entry)}</span>`)
                .join("")}
            </div>
          </article>
        `,
      )
      .join("");
  };

  const pushHistory = (item) => {
    historyItems.unshift(item);
    historyItems.splice(6);
    renderHistory();
  };

  const setActiveTool = (activeButton) => {
    actionButtons.forEach((button) => {
      button.classList.toggle("code-tool-card-active", button === activeButton);
    });
  };

  const handleAction = async (button) => {
    const code = getCode();
    if (!code.trim()) {
      window.PythonTeacherApp.showNotice("Сначала добавь код в интерпретатор слева.", "error", "Код пустой");
      window.PythonTeacherApp.pythonLab?.focusEditor();
      return;
    }

    const toolLabel = button.dataset.toolLabel || button.textContent.trim();
    const currentRequest = ++requestId;
    controller?.abort();
    controller = new AbortController();
    setActiveTool(button);
    actionButtons.forEach((item) => window.PythonTeacherApp.setButtonLoading(item, false));
    window.PythonTeacherApp.setButtonLoading(button, true, "Отправляю...");
    updateSummary({
      tool: toolLabel,
      status: "loading",
      note: "Учитель готовит разбор этого фрагмента",
      size: code.length,
      tone: "info",
    });
    setResultHtml("<div class=\"loading-card\"><p>Учитель смотрит на код…</p></div>");

    try {
      const data = await window.PythonTeacherApp.fetchJSON(button.dataset.endpoint, {
        method: "POST",
        body: { code },
        signal: controller.signal,
      });
      if (currentRequest !== requestId) return;
      if (getCode() !== code) {
        setResultHtml("<p>Код изменился во время проверки. Запусти разбор текущего кода ещё раз.</p>");
        updateSummary({ tool: toolLabel, status: "outdated", note: "Ответ относится к предыдущему коду", tone: "info" });
        return;
      }
      setResultHtml(`<div data-i18n-skip>${data.result_html}</div>`);
      const resultSize = getTextSize(data.result_html);
      updateSummary({
        tool: toolLabel,
        status: "done",
        note: "Разбор готов и показан справа",
        size: resultSize,
        tone: "success",
      });
      pushHistory({
        title: toolLabel,
        description: "AI-ответ успешно получен.",
        meta: [button.dataset.toolShort || "tool", `${resultSize} симв.`],
        time: formatClock(),
        tone: "success",
      });
    } catch (error) {
      if (currentRequest !== requestId || error.name === "AbortError") return;
      updateSummary({
        tool: toolLabel,
        status: "error",
        note: error.message,
        size: 0,
        tone: "error",
      });
      pushHistory({
        title: toolLabel,
        description: error.message,
        meta: ["api error"],
        time: formatClock(),
        tone: "error",
      });
      setResultHtml(`
        <div class="alert alert-error">
          <div>
            <p class="alert-title">Ошибка</p>
            <p class="alert-text">${window.PythonTeacherApp.escapeHtml(error.message)}</p>
          </div>
        </div>
      `);
    } finally {
      if (currentRequest === requestId) window.PythonTeacherApp.setButtonLoading(button, false);
    }
  };

  actionButtons.forEach((button) => {
    button.addEventListener("click", () => handleAction(button));
  });

  updateSummary({});
  renderHistory();
});
