(() => {
  const noticeContainer = () => document.getElementById("notice-container");
  const noticeIcons = {
    info: "i",
    success: "ok",
    error: "!",
  };

  const escapeHtml = (value) => {
    const div = document.createElement("div");
    div.textContent = value ?? "";
    return div.innerHTML;
  };

  const textToParagraphs = (value) => `<p data-i18n-skip style="white-space: pre-wrap">${escapeHtml(String(value || ""))}</p>`;

  const formatTimestamp = (value, withDate = false) => {
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return "";
    return date.toLocaleString(window.PythonTeacherI18n?.locale || "ru-RU", {
      ...(withDate ? { day: "2-digit", month: "2-digit" } : {}),
      hour: "2-digit", minute: "2-digit",
    });
  };

  const showNotice = (message, kind = "info", title = "") => {
    const container = noticeContainer();
    if (!container) return;

    const alert = document.createElement("div");
    alert.className = `alert alert-${kind}`;
    const icon = noticeIcons[kind] || noticeIcons.info;
    const safeTitle = title ? `<p class="alert-title">${escapeHtml(title)}</p>` : "";
    alert.innerHTML = `
      <div class="alert-shell">
        <div class="alert-icon" aria-hidden="true">${icon}</div>
        <div class="alert-copy">${safeTitle}<p class="alert-text">${escapeHtml(message)}</p></div>
      </div>
      <div class="alert-meter" aria-hidden="true">
        <span class="alert-meter-fill alert-meter-fill-${kind}"></span>
      </div>
    `;
    container.appendChild(alert);

    window.setTimeout(() => {
      alert.classList.add("fade-out");
      window.setTimeout(() => alert.remove(), 220);
    }, 4200);
  };

  const setButtonLoading = (button, isLoading, loadingText = "Загрузка...") => {
    if (!button) return;
    if (!button.dataset.defaultLabel) {
      button.dataset.defaultLabel = button.textContent.trim();
    }
    button.disabled = isLoading;
    button.classList.toggle("is-loading", isLoading);
    if (isLoading && button.dataset.loadingSpinner === "true") {
      button.innerHTML = `
        <span class="button-loading-spinner animate-spin" aria-hidden="true"></span>
        <span>${escapeHtml(loadingText)}</span>
      `;
      return;
    }

    button.textContent = isLoading ? loadingText : button.dataset.defaultLabel;
  };

  const fetchJSON = async (url, options = {}) => {
    const config = { ...options };
    const headers = new Headers(config.headers || {});

    if (config.body && !(config.body instanceof FormData) && !headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }

    if (config.body && typeof config.body === "object" && !(config.body instanceof FormData) && !(config.body instanceof Blob)) {
      config.body = JSON.stringify(config.body);
    }

    headers.set("X-App-Language", window.PythonTeacherI18n?.language || "ru");
    config.headers = headers;

    const response = await fetch(url, config);
    const rawText = await response.text();
    let data = {};

    if (rawText) {
      try {
        data = JSON.parse(rawText);
      } catch (error) {
        data = { detail: rawText };
      }
    }

    if (!response.ok) {
      const rawDetail = data.detail || data.message || "Произошла ошибка.";
      const detail = Array.isArray(rawDetail) ? rawDetail.map((item) => item.msg).join("; ") : rawDetail;
      throw new Error(detail);
    }

    return data;
  };

  const setupMobileMenu = () => {
    const button = document.getElementById("mobile-menu-button");
    const menu = document.getElementById("mobile-menu");
    if (!button || !menu) return;

    button.addEventListener("click", () => {
      const opened = button.getAttribute("aria-expanded") === "true";
      button.setAttribute("aria-expanded", String(!opened));
      menu.hidden = opened;
      menu.classList.toggle("mobile-menu-open", !opened);
    });
  };

  const autoResizeTextareas = () => {
    document.querySelectorAll("[data-autoresize]").forEach((textarea) => {
      const resize = () => {
        textarea.style.height = "auto";
        textarea.style.height = `${Math.min(textarea.scrollHeight, 360)}px`;
      };
      resize();
      textarea.addEventListener("input", resize);
    });
  };

  document.addEventListener("DOMContentLoaded", () => {
    setupMobileMenu();
    autoResizeTextareas();
    document.querySelectorAll("[data-utc-time]").forEach((element) => {
      element.textContent = formatTimestamp(element.dataset.utcTime, element.dataset.withDate === "true");
    });
  });

  window.PythonTeacherApp = {
    escapeHtml,
    fetchJSON,
    setButtonLoading,
    showNotice,
    textToParagraphs,
    formatTimestamp,
    confirm: (message) => window.confirm(window.PythonTeacherI18n?.t(message) || message),
  };
})();
