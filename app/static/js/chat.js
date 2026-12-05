document.addEventListener("DOMContentLoaded", () => {
  const workspace = document.getElementById("chat-workspace");
  const form = document.getElementById("chat-form");
  const messageInput = document.getElementById("chat-message");
  const messagesBox = document.getElementById("chat-messages");
  const submitButton = document.getElementById("chat-submit-button");
  const generationStatus = document.getElementById("chat-generation-status");
  const setGenerationStatus = (phase) => {
    if (!generationStatus) return;
    generationStatus.hidden = !phase;
    const label = generationStatus.querySelector("[data-generation-label]");
    if (label) label.textContent = phase === "writing" ? "✍️ Пишу ответ…" : "🤔 Думаю над ответом…";
  };
  const stopButton = document.getElementById("chat-stop-button");
  const resetButton = document.getElementById("reset-chat-button");
  const quickActionSelect = document.getElementById("chat-quick-action");
  const emptyStateTemplate = document.getElementById("chat-empty-state-template");
  const drawer = document.getElementById("chat-info-drawer");
  const drawerOpenButton = document.getElementById("chat-info-button");
  const drawerCloseButton = document.getElementById("chat-info-close");
  const sessionList = document.getElementById("chat-session-list");
  const tabButtons = Array.from(document.querySelectorAll("[data-workspace-tab]"));
  const tabPanes = Array.from(document.querySelectorAll("[data-workspace-pane]"));
  const sessionTitle = document.getElementById("workspace-session-title");
  const sessionMeta = document.getElementById("workspace-session-meta");
  const guidanceToggle = document.getElementById("workspace-guidance-toggle");
  const guidanceTour = document.querySelector("[data-workspace-tour]");
  const guidanceDismiss = document.getElementById("workspace-tour-dismiss");

  if (!workspace || !form || !messageInput || !messagesBox || !submitButton || !window.PythonTeacherApp) return;

  const TOUR_STORAGE_KEY = "python-teacher-workspace-tour-dismissed";

  let activeSessionId = Number(workspace.dataset.activeSessionId || 0);
  let activeSessionTitle = workspace.dataset.activeSessionTitle || "Новый диалог";
  let activeSessionMessageCount = Number(workspace.dataset.activeSessionMessageCount || 0);
  let activeRequest = null;
  let isNavigating = false;
  let recentSessions = [];

  const currentModel = document.getElementById("chat-current-model");
  const modelPicker = window.PythonTeacherApp.createModelPicker(document.getElementById("chat-model-picker"), {
    autoSave: true,
    onStateChange: ({ busy, ready, model }) => {
      submitButton.disabled = busy || !ready || Boolean(activeRequest);
      if (currentModel) currentModel.textContent = model;
    },
  });

  const escapeHtml = window.PythonTeacherApp.escapeHtml;
  const textToParagraphs = window.PythonTeacherApp.textToParagraphs;

  const getNowLabel = () => {
    const now = new Date();
    const minutes = String(now.getMinutes()).padStart(2, "0");
    const hours = String(now.getHours()).padStart(2, "0");
    return `${hours}:${minutes}`;
  };

  const formatSessionMeta = (messageCount, updatedAt = null) => {
    if (!messageCount) return "Новый диалог без сообщений";
    if (!updatedAt) return `${messageCount} сообщений`;

    const date = new Date(updatedAt);
    if (Number.isNaN(date.getTime())) return `${messageCount} сообщений`;

    return `${messageCount} сообщений · обновлён ${date.toLocaleTimeString(window.PythonTeacherI18n?.locale || "ru-RU", {
      hour: "2-digit",
      minute: "2-digit",
    })}`;
  };

  const hasConversation = () => Boolean(messagesBox.querySelector(".message-row"));

  const syncEmptyState = () => {
    const empty = !hasConversation();
    messagesBox.classList.toggle("chat-messages-empty", empty);
    workspace.classList.toggle("workspace-empty-session", empty);
  };

  const setGuidanceState = (expanded, options = {}) => {
    const { persist = false } = options;
    if (!guidanceTour || !guidanceToggle) return;

    guidanceTour.hidden = !expanded;
    guidanceToggle.setAttribute("aria-expanded", String(expanded));
    guidanceToggle.textContent = expanded ? "Свернуть" : "Как это работает";

    if (persist) {
      window.localStorage.setItem(TOUR_STORAGE_KEY, expanded ? "0" : "1");
    }
  };

  const collapseGuidancePermanently = () => {
    setGuidanceState(false, { persist: true });
  };

  const updateSessionSummary = (session = {}, options = {}) => {
    const { updatedAt = session.last_message_at || session.created_at || null, messageCount = session.message_count ?? activeSessionMessageCount } = options;
    activeSessionTitle = session.title || activeSessionTitle;
    activeSessionMessageCount = Number(messageCount || 0);

    if (sessionTitle) {
      sessionTitle.textContent = activeSessionTitle;
    }

    if (sessionMeta) {
      sessionMeta.dataset.sessionUpdated = updatedAt || "";
      sessionMeta.textContent = formatSessionMeta(activeSessionMessageCount, updatedAt);
    }

    workspace.dataset.activeSessionTitle = activeSessionTitle;
    workspace.dataset.activeSessionMessageCount = String(activeSessionMessageCount);
    window.PythonTeacherApp.pythonLab?.setSessionContext({
      id: activeSessionId,
      title: activeSessionTitle,
    });
  };

  const scrollToBottom = () => {
    messagesBox.scrollTop = messagesBox.scrollHeight;
  };

  const removeEmptyState = () => {
    const emptyWrapper = messagesBox.querySelector(".empty-wrapper");
    if (emptyWrapper) emptyWrapper.remove();
  };

  const syncPythonLabState = () => {
    window.PythonTeacherApp.pythonLab?.setSessionContext({
      id: activeSessionId,
      title: activeSessionTitle,
    });
  };

  const setWorkspacePane = (pane) => {
    workspace.dataset.activePane = pane;
    tabButtons.forEach((button) => {
      const isActive = button.dataset.workspaceTab === pane;
      button.classList.toggle("workspace-tab-active", isActive);
      button.setAttribute("aria-selected", String(isActive));
    });
    tabPanes.forEach((item) => {
      item.classList.toggle("workspace-pane-active", item.dataset.workspacePane === pane);
    });
  };

  const createMessageElement = (message) => {
    const wrapper = document.createElement("article");
    wrapper.className = `message-row message-row-${message.role}`;
    if (message.id) {
      wrapper.id = `chat-message-${message.id}`;
      wrapper.dataset.messageId = String(message.id);
    }

    const bubble = document.createElement("div");
    bubble.className = `message-bubble message-bubble-${message.role}`;
    bubble.innerHTML = `
      <div class="message-label">
        <strong>${message.role === "assistant" ? "Учитель" : "Ты"}</strong>
        <span>${message.created_at ? escapeHtml(window.PythonTeacherApp.formatTimestamp(message.created_at)) : getNowLabel()}</span>
      </div>
      <div data-i18n-skip class="message-content ${message.role === "assistant" ? "markdown-body" : "message-content-user"}">
        ${message.role === "assistant" ? message.rendered_html || "" : textToParagraphs(message.content || "")}
      </div>
    `;

    if (message.role === "assistant") {
      (message.code_blocks || []).forEach((block, index) => {
        if (!["python", "py"].includes(block.language)) return;
        const action = document.createElement("div");
        action.className = "chat-code-action";
        action.dataset.codeBlockIndex = String(index);
        const code = document.createElement("script");
        code.type = "application/json";
        code.dataset.chatCode = "";
        code.textContent = JSON.stringify(block.code);
        const button = document.createElement("button");
        button.type = "button";
        button.className = "btn btn-secondary";
        button.dataset.chatLoadCode = "";
        button.textContent = message.code_blocks.length > 1 ? `В редактор · ${index + 1}` : "В редактор";
        action.appendChild(code);
        action.appendChild(button);
        bubble.appendChild(action);
      });
    }

    wrapper.appendChild(bubble);
    return wrapper;
  };

  const renderSessionList = (sessions) => {
    if (!sessionList) return;
    recentSessions = sessions;
    if (!sessions.length) {
      sessionList.innerHTML = `<p class="muted">Пока нет сохранённых диалогов.</p>`;
      return;
    }

    const maxMessages = Math.max(...sessions.map((session) => session.message_count || 0), 1);

    sessionList.innerHTML = sessions
      .map(
        (session) => `
          <button
            class="drawer-session-card ${session.id === activeSessionId ? "drawer-session-card-active" : ""}"
            type="button"
            data-chat-session-switch="${session.id}"
          >
            <span class="drawer-session-meta">
              <strong data-i18n-skip>${escapeHtml(session.title)}</strong>
              <span>${new Date(session.last_message_at || session.created_at).toLocaleString(window.PythonTeacherI18n?.locale || "ru-RU", {
                day: "2-digit",
                month: "2-digit",
                hour: "2-digit",
                minute: "2-digit",
              })}</span>
            </span>
            <span class="muted">${session.id === activeSessionId ? "Активный диалог" : "Сохранённый диалог"} · ${session.message_count} сообщений</span>
            <span class="session-activity-bar">
              <span class="session-activity-fill" style="width: ${((session.message_count || 0) / maxMessages) * 100}%;"></span>
            </span>
          </button>
        `,
      )
      .join("");
  };

  document.addEventListener("languagechange", () => { if (recentSessions.length) renderSessionList(recentSessions); });

  const fetchSessions = async () => {
    try {
      const sessions = await window.PythonTeacherApp.fetchJSON("/api/chat/sessions");
      renderSessionList(sessions);
    } catch (error) {
      window.PythonTeacherApp.showNotice(error.message, "error", "Не удалось загрузить диалоги");
    }
  };

  const replaceMessages = (messages) => {
    messagesBox.innerHTML = "";
    if (!messages.length) {
      messagesBox.innerHTML = emptyStateTemplate?.innerHTML.trim() || "";
    } else {
      messages.forEach((message) => {
        messagesBox.appendChild(createMessageElement(message));
      });
    }

    syncEmptyState();
    scrollToBottom();
    syncPythonLabState();
  };

  const setDrawerState = (opened, options = {}) => {
    const { restoreFocus = true } = options;
    if (!drawer) return;

    drawer.hidden = !opened;
    drawer.classList.toggle("drawer-open", opened);
    drawer.setAttribute("aria-hidden", String(!opened));
    drawerOpenButton?.setAttribute("aria-expanded", String(opened));
    document.body.classList.toggle("body-scroll-lock", opened);

    if (opened) {
      fetchSessions();
      drawerCloseButton?.focus();
    } else if (restoreFocus) {
      drawerOpenButton?.focus();
    }
  };

  const buildLineByLinePrompt = (code) => `
Объясни этот Python-код построчно очень простыми шагами.

\`\`\`python
${code}
\`\`\`
  `.trim();

  const submitChatMessage = async (message, options = {}) => {
    if (modelPicker.busy || !modelPicker.ready) {
      const error = new Error(modelPicker.message);
      window.PythonTeacherApp.showNotice(error.message, "info", "Выбор модели");
      throw error;
    }
    if (activeRequest || isNavigating) {
      const error = new Error(isNavigating ? "Дождись открытия диалога." : "Дождись окончания ответа или нажми «Остановить».");
      window.PythonTeacherApp.showNotice(error.message, "info");
      throw error;
    }
    const quickAction = options.quickAction ?? null;
    const switchToChat = options.switchToChat ?? false;
    const resetComposer = options.resetComposer ?? true;
    const requestSessionId = activeSessionId;
    const executionId = options.executionId ?? null;

    if (!message.trim()) {
      window.PythonTeacherApp.showNotice("Напиши сообщение перед отправкой.", "error", "Пустое сообщение");
      return;
    }

    let userBubble = null;
    let typingBubble = null;
    const controller = new AbortController();
    const startedAt = performance.now();
    let firstTextAt = null;
    let streamedText = "";

    try {
      if (switchToChat) {
        setWorkspacePane("chat");
      }

      removeEmptyState();

      userBubble = createMessageElement({
        role: "user",
        content: message,
        created_at: new Date().toISOString(),
      });
      typingBubble = createMessageElement({
        role: "assistant",
        rendered_html: "",
        content: "",
        code_blocks: [],
        created_at: new Date().toISOString(),
      });

      messagesBox.appendChild(userBubble);
      messagesBox.appendChild(typingBubble);
      syncEmptyState();
      scrollToBottom();

      if (resetComposer) {
        messageInput.value = "";
        messageInput.dispatchEvent(new Event("input"));
      }

      if (resetComposer && quickActionSelect) {
        quickActionSelect.value = "";
      }

      activeRequest = controller;
      setGenerationStatus("thinking");
      modelPicker.setLocked(true);
      if (resetButton) resetButton.disabled = true;
      if (stopButton) {
        stopButton.hidden = false;
        stopButton.classList.remove("hidden");
      }
      window.PythonTeacherApp.setButtonLoading(submitButton, true, "Отвечаю...");

      const response = await fetch("/api/chat/stream", {
        method: "POST",
        headers: { "Content-Type": "application/json", "Accept": "application/x-ndjson", "X-App-Language": window.PythonTeacherI18n?.language || "ru" },
        body: JSON.stringify({ message, quick_action: quickAction, session_id: requestSessionId, execution_id: executionId }),
        signal: controller.signal,
      });
      const content = typingBubble.querySelector(".message-content");
      const data = await window.PythonTeacherStream.readChatStream(response, (text) => {
        if (activeSessionId !== requestSessionId || activeRequest !== controller) return;
        if (firstTextAt === null && text.trim()) {
          firstTextAt = performance.now();
          setGenerationStatus("writing");
        }
        streamedText += text;
        content.style.whiteSpace = "pre-wrap";
        content.textContent = streamedText;
        scrollToBottom();
      });

      if (activeSessionId !== requestSessionId || data.session.id !== requestSessionId) {
        throw new Error("Ответ относится к другому диалогу. Откройте нужный диалог заново.");
      }

      // Timing only: never expose conversation contents to diagnostic logs.
      console.info("chat_timing", {
        ttft_ms: firstTextAt === null ? null : Math.round(firstTextAt - startedAt),
        total_ms: Math.round(performance.now() - startedAt),
      });

      typingBubble.remove();
      userBubble.replaceWith(createMessageElement(data.user_message));
      messagesBox.appendChild(createMessageElement(data.assistant_message));

      activeSessionId = data.session.id;
      workspace.dataset.activeSessionId = String(activeSessionId);
      updateSessionSummary(data.session);
      syncEmptyState();
      syncPythonLabState();
      scrollToBottom();
      collapseGuidancePermanently();
      return data;
    } catch (error) {
      userBubble?.remove();
      typingBubble?.remove();
      if (!messagesBox.children.length && emptyStateTemplate) {
        messagesBox.innerHTML = emptyStateTemplate.innerHTML.trim();
      }
      syncEmptyState();
      if (resetComposer && !messageInput.value) {
        messageInput.value = message;
        messageInput.dispatchEvent(new Event("input"));
      }
      window.PythonTeacherApp.showNotice(
        error.name === "AbortError" ? "Ответ остановлен. Сообщение можно отправить снова." : error.message,
        error.name === "AbortError" ? "info" : "error",
        error.name === "AbortError" ? "Остановлено" : "Не удалось получить ответ",
      );
      throw error;
    } finally {
      activeRequest = null;
      setGenerationStatus(null);
      if (resetButton) resetButton.disabled = false;
      if (stopButton) {
        stopButton.hidden = true;
        stopButton.classList.add("hidden");
      }
      window.PythonTeacherApp.setButtonLoading(submitButton, false);
      modelPicker.setLocked(false);
    }
  };

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const message = messageInput.value;
    const quickAction = quickActionSelect?.value || null;
    try {
      await submitChatMessage(message, { quickAction, resetComposer: true });
    } catch (error) {
      return;
    }
  });

  stopButton?.addEventListener("click", () => activeRequest?.abort());
  window.addEventListener("pagehide", () => activeRequest?.abort());

  messageInput.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      form.requestSubmit();
    }
  });

  workspace.addEventListener("click", async (event) => {
    const loadCodeButton = event.target.closest("[data-chat-load-code]");
    if (loadCodeButton) {
      const action = loadCodeButton.closest("[data-code-block-index]");
      const message = loadCodeButton.closest("[data-message-id]");
      const code = JSON.parse(action.querySelector("[data-chat-code]").textContent);
      const loaded = await window.PythonTeacherApp.pythonLab?.loadCode(code, {
        source: { messageId: Number(message.dataset.messageId), blockIndex: Number(action.dataset.codeBlockIndex) },
      });
      if (loaded !== false) setWorkspacePane("code");
      return;
    }
    const suggestionButton = event.target.closest("[data-suggestion]");
    if (suggestionButton) {
      messageInput.value = suggestionButton.dataset.suggestion || "";
      if (quickActionSelect && suggestionButton.dataset.quickAction) {
        quickActionSelect.value = suggestionButton.dataset.quickAction;

      }
      messageInput.dispatchEvent(new Event("input"));
      messageInput.focus();
      return;
    }

  });

  drawerOpenButton?.addEventListener("click", () => setDrawerState(true));
  drawerCloseButton?.addEventListener("click", () => setDrawerState(false));
  drawer?.addEventListener("click", (event) => {
    if (event.target === drawer) {
      setDrawerState(false);
    }
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && drawer && !drawer.hidden) {
      setDrawerState(false);
    }
  });

  sessionList?.addEventListener("click", async (event) => {
    const button = event.target.closest("[data-chat-session-switch]");
    if (!button) return;
    if (activeRequest || isNavigating) {
      window.PythonTeacherApp.showNotice("Перед сменой диалога дождись ответа или нажми «Остановить».", "info");
      return;
    }

    const sessionId = Number(button.dataset.chatSessionSwitch);
    if (!sessionId || sessionId === activeSessionId) {
      setDrawerState(false);
      return;
    }

    window.PythonTeacherApp.setButtonLoading(button, true, "Открываю...");
    isNavigating = true;
    try {
      const payload = await window.PythonTeacherApp.fetchJSON(`/api/chat/sessions/${sessionId}/activate`, {
        method: "POST",
      });
      activeSessionId = payload.session.id;
      workspace.dataset.activeSessionId = String(activeSessionId);
      updateSessionSummary(payload.session, {
        updatedAt: payload.session.last_message_at || payload.session.created_at,
        messageCount: payload.messages.length,
      });
      replaceMessages(payload.messages);
      if (payload.messages.length) {
        collapseGuidancePermanently();
      }
      setDrawerState(false);
    } catch (error) {
      window.PythonTeacherApp.showNotice(error.message, "error", "Не удалось переключить диалог");
    } finally {
      isNavigating = false;
      window.PythonTeacherApp.setButtonLoading(button, false);
    }
  });

  resetButton?.addEventListener("click", async () => {
    if (activeRequest || isNavigating) return;
    if (!window.PythonTeacherApp.confirm("Создать новый диалог? Текущая история останется в базе.")) {
      return;
    }

    if (window.PythonTeacherApp.pythonLab?.prepareNewSession?.() === false) return;
    window.PythonTeacherApp.pythonLab?.setNavigationLocked?.(true);
    window.PythonTeacherApp.setButtonLoading(resetButton, true, "Создаю...");
    isNavigating = true;
    try {
      const payload = await window.PythonTeacherApp.fetchJSON("/api/reset-chat", {
        method: "POST",
      });
      activeSessionId = payload.session.id;
      workspace.dataset.activeSessionId = String(activeSessionId);
      updateSessionSummary(payload.session, {
        updatedAt: payload.session.last_message_at || payload.session.created_at,
        messageCount: 0,
      });
      window.PythonTeacherApp.pythonLab?.clearForNewSession?.();
      replaceMessages([]);

      if (quickActionSelect) {
        quickActionSelect.value = "";
      }

      messageInput.value = "";
      messageInput.dispatchEvent(new Event("input"));
      messageInput.focus();
      setDrawerState(false, { restoreFocus: false });
      await fetchSessions();
      window.PythonTeacherApp.showNotice("Новый диалог создан.", "success");
    } catch (error) {
      window.PythonTeacherApp.showNotice(error.message, "error", "Не удалось сбросить чат");
    } finally {
      isNavigating = false;
      window.PythonTeacherApp.setButtonLoading(resetButton, false);
      window.PythonTeacherApp.pythonLab?.setNavigationLocked?.(false);
    }
  });

  tabButtons.forEach((button) => {
    button.addEventListener("click", () => {
      setWorkspacePane(button.dataset.workspaceTab || "chat");
    });
  });

  guidanceToggle?.addEventListener("click", () => {
    const expanded = guidanceToggle.getAttribute("aria-expanded") === "true";
    setGuidanceState(!expanded);
  });

  guidanceDismiss?.addEventListener("click", collapseGuidancePermanently);
  window.PythonTeacherApp.chatWorkspace = {
    async submitExternalMessage(message, options = {}) {
      return submitChatMessage(message, {
        quickAction: options.quickAction ?? "check-code",
        switchToChat: options.switchToChat ?? true,
        resetComposer: false,
        executionId: options.executionId ?? null,
      });
    },
    focusMessage(messageId) {
      const target = document.getElementById(`chat-message-${messageId}`);
      if (!target) return;
      setWorkspacePane("chat");
      target.scrollIntoView({ behavior: "smooth", block: "center" });
    },
    setCodeBlockState(source, state) {
      const message = document.getElementById(`chat-message-${Number(source.messageId)}`);
      const block = message?.querySelector(`[data-code-block-index="${Number(source.blockIndex)}"]`);
      if (!block) return;
      let status = block.querySelector("[data-code-status]");
      if (!status) {
        status = document.createElement("span");
        status.dataset.codeStatus = "";
        status.className = "mini-pill";
        status.setAttribute("aria-live", "polite");
        block.appendChild(status);
      }
      status.textContent = state.label;
    },
    setWorkspacePane,
  };

  const shouldExpandTour = window.localStorage.getItem(TOUR_STORAGE_KEY) !== "1" && !hasConversation();
  setGuidanceState(shouldExpandTour);
  if (hasConversation()) {
    collapseGuidancePermanently();
  }

  updateSessionSummary({ title: activeSessionTitle }, {
    updatedAt: sessionMeta?.dataset.sessionUpdated || null,
    messageCount: hasConversation() ? messagesBox.querySelectorAll(".message-row").length : activeSessionMessageCount,
  });
  syncEmptyState();
  syncPythonLabState();
  scrollToBottom();
});
