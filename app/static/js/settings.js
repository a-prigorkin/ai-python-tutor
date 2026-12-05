document.addEventListener("DOMContentLoaded", () => {
  const form = document.getElementById("settings-form");
  const saveButton = document.getElementById("save-settings-button");
  const testButton = document.getElementById("test-ollama-button");
  const statusBox = document.getElementById("ollama-status-box");
  const previewName = document.getElementById("settings-preview-name");
  const previewLevel = document.getElementById("settings-preview-level");
  const previewGoal = document.getElementById("settings-preview-goal");
  const previewSimple = document.getElementById("settings-preview-simple");
  const temperatureValue = document.getElementById("settings-temperature-value");
  const temperatureFill = document.getElementById("settings-temperature-fill");
  const maxTokensValue = document.getElementById("settings-max-tokens-value");
  const maxTokensFill = document.getElementById("settings-max-tokens-fill");
  const servicePill = document.getElementById("ollama-service-pill");
  const modelPill = document.getElementById("ollama-model-pill");

  if (!form || !saveButton || !testButton || !statusBox) return;

  const baseUrlInput = document.getElementById("ollama-base-url");
  let isSaving = false;
  const modelPicker = window.PythonTeacherApp.createModelPicker(document.getElementById("settings-model-picker"), {
    getBaseUrl: () => baseUrlInput.value,
    onStateChange: ({ busy }) => { saveButton.disabled = busy || isSaving; },
  });
  baseUrlInput.addEventListener("input", () => {
    modelPicker.invalidate("Адрес изменён. Обнови список моделей для этого сервера.");
  });
  baseUrlInput.addEventListener("change", () => modelPicker.reload());

  const renderStatus = ({ message, kind = "info", available = null, modelExists = null }) => {
    const escape = window.PythonTeacherApp.escapeHtml;
    let checklist = [
      { label: "Ollama service", ok: available === true },
      { label: "Нужная модель", ok: modelExists === true },
    ];

    if (available === null && modelExists === null) {
      checklist = [];
    }

    statusBox.className = `status-box status-box-${kind}`;
    statusBox.innerHTML = `
      <div class="settings-status-card">
        <p>${escape(message)}</p>
        ${
          checklist.length
            ? `<div class="settings-checklist">
                ${checklist
                  .map(
                    (item) => `
                      <div class="settings-check-item ${item.ok ? "settings-check-item-ok" : "settings-check-item-pending"}">
                        <span class="settings-check-dot"></span>
                        <strong>${escape(item.label)}</strong>
                      </div>
                    `,
                  )
                  .join("")}
              </div>`
            : ""
        }
      </div>
    `;
  };

  const updatePreview = () => {
    const studentName = String(form.querySelector('[name="student_name"]').value || "").trim() || (window.PythonTeacherI18n?.t("Ученик") || "Ученик");
    const studentLevel = String(form.querySelector('[name="student_level"]').value || "").trim() || (window.PythonTeacherI18n?.t("Уровень не указан") || "Уровень не указан");
    const goal = String(form.querySelector('[name="learning_goal"]').value || "").trim() || (window.PythonTeacherI18n?.t("Цель пока не указана") || "Цель пока не указана");
    const temperature = Number(form.querySelector('[name="temperature"]').value || 0);
    const maxTokens = Number(form.querySelector('[name="max_tokens"]').value || 0);
    const verySimpleMode = document.getElementById("very-simple-mode").checked;

    if (previewName) previewName.textContent = studentName;
    if (previewLevel) previewLevel.textContent = studentLevel;
    if (previewGoal) previewGoal.textContent = goal;

    if (previewSimple) {
      previewSimple.textContent = verySimpleMode ? "Very simple on" : "Standard mode";
      previewSimple.className = `badge ${verySimpleMode ? "badge-level" : "badge-topic"}`;
    }

    if (temperatureValue) temperatureValue.textContent = temperature.toFixed(1);
    if (temperatureFill) temperatureFill.style.width = `${Math.min(Math.max(temperature * 100, 0), 100)}%`;
    if (maxTokensValue) maxTokensValue.textContent = String(maxTokens);
    if (maxTokensFill) maxTokensFill.style.width = `${Math.min(Math.max((maxTokens / 4000) * 100, 0), 100)}%`;
  };

  const updateStatusPills = (available, modelExists) => {
    if (servicePill) {
      servicePill.textContent = available === null ? "Ollama: неизвестно" : available ? "Ollama: online" : "Ollama: offline";
      servicePill.className = `mini-pill ${available === true ? "settings-pill-ok" : available === false ? "settings-pill-error" : ""}`;
    }

    if (modelPill) {
      modelPill.textContent =
        modelExists === null ? "Модель: неизвестно" : modelExists ? "Модель: готова" : "Модель: не найдена";
      modelPill.className = `mini-pill ${modelExists === true ? "settings-pill-ok" : modelExists === false ? "settings-pill-error" : ""}`;
    }
  };

  document.addEventListener("languagechange", updatePreview);
  form.addEventListener("input", updatePreview);
  updatePreview();
  updateStatusPills(null, null);

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (isSaving || modelPicker.busy) return;
    const formData = new FormData(form);
    const payload = {
      student_name: String(formData.get("student_name") || "").trim(),
      student_level: String(formData.get("student_level") || "").trim(),
      learning_goal: String(formData.get("learning_goal") || "").trim(),
      ollama_model: modelPicker.value,
      ollama_base_url: String(formData.get("ollama_base_url") || "").trim(),
      temperature: Number(formData.get("temperature")),
      max_tokens: Number(formData.get("max_tokens")),
      very_simple_mode: document.getElementById("very-simple-mode").checked,
    };

    isSaving = true;
    modelPicker.setLocked(true);
    window.PythonTeacherApp.setButtonLoading(saveButton, true, "Сохраняю...");
    try {
      await window.PythonTeacherApp.fetchJSON("/api/settings", {
        method: "POST",
        body: payload,
      });
      updateStatusPills(null, null);
      window.PythonTeacherApp.showNotice("Настройки сохранены.", "success");
    } catch (error) {
      window.PythonTeacherApp.showNotice(error.message, "error", "Не удалось сохранить настройки");
    } finally {
      isSaving = false;
      window.PythonTeacherApp.setButtonLoading(saveButton, false);
      modelPicker.setLocked(false);
    }
  });

  testButton.addEventListener("click", async () => {
    window.PythonTeacherApp.setButtonLoading(testButton, true, "Проверяю...");
    renderStatus({ message: "Проверяю подключение к Ollama...", kind: "info" });

    try {
      const data = await window.PythonTeacherApp.fetchJSON("/api/ollama/status");
      const kind = data.available && data.model_exists ? "success" : data.available ? "info" : "error";
      renderStatus({
        message: data.message,
        kind,
        available: data.available,
        modelExists: data.model_exists,
      });
      updateStatusPills(data.available, data.model_exists);
      if (!data.available || !data.model_exists) {
        window.PythonTeacherApp.showNotice(data.message, kind === "error" ? "error" : "info", "Проверка Ollama");
      }
    } catch (error) {
      renderStatus({ message: error.message, kind: "error", available: false, modelExists: false });
      updateStatusPills(false, false);
      window.PythonTeacherApp.showNotice(error.message, "error", "Не удалось проверить Ollama");
    } finally {
      window.PythonTeacherApp.setButtonLoading(testButton, false);
    }
  });
});
