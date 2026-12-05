document.addEventListener("DOMContentLoaded", () => {
  const labRoots = Array.from(document.querySelectorAll("[data-python-lab]"));
  if (!labRoots.length || !window.PythonTeacherApp) return;

  const escapeHtml = window.PythonTeacherApp.escapeHtml;
  const setButtonLoading = window.PythonTeacherApp.setButtonLoading;
  const showNotice = window.PythonTeacherApp.showNotice;

  const createResultBlock = (title, content, kind = "stdout") => {
    if (!content) return "";
    return `
      <section class="python-result-block">
        <div class="python-result-block-header">
          <h4>${escapeHtml(title)}</h4>
          <span class="mini-pill">${escapeHtml(kind)}</span>
        </div>
        <pre><code>${escapeHtml(content)}</code></pre>
      </section>
    `;
  };

  const normalizeRuntimeText = (value) =>
    String(value || "")
      .replace(/\s+/g, " ")
      .trim()
      .toLowerCase();

  const isDuplicateRuntimeMessage = (primary, secondary) => {
    const primaryText = normalizeRuntimeText(primary);
    const secondaryText = normalizeRuntimeText(secondary);

    if (!primaryText || !secondaryText) return false;
    return primaryText === secondaryText || primaryText.includes(secondaryText) || secondaryText.includes(primaryText);
  };

  const buildRunHtml = (payload, chatEnabled) => {
    const explainButton =
      !payload.success && payload.execution_id && chatEnabled
        ? `
          <div class="python-result-actions">
            <button type="button" class="btn btn-secondary" data-python-result-action="explain-error" data-execution-id="${payload.execution_id}">
              Объяснить эту ошибку
            </button>
          </div>
        `
        : "";

    const stdoutText = payload.stdout || "";
    const stderrText = isDuplicateRuntimeMessage(payload.message, payload.stderr) ? "" : payload.stderr || "";

    const outputHtml = [
      createResultBlock("stdout", stdoutText, "stdout"),
      createResultBlock("stderr", stderrText, "stderr"),
    ]
      .filter(Boolean)
      .join("");

    if (outputHtml) {
      return `
        <div class="python-run-card">
          ${outputHtml}
          ${explainButton}
        </div>
      `;
    }

    return `
      <div class="python-run-card">
        ${payload.success ? `<div class="loading-card"><p>Код выполнен без вывода.</p></div>` : ""}
        ${explainButton}
      </div>
    `;
  };

  const initLab = (root) => {
    const editor = root.querySelector("[data-python-editor]");
    const guide = root.querySelector("[data-python-guide]");
    const syncGuide = () => { if (guide) guide.hidden = Boolean(editor.value) || document.activeElement === editor; };
    editor.addEventListener("focus", syncGuide);
    editor.addEventListener("blur", syncGuide);
    guide?.addEventListener("click", () => editor.focus());
    syncGuide();
    const statusBox = root.querySelector("[data-python-status]");
    const resultBox = root.querySelector("[data-python-result]");
    const buttons = {
      run: root.querySelector('[data-python-action="run"]'),
      clear: root.querySelector('[data-python-action="clear"]'),
      restore: root.querySelector('[data-python-action="restore"]'),
    };

    if (!editor || !statusBox || !resultBox || !buttons.run || !buttons.clear) return null;

    const initialStatusHtml = statusBox.innerHTML;

    const state = {
      sessionId: root.dataset.sessionId || "",
      source: root.dataset.source || "workspace",
      chatIntegration: root.dataset.chatIntegration === "true",
      lastChatCode: null,
      loadedSource: null,
      revision: 0,
      running: false,
      navigationLocked: false,
    };

    const setEditorValue = (code) => {
      editor.value = code;
      editor.dispatchEvent(new Event("input", { bubbles: true }));
    };

    const getPayload = () => ({
      code: editor.value,
      session_id: state.sessionId ? Number(state.sessionId) : null,
      source: state.source,
    });

    const requireCode = () => {
      if (editor.value.trim()) return true;
      showNotice("Сначала вставь код в правую панель.", "error", "Код пустой");
      editor.focus();
      return false;
    };

    const syncChatState = (label, tone) => {
      if (!state.loadedSource?.messageId) return;
      const setCodeBlockState = window.PythonTeacherApp.chatWorkspace?.setCodeBlockState;
      if (typeof setCodeBlockState !== "function") return;
      setCodeBlockState(state.loadedSource, { label, tone });
    };

    const applyLoadedSource = (source, code) => {
      if (!source?.messageId) {
        state.loadedSource = source ? { ...source, originalCode: String(code || ""), dirty: false } : null;
        return;
      }

      state.loadedSource = {
        ...source,
        originalCode: String(code || ""),
        dirty: false,
      };
      syncChatState("В редакторе", "info");
    };

    const runCode = async () => {
      if (state.running || state.navigationLocked || !requireCode()) return null;
      const revision = state.revision;
      const runSessionId = state.sessionId;
      state.running = true;

      setButtonLoading(buttons.run, true, "Запускаю...");
      statusBox.innerHTML = `<div class="status-box"><strong>Код выполняется.</strong><p>Жду stdout и stderr.</p></div>`;

      try {
        const payload = await window.PythonTeacherApp.fetchJSON("/api/python/run", {
          method: "POST",
          body: getPayload(),
        });

        if (runSessionId !== state.sessionId) return payload;
        if (revision !== state.revision) {
          statusBox.innerHTML = "<p>Код изменился во время запуска. Запусти текущий код ещё раз.</p>";
          resultBox.innerHTML = "";
          return payload;
        }

        statusBox.innerHTML = `
          <div class="status-box ${payload.success ? "status-box-success" : "status-box-error"}">
            <strong>${payload.success ? "Код выполнен" : payload.blocked ? "Запуск заблокирован" : "Код завершился с ошибкой"}</strong>
            <p>${escapeHtml(payload.message || "")}</p>
          </div>
        `;
        resultBox.innerHTML = buildRunHtml(payload, state.chatIntegration);
        syncChatState(payload.success ? "Выполнен" : payload.blocked ? "Заблокирован" : "Ошибка", payload.success ? "success" : "error");
        return payload;
      } catch (error) {
        if (runSessionId !== state.sessionId || revision !== state.revision) return null;
        statusBox.innerHTML = `<div class="status-box status-box-error"><strong>Ошибка запуска</strong><p>${escapeHtml(error.message)}</p></div>`;
        resultBox.innerHTML = "";
        syncChatState("Ошибка", "error");
        return null;
      } finally {
        state.running = false;
        setButtonLoading(buttons.run, false);
        buttons.run.disabled = state.navigationLocked;
      }
    };

    buttons.run.addEventListener("click", () => {
      runCode();
    });

    buttons.clear.addEventListener("click", () => {
      state.loadedSource = null;
      setEditorValue("");
      statusBox.innerHTML = initialStatusHtml;
      resultBox.innerHTML = "";
      editor.focus();
    });

    if (buttons.restore) {
      try {
        buttons.restore.hidden = window.localStorage.getItem("python-teacher-editor-backup") === null;
      } catch (error) { buttons.restore.hidden = true; }
      buttons.restore.addEventListener("click", () => {
        try {
          const backup = window.localStorage.getItem("python-teacher-editor-backup");
          if (backup === null) return;
          window.localStorage.setItem("python-teacher-editor-backup", editor.value);
          state.loadedSource = null;
          setEditorValue(backup);
          editor.focus();
        } catch (error) {
          showNotice("Не удалось восстановить черновик из браузера.", "error");
        }
      });
    }

    editor.addEventListener("input", () => {
      state.revision += 1;
      syncGuide();
      if (!state.loadedSource?.messageId) return;
      const edited = editor.value !== String(state.loadedSource.originalCode || "");
      if (!state.loadedSource.dirty && edited) {
        state.loadedSource.dirty = true;
        syncChatState("Изменён", "warn");
      }
    });

    resultBox.addEventListener("click", async (event) => {
      const actionButton = event.target.closest("[data-python-result-action='explain-error']");
      if (!actionButton) return;

      const executionId = Number(actionButton.dataset.executionId);
      if (!executionId) return;

      if (window.PythonTeacherApp.chatWorkspace?.submitExternalMessage) {
        try {
          await window.PythonTeacherApp.chatWorkspace.submitExternalMessage((window.PythonTeacherI18n?.t("Объясни ошибку запуска №{id}.", { id: executionId }) || `Объясни ошибку запуска №${executionId}.`), {
            quickAction: "check-code", switchToChat: true, executionId,
          });
        } catch (error) {
          // Chat displays the failure and preserves the independent composer draft.
        }
      } else {
        showNotice("Кнопка доступна в основном workspace на /chat.", "info");
      }
    });

    return {
      setNavigationLocked(locked) {
        state.navigationLocked = locked;
        editor.readOnly = locked;
        buttons.run.disabled = locked || state.running;
        buttons.clear.disabled = locked;
        if (buttons.restore) buttons.restore.disabled = locked;
      },
      prepareNewSession() {
        if (!editor.value.trim()) return true;
        try {
          window.localStorage.setItem("python-teacher-editor-backup", editor.value);
          if (buttons.restore) buttons.restore.hidden = false;
          return true;
        } catch (error) {
          showNotice("Не удалось сохранить черновик. Скопируй текущий код перед заменой.", "error");
          return false;
        }
      },
      clearForNewSession() {
        state.loadedSource = null;
        setEditorValue("");
        statusBox.innerHTML = initialStatusHtml;
        resultBox.innerHTML = "";
      },
      loadCode(code, options = {}) {
        if (state.navigationLocked) return Promise.resolve(false);
        const { run = false, focus = true, source = null } = options;
        const current = editor.value;
        const pristine = state.loadedSource && current === state.loadedSource.originalCode;
        if (current.trim() && current !== code && !pristine) {
          if (!window.PythonTeacherApp.confirm("Заменить изменённый код? Текущий черновик будет сохранён в этом браузере.")) {
            return Promise.resolve(false);
          }
          try {
            window.localStorage.setItem("python-teacher-editor-backup", current);
          } catch (error) {
            showNotice("Не удалось сохранить черновик. Скопируй текущий код перед заменой.", "error");
            return Promise.resolve(false);
          }
          if (buttons.restore) buttons.restore.hidden = false;
        }
        setEditorValue(code || "");
        applyLoadedSource(source, code || "");
        if (focus) editor.focus();
        if (run) {
          return runCode();
        }
        return Promise.resolve(null);
      },
      runCode,
      getCode: () => editor.value,
      focusEditor: () => editor.focus(),
      setLastChatCode(payload) {
        state.lastChatCode = payload || null;
      },
      setSessionContext(context = {}) {
        state.sessionId = context.id ? String(context.id) : "";
        root.dataset.sessionId = state.sessionId;
      },
    };
  };

  const labInstances = labRoots.map(initLab).filter(Boolean);
  const primaryLab = labInstances[0];

  window.PythonTeacherApp.pythonLab = {
    setNavigationLocked(locked) { labInstances.forEach((lab) => lab.setNavigationLocked(locked)); },
    prepareNewSession() { return primaryLab?.prepareNewSession() ?? true; },
    clearForNewSession() { labInstances.forEach((lab) => lab.clearForNewSession()); },
    loadCode(code, options = {}) {
      return primaryLab?.loadCode(code, options) || Promise.resolve(null);
    },
    runCode() {
      return primaryLab?.runCode() || Promise.resolve(null);
    },
    getCode() {
      return primaryLab?.getCode() || "";
    },
    focusEditor() {
      primaryLab?.focusEditor();
    },
    setLastChatCode(payload) {
      labInstances.forEach((lab) => lab.setLastChatCode(payload));
    },
    setSessionContext(context) {
      labInstances.forEach((lab) => lab.setSessionContext(context));
    },
  };
});
