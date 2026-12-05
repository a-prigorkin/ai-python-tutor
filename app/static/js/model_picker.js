(() => {
  window.PythonTeacherApp.createModelPicker = (root, options = {}) => {
    const { autoSave = false, getBaseUrl = null, onStateChange = () => {} } = options;
    const select = root.querySelector("[data-model-select]");
    const refresh = root.querySelector("[data-model-refresh]");
    const status = root.querySelector("[data-model-status]");
    const app = window.PythonTeacherApp;
    let selectedModel = root.dataset.currentModel || "";
    let models = [];
    let memory = {};
    let available = false;
    let loading = false;
    let saving = false;
    let locked = false;
    let requestId = 0;

    const ready = () => available && models.includes(selectedModel);
    const updateControls = () => {
      select.disabled = locked || loading || saving || !available || !models.length;
      refresh.disabled = locked || loading || saving;
      root.setAttribute("aria-busy", String(loading || saving));
      onStateChange({ busy: loading || saving, ready: ready(), model: selectedModel });
    };
    const setStatus = (message, error = false) => {
      status.textContent = message;
      root.dataset.state = error ? "error" : "ready";
    };
    const memoryLabel = (model) => {
      const info = memory[model];
      if (!info?.memory_bytes) return "память неизвестна";
      const gb = (info.memory_bytes / 1e9).toLocaleString(window.PythonTeacherI18n?.locale || "ru-RU", { maximumFractionDigits: 1 });
      return `${info.source === "estimate" ? "≈ " : ""}${gb} ГБ`;
    };
    const memoryDescription = (model) => {
      const info = memory[model];
      if (!info?.memory_bytes) return `${model}: Ollama не сообщил размер модели.`;
      return `${model}: ${memoryLabel(model)} ${info.source === "loaded" ? "в памяти по данным Ollama" : "— примерная оценка с запасом"}. ` +
        `Контекст: ${info.context_length.toLocaleString(window.PythonTeacherI18n?.locale || "ru-RU")} токенов. Дополнительно нужна память для системы и браузера.`;
    };
    const renderOptions = () => {
      if (!models.includes(selectedModel) && !selectedModel.includes(":") && models.includes(`${selectedModel}:latest`)) {
        selectedModel = `${selectedModel}:latest`;
      }
      select.replaceChildren();
      if (!ready()) {
        const placeholder = new Option(
          selectedModel
            ? `${selectedModel} — ${available ? "не скачана" : "не проверена"}`
            : "Выберите скачанную модель",
          selectedModel,
        );
        placeholder.disabled = true;
        select.add(placeholder);
      }
      models.forEach((model) => {
        const option = new Option(`${model} · ${memoryLabel(model)}`, model);
        option.title = memoryDescription(model);
        select.add(option);
      });
      select.value = selectedModel;
      select.title = memoryDescription(selectedModel);
    };
    const showSelectionHint = () => {
      setStatus(ready()
        ? autoSave ? "Для следующих запросов · выбор сохраняется автоматически" : "Скачанная модель · нажми «Сохранить», чтобы применить"
        : "Текущая модель не скачана. Выбери модель из списка.", !ready());
    };

    const invalidate = (message) => {
      requestId += 1;
      loading = false;
      available = false;
      models = [];
      memory = {};
      renderOptions();
      setStatus(message);
      updateControls();
    };

    const reload = async () => {
      if (locked || saving) return;
      const baseUrl = getBaseUrl?.().trim();
      if (getBaseUrl && !baseUrl) {
        invalidate("Укажи адрес Ollama, затем обнови список.");
        return;
      }
      const currentRequest = ++requestId;
      loading = true;
      setStatus("Загружаю скачанные модели…");
      updateControls();
      try {
        const query = baseUrl ? `?${new URLSearchParams({ base_url: baseUrl })}` : "";
        const data = await app.fetchJSON(`/api/ollama/models${query}`);
        if (currentRequest !== requestId) return;
        available = data.available;
        models = data.models;
        memory = data.memory || {};
        if (autoSave) selectedModel = data.current_model;
        renderOptions();
        if (!available || !models.length) {
          setStatus(data.message, true);
        } else {
          showSelectionHint();
        }
      } catch (error) {
        if (currentRequest !== requestId) return;
        available = false;
        models = [];
        memory = {};
        renderOptions();
        setStatus(`${error.message} Нажми «Обновить», чтобы повторить.`, true);
      } finally {
        if (currentRequest === requestId) {
          loading = false;
          updateControls();
        }
      }
    };

    select.addEventListener("change", async () => {
      if (locked || loading || saving || !models.includes(select.value)) {
        select.value = selectedModel;
        return;
      }
      const previousModel = selectedModel;
      selectedModel = select.value;
      select.title = memoryDescription(selectedModel);
      if (!autoSave || selectedModel === previousModel) {
        showSelectionHint();
        updateControls();
        return;
      }

      saving = true;
      setStatus("Сохраняю выбор модели…");
      updateControls();
      try {
        const data = await app.fetchJSON("/api/settings/model", {
          method: "PATCH",
          body: { ollama_model: selectedModel },
        });
        selectedModel = data.settings.ollama_model;
        renderOptions();
        showSelectionHint();
      } catch (error) {
        selectedModel = previousModel;
        renderOptions();
        setStatus(error.message, true);
        app.showNotice(error.message, "error", "Не удалось сменить модель");
      } finally {
        saving = false;
        updateControls();
      }
    });
    document.addEventListener("languagechange", renderOptions);
    refresh.addEventListener("click", reload);
    reload();

    return {
      reload,
      invalidate,
      setLocked(value) { locked = value; updateControls(); },
      get value() { return selectedModel; },
      get busy() { return loading || saving; },
      get ready() { return ready(); },
      get message() { return status.textContent; },
    };
  };
})();
