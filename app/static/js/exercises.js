document.addEventListener("DOMContentLoaded", () => {
  const generateForm = document.getElementById("exercise-generate-form");
  const checkForm = document.getElementById("exercise-check-form");
  const generateButton = document.getElementById("generate-exercise-button");
  const checkButton = document.getElementById("check-exercise-button");
  const exerciseCard = document.getElementById("exercise-card");
  const exerciseEmpty = document.getElementById("exercise-empty");
  const exerciseIdInput = document.getElementById("exercise-id");
  const exerciseTitle = document.getElementById("exercise-title");
  const exerciseDescription = document.getElementById("exercise-description");
  const exerciseHint = document.getElementById("exercise-hint");
  const topicBadge = document.getElementById("exercise-topic-badge");
  const difficultyBadge = document.getElementById("exercise-difficulty-badge");
  const solutionInput = document.getElementById("exercise-solution");
  const feedbackBox = document.getElementById("exercise-feedback");
  const recentList = document.getElementById("recent-exercises-list");
  const practiceTopicPill = document.getElementById("practice-topic-pill");
  const practiceDifficultyPill = document.getElementById("practice-difficulty-pill");
  const practiceTitle = document.getElementById("practice-title");
  const practiceSummary = document.getElementById("practice-summary");
  const practiceDifficultyFill = document.getElementById("practice-difficulty-fill");
  const practiceFeedbackState = document.getElementById("practice-feedback-state");

  if (!generateForm || !checkForm || !exerciseIdInput) return;

  const drafts = new Map();
  const feedback = new Map();
  let selectionRevision = 0;
  let solutionRevision = 0;
  let checkRequestId = 0;
  let generateRequestId = 0;

  solutionInput.addEventListener("input", () => {
    solutionRevision += 1;
    drafts.set(String(exerciseIdInput.value), solutionInput.value);
    feedbackBox.innerHTML = "<p>Решение изменено. Отправь текущий вариант на проверку.</p>";
    setFeedbackState("Ожидаю проверку", "Оценка будет относиться к текущему варианту решения.");
  });

  const difficultyWidthMap = {
    "Легко": 38,
    "Средне": 64,
    "Чуть сложнее": 88,
  };

  const setFeedbackState = (title, description, kind = "info") => {
    if (!practiceFeedbackState) return;
    practiceFeedbackState.className = `status-box status-box-${kind}`;
    practiceFeedbackState.innerHTML = `
      <strong>${window.PythonTeacherApp.escapeHtml(title)}</strong>
      <p>${window.PythonTeacherApp.escapeHtml(description)}</p>
    `;
  };

  const updatePracticeSnapshot = (exercise, mode = "loaded") => {
    if (practiceTopicPill) practiceTopicPill.textContent = exercise.topic || "Без темы";
    if (practiceDifficultyPill) practiceDifficultyPill.textContent = exercise.difficulty || "Без сложности";
    if (practiceTitle) practiceTitle.textContent = exercise.title || "Сначала сгенерируй упражнение";
    if (practiceSummary) {
      practiceSummary.textContent =
        mode === "generated"
          ? "Новая задача готова. Теперь переходи к решению и проверке."
          : "Задача загружена. Напиши решение и отправь его на проверку.";
    }
    if (practiceDifficultyFill) {
      practiceDifficultyFill.style.width = `${difficultyWidthMap[exercise.difficulty] || Number(exercise.difficultyWidth) || 0}%`;
    }
    setFeedbackState("Ожидаю решение", "После проверки здесь появится наглядный статус результата.");
  };

  const renderExercise = (exercise) => {
    drafts.set(String(exerciseIdInput.value), solutionInput.value);
    selectionRevision += 1;
    checkRequestId += 1;
    window.PythonTeacherApp.setButtonLoading(checkButton, false);
    exerciseIdInput.value = exercise.id;
    solutionInput.value = drafts.get(String(exercise.id)) || "";
    [exerciseTitle, exerciseHint, topicBadge, difficultyBadge, practiceTopicPill, practiceDifficultyPill, practiceTitle].filter(Boolean).forEach((node) => node.setAttribute("data-i18n-skip", ""));
    exerciseTitle.textContent = exercise.title;
    exerciseDescription.innerHTML = window.PythonTeacherApp.textToParagraphs(exercise.description);
    exerciseHint.textContent = exercise.hint;
    topicBadge.textContent = exercise.topic;
    difficultyBadge.textContent = exercise.difficulty;
    exerciseCard.classList.remove("hidden");
    if (exerciseEmpty) exerciseEmpty.classList.add("hidden");
    updatePracticeSnapshot(exercise);
    feedbackBox.innerHTML = "<p>Напиши решение и нажми «Проверить решение».</p>";
    const previous = feedback.get(String(exercise.id));
    if (previous?.solution === solutionInput.value) renderFeedback(previous);
  };

  const prependRecentExercise = (exercise, active = true) => {
    if (!recentList) return;
    const emptyNote = recentList.querySelector(".muted");
    if (emptyNote) emptyNote.remove();

    if (active) recentList.querySelectorAll(".recent-card").forEach((item) => {
      item.classList.remove("recent-card-active");
    });

    const item = document.createElement("button");
    item.type = "button";
    item.className = `recent-card ${active ? "recent-card-active" : ""}`;
    item.dataset.exerciseId = exercise.id;
    item.dataset.title = exercise.title;
    item.dataset.description = exercise.description;
    item.dataset.difficulty = exercise.difficulty;
    item.dataset.topic = exercise.topic;
    item.dataset.hint = exercise.hint;
    item.dataset.difficultyWidth = String(difficultyWidthMap[exercise.difficulty] || 38);
    item.innerHTML = `
      <span data-i18n-skip class="badge badge-topic">${window.PythonTeacherApp.escapeHtml(exercise.topic)}</span>
      <strong data-i18n-skip>${window.PythonTeacherApp.escapeHtml(exercise.title)}</strong>
      <span data-i18n-skip class="muted">${window.PythonTeacherApp.escapeHtml(exercise.difficulty)}</span>
      <span class="session-activity-bar">
        <span class="session-activity-fill" style="width: ${difficultyWidthMap[exercise.difficulty] || 38}%;"></span>
      </span>
    `;
    recentList.prepend(item);
  };

  const openRecentExercise = (button) => {
    recentList?.querySelectorAll(".recent-card").forEach((item) => {
      item.classList.remove("recent-card-active");
    });
    button.classList.add("recent-card-active");

    renderExercise({
      id: button.dataset.exerciseId,
      title: button.dataset.title,
      description: button.dataset.description,
      difficulty: button.dataset.difficulty,
      topic: button.dataset.topic,
      hint: button.dataset.hint,
      difficultyWidth: button.dataset.difficultyWidth,
    });
  };

  const renderFeedback = (attempt) => {
    feedbackBox.innerHTML = `<div data-i18n-skip>${attempt.feedback_html}</div>`;
    setFeedbackState(
      attempt.is_correct ? "Решение принято" : "Есть что улучшить",
      attempt.is_correct ? "Можно переходить к следующему шагу." : "Посмотри разбор и попробуй ещё раз.",
      attempt.is_correct ? "success" : "info",
    );
  };

  if (recentList) {
    recentList.addEventListener("click", (event) => {
      const button = event.target.closest(".recent-card");
      if (!button) return;
      openRecentExercise(button);
    });
  }

  generateForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const topic = document.getElementById("exercise-topic").value.trim();
    const difficulty = document.getElementById("exercise-difficulty").value;
    const requestId = ++generateRequestId;
    const selection = selectionRevision;
    const solution = solutionRevision;

    window.PythonTeacherApp.setButtonLoading(generateButton, true, "Генерирую...");
    try {
      const data = await window.PythonTeacherApp.fetchJSON("/api/exercises/generate", {
        method: "POST",
        body: { topic, difficulty },
      });
      if (requestId !== generateRequestId) return;
      if (selection !== selectionRevision || solution !== solutionRevision) {
        prependRecentExercise(data.exercise, false);
        window.PythonTeacherApp.showNotice("Новое упражнение добавлено в список. Текущий черновик сохранён.", "success");
        return;
      }
      renderExercise(data.exercise);
      updatePracticeSnapshot(data.exercise, "generated");
      prependRecentExercise(data.exercise);
      feedbackBox.innerHTML = `
        <div class="empty-state">
          <div class="empty-icon">py</div>
          <h3>Упражнение готово</h3>
          <p>Напиши решение ниже и отправь его на проверку.</p>
        </div>
      `;
      window.PythonTeacherApp.showNotice("Новое упражнение создано.", "success");
    } catch (error) {
      if (requestId !== generateRequestId) return;
      window.PythonTeacherApp.showNotice(error.message, "error", "Не удалось создать упражнение");
    } finally {
      if (requestId === generateRequestId) window.PythonTeacherApp.setButtonLoading(generateButton, false);
    }
  });

  checkForm.addEventListener("submit", async (event) => {
    event.preventDefault();

    const exerciseId = Number(exerciseIdInput.value);
    const solution = solutionInput.value;

    if (!exerciseId) {
      window.PythonTeacherApp.showNotice("Сначала выбери или сгенерируй упражнение.", "error", "Нет упражнения");
      return;
    }

    if (!solution.trim()) {
      window.PythonTeacherApp.showNotice("Напиши хотя бы черновик решения.", "error", "Решение пустое");
      solutionInput.focus();
      return;
    }

    const requestId = ++checkRequestId;
    const revision = solutionRevision;
    const isCurrent = () => requestId === checkRequestId && Number(exerciseIdInput.value) === exerciseId && revision === solutionRevision;
    window.PythonTeacherApp.setButtonLoading(checkButton, true, "Проверяю...");
    feedbackBox.innerHTML = "<div class=\"loading-card\"><p>Учитель проверяет решение…</p></div>";

    try {
      const data = await window.PythonTeacherApp.fetchJSON("/api/exercises/check", {
        method: "POST",
        body: { exercise_id: exerciseId, solution },
      });
      feedback.set(String(exerciseId), data.attempt);
      if (!isCurrent()) return;
      feedbackBox.innerHTML = `<div data-i18n-skip>${data.attempt.feedback_html}</div>`;
      setFeedbackState(
        data.attempt.is_correct ? "Решение принято" : "Есть что улучшить",
        data.attempt.is_correct
          ? "Логика сработала. Можно переходить к следующему маленькому шагу."
          : "В решении есть зацепки. Посмотри разбор и попробуй ещё раз.",
        data.attempt.is_correct ? "success" : "info",
      );
      const noticeKind = data.attempt.is_correct ? "success" : "info";
      const noticeTitle = data.attempt.is_correct ? "Решение принято" : "Есть что улучшить";
      const noticeMessage = data.attempt.is_correct
        ? "Отлично. Можно перейти к следующей маленькой задаче."
        : "Это нормально. Посмотри подсказки и попробуй еще раз.";
      window.PythonTeacherApp.showNotice(noticeMessage, noticeKind, noticeTitle);
    } catch (error) {
      if (!isCurrent()) return;
      setFeedbackState("Ошибка проверки", error.message, "error");
      feedbackBox.innerHTML = `
        <div class="alert alert-error">
          <div>
            <p class="alert-title">Ошибка</p>
            <p class="alert-text">${window.PythonTeacherApp.escapeHtml(error.message)}</p>
          </div>
        </div>
      `;
    } finally {
      if (requestId === checkRequestId) window.PythonTeacherApp.setButtonLoading(checkButton, false);
    }
  });

  if (exerciseIdInput.value) {
    updatePracticeSnapshot(
      {
        id: exerciseIdInput.value,
        title: exerciseTitle.textContent,
        difficulty: difficultyBadge.textContent,
        topic: topicBadge.textContent,
      },
      "loaded",
    );
    recentList?.querySelector(".recent-card")?.classList.add("recent-card-active");
  }
});
