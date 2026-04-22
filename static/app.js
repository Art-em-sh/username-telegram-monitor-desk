const state = {
  view: "dashboard",
  data: null,
  selectedMessageId: null,
  selectedDraftKey: "neutral",
  composerText: "",
  selectedAccountId: null,
  filters: { source: "all", risk: "all", status: "pending" },
  toastTimer: null,
};

const viewMeta = {
  dashboard: ["Operator Workspace", "Дашборд", "Сводка по очереди и состоянию аккаунтов."],
  accounts: ["Accounts", "Аккаунты", "Подключенные Telegram-аккаунты и их ограничения."],
  sources: ["Monitoring Sources", "Источники", "Куда смотрим и какие ключевые группы назначены."],
  keywords: ["Keywords & Context", "Ключевые слова", "Группы ключей и AI-контекст для анализа."],
  inbox: ["Inbox", "Входящие", "Главная рабочая область для review и ручного подтверждения."],
  logs: ["Action Log", "Журнал", "История действий операторов и системных событий."],
  settings: ["Safety Controls", "Настройки", "Глобальные ограничения и рабочий режим."],
};

const qs = (selector) => document.querySelector(selector);
const qsa = (selector) => [...document.querySelectorAll(selector)];

document.addEventListener("DOMContentLoaded", () => {
  bindStaticEvents();
  refreshData();
});

async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const body = await response.json();
  if (!response.ok || !body.ok) {
    throw new Error(body.error || "Request failed");
  }
  return body.data;
}

async function refreshData(message) {
  try {
    state.data = await api("/api/bootstrap");
    syncSelection();
    renderAll();
    if (message) showToast(message);
  } catch (error) {
    showToast(error.message || "Не удалось загрузить данные.");
  }
}

function bindStaticEvents() {
  qsa(".nav-link").forEach((button) => {
    button.addEventListener("click", () => {
      state.view = button.dataset.view;
      renderAll();
    });
  });

  qs("#account-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    await mutate("/api/accounts", { label: form.get("label"), phoneNumber: form.get("phoneNumber") }, "Аккаунт добавлен.");
    event.currentTarget.reset();
  });

  qs("#source-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const keywordGroupIds = qsa("#source-group-options input:checked").map((input) => Number(input.value));
    await mutate("/api/sources", { title: form.get("title"), url: form.get("url"), type: form.get("type"), notes: form.get("notes"), keywordGroupIds }, "Источник добавлен.");
    event.currentTarget.reset();
    qsa("#source-group-options input").forEach((input) => (input.checked = false));
  });

  qs("#keyword-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    await mutate("/api/keyword-groups", {
      name: form.get("name"),
      description: form.get("description"),
      keywords: splitList(form.get("keywords")),
      exactKeywords: splitList(form.get("exactKeywords")),
      negativeKeywords: splitList(form.get("negativeKeywords")),
      morphologyEnabled: form.get("morphologyEnabled") === "on",
    }, "Группа ключевых слов добавлена.");
    event.currentTarget.reset();
  });

  qs("#context-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    await mutate("/api/context", {
      productDescription: qs("#context-product").value,
      toneOfVoice: qs("#context-tone").value,
      rules: qs("#context-rules").value,
      goodExamples: qs("#context-good").value,
      badExamples: qs("#context-bad").value,
    }, "AI-контекст обновлен.", "PUT");
  });

  qs("#settings-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    await mutate("/api/settings", {
      workspaceName: qs("#settings-workspace").value,
      monitorOnly: qs("#settings-monitor").checked,
      allowDirectMessages: qs("#settings-dm").checked,
      minDispatchDelaySeconds: Number(qs("#settings-delay").value),
      maxMessagesPerHour: Number(qs("#settings-hourly").value),
      maxMessagesPerDay: Number(qs("#settings-daily").value),
    }, "Настройки сохранены.", "PUT");
  });

  ["#filter-source", "#filter-risk", "#filter-status"].forEach((selector) => {
    qs(selector).addEventListener("change", () => {
      state.filters.source = qs("#filter-source").value;
      state.filters.risk = qs("#filter-risk").value;
      state.filters.status = qs("#filter-status").value;
      syncSelection();
      renderInbox();
    });
  });

  qs("#message-list").addEventListener("click", (event) => {
    const card = event.target.closest("[data-message-id]");
    if (!card) return;
    selectMessage(Number(card.dataset.messageId));
  });

  qs("#message-detail").addEventListener("click", async (event) => {
    const draftButton = event.target.closest("[data-draft-key]");
    if (draftButton) {
      const message = getSelectedMessage();
      state.selectedDraftKey = draftButton.dataset.draftKey;
      state.composerText = message.analysis.drafts[state.selectedDraftKey] || "";
      renderInbox();
      return;
    }
    const action = event.target.closest("[data-action]")?.dataset.action;
    if (!action) return;
    const message = getSelectedMessage();
    if (!message) return;
    if (action === "approve") {
      await mutate(`/api/messages/${message.id}/approve`, {
        accountId: Number(state.selectedAccountId),
        draftVariant: state.selectedDraftKey,
        finalText: state.composerText,
      }, "Сообщение поставлено в очередь.");
    }
    if (action === "reject") {
      await mutate(`/api/messages/${message.id}/reject`, { reason: "Оператор отклонил рекомендацию." }, "Сообщение отклонено.");
    }
    if (action === "irrelevant") {
      await mutate(`/api/messages/${message.id}/irrelevant`, { note: "Сообщение помечено как нецелевое." }, "Сообщение помечено как нецелевое.");
    }
  });

  qs("#message-detail").addEventListener("input", (event) => {
    if (event.target.id === "composer-text") state.composerText = event.target.value;
  });
  qs("#message-detail").addEventListener("change", (event) => {
    if (event.target.id === "composer-account") state.selectedAccountId = Number(event.target.value);
  });

  qs("#recent-matches").addEventListener("click", (event) => {
    const button = event.target.closest("[data-open-message]");
    if (!button) return;
    state.view = "inbox";
    selectMessage(Number(button.dataset.openMessage));
  });
}

async function mutate(path, payload, successMessage, method = "POST") {
  try {
    state.data = await api(path, { method, body: JSON.stringify(payload) });
    syncSelection();
    renderAll();
    showToast(successMessage);
  } catch (error) {
    showToast(error.message || "Операция не удалась.");
  }
}

function syncSelection() {
  const filtered = getFilteredMessages();
  const exists = filtered.some((item) => item.id === state.selectedMessageId);
  if (!exists) {
    const fallback = filtered[0] || state.data.inbox[0] || null;
    state.selectedMessageId = fallback ? fallback.id : null;
  }
  const selected = getSelectedMessage();
  if (!selected) return;
  const firstDraftKey = Object.keys(selected.analysis.drafts || {})[0] || "neutral";
  state.selectedDraftKey = selected.analysis.drafts[state.selectedDraftKey] ? state.selectedDraftKey : firstDraftKey;
  state.composerText = selected.analysis.drafts[state.selectedDraftKey] || "";
  const readyAccount = getReadyAccounts()[0];
  state.selectedAccountId = readyAccount ? readyAccount.id : null;
}

function getReadyAccounts() {
  return state.data.accounts.filter((item) => item.status === "active" && item.rateLimitStatus === "ready");
}

function getFilteredMessages() {
  return state.data.inbox.filter((item) => {
    const risk = item.analysis?.riskLevel || "low";
    return (state.filters.source === "all" || String(item.sourceId) === state.filters.source)
      && (state.filters.risk === "all" || risk === state.filters.risk)
      && (state.filters.status === "all" || item.status === state.filters.status);
  });
}

function getSelectedMessage() {
  return state.data?.inbox.find((item) => item.id === state.selectedMessageId) || null;
}

function selectMessage(messageId) {
  state.selectedMessageId = messageId;
  const selected = getSelectedMessage();
  if (!selected) return;
  state.selectedDraftKey = Object.keys(selected.analysis.drafts || {})[0] || "neutral";
  state.composerText = selected.analysis.drafts[state.selectedDraftKey] || "";
  state.selectedAccountId = getReadyAccounts()[0]?.id || null;
  renderInbox();
}

function renderAll() {
  if (!state.data) return;
  renderChrome();
  renderDashboard();
  renderAccounts();
  renderSources();
  renderKeywords();
  renderInbox();
  renderLogs();
  renderSettings();
}

function renderChrome() {
  const [overline, title, subtitle] = viewMeta[state.view];
  qs("#view-overline").textContent = overline;
  qs("#view-title").textContent = title;
  qs("#view-subtitle").textContent = subtitle;
  qsa(".nav-link").forEach((button) => button.classList.toggle("active", button.dataset.view === state.view));
  qsa(".screen").forEach((panel) => panel.classList.toggle("active", panel.dataset.viewPanel === state.view));
  qs("#monitor-pill").textContent = state.data.settings.monitorOnly ? "Monitor only" : "Manual send enabled";
  qs("#updated-pill").textContent = `Updated ${formatDate(state.data.settings.updatedAt)}`;
  qs("#sidebar-foot").innerHTML = `<strong>${escapeHtml(state.data.settings.workspaceName)}</strong><br>${escapeHtml(state.data.settings.currentOperatorName)}`;
}

function renderDashboard() {
  qs("#metric-grid").innerHTML = state.data.dashboard.metrics.map((item) => `
    <article class="metric-card"><span class="metric-label">${escapeHtml(item.label)}</span><strong class="metric-value">${item.value}</strong><span class="metric-hint">${escapeHtml(item.hint)}</span></article>
  `).join("");
  qs("#pipeline-grid").innerHTML = Object.entries(state.data.dashboard.pipeline).map(([key, value]) => `<div class="pipeline-card"><strong>${value}</strong><span>${escapeHtml(key)}</span></div>`).join("");
  qs("#alert-list").innerHTML = state.data.dashboard.alerts.map((item) => `<div class="alert-card ${item.tone}"><strong>${item.value} · ${escapeHtml(item.title)}</strong><span>${escapeHtml(item.detail)}</span></div>`).join("");
  qs("#recent-matches").innerHTML = state.data.dashboard.recentMatches.map((item) => `
    <button class="mini-card ghost" data-open-message="${item.id}">
      <strong>${escapeHtml(item.authorDisplayName)} · ${escapeHtml(item.sourceTitle)}</strong>
      <span>${escapeHtml(item.text.slice(0, 120))}</span>
    </button>
  `).join("");
}

function renderAccounts() {
  qs("#account-grid").innerHTML = state.data.accounts.map((item) => `
    <article class="account-card">
      <div class="message-title"><h4>${escapeHtml(item.label)}</h4><span class="badge status-${item.status}">${escapeHtml(item.status)}</span></div>
      <div class="stack-row"><span>${escapeHtml(item.phoneNumber)}</span><span class="badge">${escapeHtml(item.rateLimitStatus)}</span></div>
      <div class="metric-hint">Лимиты: ${item.hourlyLimit}/час · ${item.dailyLimit}/день</div>
      <div class="metric-hint">Последняя активность: ${formatDate(item.lastActiveAt)}</div>
      ${item.floodWaitUntil ? `<div class="metric-hint">Flood wait до ${formatDate(item.floodWaitUntil)}</div>` : ""}
      ${item.lastError ? `<div class="metric-hint">${escapeHtml(item.lastError)}</div>` : ""}
    </article>
  `).join("");
}

function renderSources() {
  qs("#sources-body").innerHTML = state.data.sources.map((item) => `
    <tr>
      <td><strong>${escapeHtml(item.title)}</strong><br><span class="metric-hint">${escapeHtml(item.url)}</span></td>
      <td>${escapeHtml(item.type)}</td>
      <td><span class="badge status-${item.status}">${escapeHtml(item.status)}</span></td>
      <td>${item.keywordGroups.map((group) => `<span class="badge">${escapeHtml(group)}</span>`).join(" ")}</td>
      <td>${formatDate(item.lastCheckedAt)}</td>
      <td>${escapeHtml(item.notes || "")}</td>
    </tr>
  `).join("");
  qs("#source-group-options").innerHTML = state.data.keywordGroups.map((group) => `
    <label class="checkbox-chip"><input type="checkbox" value="${group.id}"><span>${escapeHtml(group.name)}</span></label>
  `).join("");
  qs("#filter-source").innerHTML = `<option value="all">Все</option>` + state.data.sources.map((item) => `<option value="${item.id}">${escapeHtml(item.title)}</option>`).join("");
  qs("#filter-source").value = state.filters.source;
}

function renderKeywords() {
  qs("#keyword-grid").innerHTML = state.data.keywordGroups.map((group) => `
    <article class="keyword-card">
      <div class="message-title"><h4>${escapeHtml(group.name)}</h4><span class="badge">${group.morphologyEnabled ? "morphology on" : "morphology off"}</span></div>
      <div class="metric-hint">${escapeHtml(group.description)}</div>
      <div>${group.keywords.map((item) => `<span class="badge">${escapeHtml(item)}</span>`).join(" ")}</div>
      <div class="metric-hint">Exact: ${escapeHtml(group.exactKeywords.join(", ") || "—")}</div>
      <div class="metric-hint">Negative: ${escapeHtml(group.negativeKeywords.join(", ") || "—")}</div>
    </article>
  `).join("");
  const ctx = state.data.aiContext;
  qs("#context-product").value = ctx.productDescription;
  qs("#context-tone").value = ctx.toneOfVoice;
  qs("#context-rules").value = ctx.rules;
  qs("#context-good").value = ctx.goodExamples;
  qs("#context-bad").value = ctx.badExamples;
}

function renderInbox() {
  const items = getFilteredMessages();
  qs("#message-list").innerHTML = items.map((item) => `
    <article class="message-card ${item.id === state.selectedMessageId ? "active" : ""}" data-message-id="${item.id}">
      <div class="message-title"><strong>${escapeHtml(item.authorDisplayName)}</strong><span class="badge status-${item.status}">${escapeHtml(item.status)}</span></div>
      <div class="message-meta"><span>${escapeHtml(item.sourceTitle)}</span><span class="badge ${item.analysis.riskLevel}">${escapeHtml(item.analysis.riskLevel)}</span><span>${item.analysis.relevanceScore}/10</span></div>
      <div class="message-snippet">${escapeHtml(item.text.slice(0, 150))}</div>
      <div class="message-foot"><span class="badge">${escapeHtml(item.keywordMatched)}</span><span>${formatDate(item.timestamp)}</span></div>
    </article>
  `).join("") || `<div class="empty-state">По текущим фильтрам ничего нет.</div>`;

  const item = getSelectedMessage();
  if (!item) {
    qs("#message-detail").innerHTML = `Нет выбранного сообщения.`;
    return;
  }
  const drafts = Object.entries(item.analysis.drafts || {});
  const readyAccounts = getReadyAccounts();
  const disabled = state.data.settings.monitorOnly || item.status !== "pending" || readyAccounts.length === 0;
  qs("#message-detail").innerHTML = `
    <div class="detail-block">
      <div class="message-title"><h3>${escapeHtml(item.authorDisplayName)} · ${escapeHtml(item.sourceTitle)}</h3><span class="badge status-${item.status}">${escapeHtml(item.status)}</span></div>
      <div class="message-meta"><span>@${escapeHtml(item.authorUsername || "unknown")}</span><span class="badge ${item.analysis.riskLevel}">${escapeHtml(item.analysis.riskLevel)}</span><span>Relevance ${item.analysis.relevanceScore}/10</span><span>${escapeHtml(item.analysis.recommendation)}</span></div>
      <p>${escapeHtml(item.text)}</p>
      <div class="metric-hint">${escapeHtml(item.surroundingContext || "")}</div>
      <div class="link-row"><a href="${escapeHtml(item.permalink)}" target="_blank" rel="noreferrer">Открыть сообщение</a></div>
    </div>
    <div class="detail-block">
      <h4>AI reasoning</h4>
      <p>${escapeHtml(item.analysis.reasoning || "")}</p>
      <div class="metric-hint">Model: ${escapeHtml(item.analysis.modelName || "n/a")} · Tokens: ${item.analysis.tokensUsed || "n/a"}</div>
    </div>
    <div class="detail-block">
      <h4>Draft variants</h4>
      <div class="draft-tabs">${drafts.map(([key]) => `<button class="draft-tab ${key === state.selectedDraftKey ? "active" : ""}" data-draft-key="${escapeHtml(key)}">${escapeHtml(key)}</button>`).join("")}</div>
      <label><span>Финальный текст</span><textarea id="composer-text" rows="6">${escapeHtml(state.composerText)}</textarea></label>
      <label><span>Аккаунт отправителя</span><select id="composer-account">${readyAccounts.map((account) => `<option value="${account.id}" ${account.id === state.selectedAccountId ? "selected" : ""}>${escapeHtml(account.label)}</option>`).join("")}</select></label>
      <div class="detail-actions">
        <button class="primary" data-action="approve" ${disabled ? "disabled" : ""}>Подтвердить и поставить в очередь</button>
        <button class="secondary" data-action="reject" ${item.status !== "pending" ? "disabled" : ""}>Отклонить</button>
        <button class="ghost" data-action="irrelevant" ${item.status !== "pending" ? "disabled" : ""}>Пометить как нецелевое</button>
      </div>
      ${state.data.settings.monitorOnly ? `<div class="metric-hint">Сейчас включен режим "Только мониторинг" - approve будет заблокирован и в UI, и на сервере.</div>` : ""}
    </div>
  `;
}

function renderLogs() {
  qs("#logs-body").innerHTML = state.data.logs.map((item) => `
    <tr>
      <td>${formatDate(item.timestamp)}</td>
      <td><strong>${escapeHtml(item.actionType)}</strong><br><span class="metric-hint">${escapeHtml(item.operatorName || "—")}</span></td>
      <td>${escapeHtml(item.messageText || item.finalText || "Системное событие")}</td>
      <td>${escapeHtml(item.accountLabel || "—")}</td>
      <td><span class="badge status-${item.status || "draft"}">${escapeHtml(item.status || "draft")}</span></td>
      <td>${escapeHtml(item.errorMessage || "—")}</td>
    </tr>
  `).join("");
}

function renderSettings() {
  const settings = state.data.settings;
  qs("#settings-workspace").value = settings.workspaceName;
  qs("#settings-delay").value = settings.minDispatchDelaySeconds;
  qs("#settings-hourly").value = settings.maxMessagesPerHour;
  qs("#settings-daily").value = settings.maxMessagesPerDay;
  qs("#settings-monitor").checked = settings.monitorOnly;
  qs("#settings-dm").checked = settings.allowDirectMessages;
}

function splitList(value) {
  return String(value || "").split(",").map((item) => item.trim()).filter(Boolean);
}

function formatDate(value) {
  if (!value) return "—";
  return new Date(value).toLocaleString("ru-RU", { dateStyle: "short", timeStyle: "short" });
}

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function showToast(message) {
  const toast = qs("#toast");
  toast.textContent = message;
  toast.classList.add("visible");
  window.clearTimeout(state.toastTimer);
  state.toastTimer = window.setTimeout(() => toast.classList.remove("visible"), 2400);
}
