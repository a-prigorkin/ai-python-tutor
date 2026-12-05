(() => {
  const catalog = JSON.parse(document.getElementById("ui-catalog")?.textContent || "{}");
  let language = document.documentElement.lang || "ru";
  let savedLanguage = language;
  let saving = false;
  let revision = 0;
  const normalize = (value) => String(value).replace(/\s+/g, " ").trim();
  const reverse = new Map();
  const patterns = [];
  const escapeRegex = (value) => value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  Object.entries(catalog).forEach(([key, entry]) => {
    const names = [...key.matchAll(/\{(\w+)\}/g)].map((match) => match[1]);
    [key, ...Object.values(entry)].forEach((text) => {
      if (!names.length) reverse.set(normalize(text), key);
      else {
        const fieldNames = [...text.matchAll(/\{(\w+)\}/g)].map((match) => match[1]);
        patterns.push({ key, names: fieldNames, regex: new RegExp("^" + text.split(/\{\w+\}/g).map(escapeRegex).join("(.+?)") + "$") });
      }
    });
  });
  patterns.sort((a, b) => b.key.replace(/\{\w+\}/g, "").length - a.key.replace(/\{\w+\}/g, "").length);
  const identify = (text) => {
    const normalized = normalize(text);
    const key = reverse.get(normalized);
    if (key) return { key, params: {} };
    for (const item of patterns) {
      const match = normalized.match(item.regex);
      if (match) return { key: item.key, params: Object.fromEntries(item.names.map((name, i) => [name, match[i + 1]])) };
    }
    return null;
  };
  const t = (source, params = {}) => {
    const found = identify(source) || { key: source, params: {} };
    let value = catalog[found.key]?.[language] ?? catalog[found.key]?.ru ?? found.key;
    Object.entries({ ...found.params, ...params }).forEach(([name, replacement]) => {
      value = value.split(`{${name}}`).join(String(replacement));
    });
    return value;
  };
  const textMemory = new WeakMap();
  const attributeMemory = new WeakMap();
  const opaque = "[data-i18n-skip], script, style, pre, code, textarea, .message-content";
  const attrs = ["placeholder", "title", "aria-label", "data-suggestion", "data-tool-label"];
  const localizeNode = (node) => {
    if (node.nodeType === 3) {
      if (node.parentElement?.closest(opaque)) return;
      let memo = textMemory.get(node);
      if (!memo || memo.rendered !== node.nodeValue) {
        const found = identify(node.nodeValue);
        if (!found) { textMemory.delete(node); return; }
        memo = { ...found, prefix: node.nodeValue.match(/^\s*/)[0], suffix: node.nodeValue.match(/\s*$/)[0], rendered: node.nodeValue };
      }
      const rendered = memo.prefix + t(memo.key, memo.params) + memo.suffix;
      memo.rendered = rendered;
      textMemory.set(node, memo);
      if (node.nodeValue !== rendered) node.nodeValue = rendered;
      return;
    }
    if (node.nodeType !== 1 && node.nodeType !== 9 && node.nodeType !== 11) return;
    if (node.nodeType === 1) {
      if (node.closest("[data-i18n-skip], script, style, pre, code")) return;
      const memory = attributeMemory.get(node) || {};
      attrs.forEach((name) => {
        const current = node.getAttribute(name);
        if (current === null) return;
        let memo = memory[name];
        if (!memo || memo.rendered !== current) {
          const found = identify(current);
          if (!found) { delete memory[name]; return; }
          memo = { ...found, rendered: current };
        }
        memo.rendered = t(memo.key, memo.params);
        memory[name] = memo;
        if (current !== memo.rendered) node.setAttribute(name, memo.rendered);
      });
      attributeMemory.set(node, memory);
      if (node.matches("textarea, input")) return; // Never translate form values.
    }
    [...node.childNodes].forEach(localizeNode);
  };
  const apply = (next) => {
    language = next;
    document.documentElement.lang = next;
    document.querySelectorAll("[data-language-select]").forEach((select) => { select.value = next; });
    localizeNode(document.documentElement);
    document.querySelectorAll("[data-utc-time]").forEach((element) => {
      element.textContent = window.PythonTeacherApp?.formatTimestamp(element.dataset.utcTime, element.dataset.withDate === "true") || element.textContent;
    });
    document.dispatchEvent(new CustomEvent("languagechange", { detail: { language: next } }));
  };
  const save = async () => {
    if (saving) return;
    saving = true;
    try {
      while (language !== savedLanguage) {
        const target = language;
        const requestedRevision = revision;
        try {
          await window.PythonTeacherApp.fetchJSON("/api/settings/language", { method: "PATCH", body: { language: target } });
          savedLanguage = target;
        } catch (error) {
          if (revision === requestedRevision) {
            apply(savedLanguage);
            window.PythonTeacherApp.showNotice("Не удалось сохранить язык. Возвращён предыдущий выбор.", "error");
            break;
          }
          // A newer selection is still queued; do not roll it back.
        }
      }
    } finally { saving = false; }
  };
  window.PythonTeacherI18n = {
    t, translate: localizeNode,
    get language() { return language; },
    get locale() { return { ru: "ru-RU", kk: "kk-KZ", en: "en-US" }[language]; },
    change(next) {
      if (!["ru", "kk", "en"].includes(next)) return;
      revision += 1;
      apply(next);
      return save();
    },
  };
  document.addEventListener("DOMContentLoaded", () => {
    document.querySelectorAll("[data-language-select]").forEach((select) => {
      select.value = language;
      select.addEventListener("change", () => window.PythonTeacherI18n.change(select.value));
    });
    localizeNode(document.documentElement);
    new MutationObserver((records) => {
      for (const record of records) {
        if (record.type === "childList") record.addedNodes.forEach(localizeNode);
        else localizeNode(record.target);
      }
    }).observe(document.documentElement, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: attrs });
  });
})();
