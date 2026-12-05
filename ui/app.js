const pages = ["home", "learning", "chat", "knowledge", "notes", "skills", "development", "connect", "telegram", "settings", "activity"];

function show(name) {
  pages.forEach((page) => {
    document.getElementById(page).hidden = page !== name;
  });
  document.querySelectorAll("nav a").forEach((link) => {
    link.classList.toggle("active", link.dataset.go === name);
  });
  if (name === "chat") loadTurns();
  if (name === "activity") loadTasks();
  if (name === "settings") {
    loadSettings();
    loadTelegram();
  }
  if (name === "connect") loadConnect();
  if (name === "telegram") loadTelegram();
  if (name === "home") loadContinue();
  if (name === "learning" || name === "notes") loadDocuments();
  if (name === "learning") loadCapture();
}

document.addEventListener("click", (event) => {
  const node = event.target.closest("[data-go]");
  if (!node) return;
  event.preventDefault();
  show(node.dataset.go);
});

function applyTheme(theme) {
  const dark = theme === "dark";
  document.body.classList.toggle("dark", dark);
  document.body.classList.toggle("light", !dark);
  document.getElementById("theme").textContent = dark ? "Светлая" : "Тёмная";
  try { localStorage.setItem("uchenik-theme", dark ? "dark" : "light"); } catch (error) {}
}

document.getElementById("theme").onclick = () => {
  applyTheme(document.body.classList.contains("dark") ? "light" : "dark");
};
applyTheme(document.body.classList.contains("dark") ? "dark" : "light");

async function api(path, options) {
  const response = await fetch(path, options);
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "Ошибка");
  return data;
}

function status(text) {
  document.getElementById("home-status").textContent = text || "";
}

document.getElementById("open-course").onclick = async () => {
  try {
    const result = await api("/v1/browser/open", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url: document.getElementById("course-url").value }),
    });
    status(result.summary);
  } catch (error) {
    status(error.message);
  }
};
document.getElementById("read-course").onclick = async () => {
  status("Читаю открытый курс: уроки и материалы. Окно браузера не закрывайте.");
  try {
    const result = await api("/v1/browser/course", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
    status(result.summary || "Курс прочитан.");
    loadContinue();
  } catch (error) {
    status(error.message);
  }
};
document.getElementById("read-page").onclick = async () => {
  try {
    const result = await api("/v1/browser/read", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
    status(result.summary || "Страница прочитана.");
    loadContinue();
  } catch (error) {
    status(error.message);
  }
};
document.getElementById("pick-files").onclick = () => document.getElementById("file-input").click();

document.getElementById("file-input").onchange = async (event) => {
  const files = [...event.target.files];
  const payload = [];
  for (const file of files) {
    payload.push({ name: file.name, text: await file.text() });
  }
  try {
    const result = await api("/v1/imports", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ files: payload }),
    });
    status(result.summary);
    loadContinue();
  } catch (error) {
    status(error.message);
  }
};

document.getElementById("import-folder").onclick = async () => {
  try {
    const tauri = window.__TAURI__;
    if (!tauri || !tauri.core || !tauri.core.invoke) {
      status("Выбор папки открывается в окне программы Ученик, системным диалогом.");
      return;
    }
    const directory = await tauri.core.invoke("pick_folder");
    if (!directory) return;
    const result = await api("/v1/imports", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ directory }),
    });
    status(result.summary);
    loadContinue();
  } catch (error) {
    status(error.message);
  }
};

async function ask(text) {
  const result = await api("/v1/dialogue", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message: text }),
  });
  show("chat");
  await loadTurns();
  return result;
}

document.getElementById("home-composer").onsubmit = async (event) => {
  event.preventDefault();
  const input = document.getElementById("home-q");
  const text = input.value.trim();
  if (!text) return;
  input.value = "";
  try {
    await ask(text);
  } catch (error) {
    status(error.message);
  }
};

document.getElementById("chat-form").onsubmit = async (event) => {
  event.preventDefault();
  const input = document.getElementById("chat-q");
  const text = input.value.trim();
  if (!text) return;
  input.value = "";
  try {
    await ask(text);
  } catch (error) {
    const box = document.getElementById("turns");
    box.insertAdjacentHTML("beforeend", `<p class="warn">${escapeHtml(error.message)}</p>`);
  }
};

document.getElementById("search-form").onsubmit = async (event) => {
  event.preventDefault();
  const query = document.getElementById("search-q").value.trim();
  const data = await api("/v1/knowledge?q=" + encodeURIComponent(query));
  renderHits(data.hits);
};

async function loadTurns() {
  const data = await api("/v1/dialogue");
  const box = document.getElementById("turns");
  if (!data.turns.length) {
    box.innerHTML = `<p class="muted">История пуста. Спросите с главной или отсюда.</p>`;
    return;
  }
  box.innerHTML = data.turns.map((turn) => {
    const klass = turn.role === "user" ? "bubble" : "reply";
    const who = turn.role === "user" ? "Вы" : "Ученик";
    return `<div class="${klass}"><small>${who}</small><p>${escapeHtml(turn.body)}</p></div>`;
  }).join("");
}

function renderHits(hits) {
  const box = document.getElementById("hits");
  if (!hits.length) {
    box.innerHTML = `<p class="muted">Ничего не нашлось. Это честный пустой ответ, не догадка.</p>`;
    return;
  }
  box.innerHTML = hits.map((hit) => `
    <article class="item">
      <div class="grow">
        <h3>${escapeHtml(hit.title)}</h3>
        <small>${escapeHtml(hit.source)}</small>
        <p>${escapeHtml(hit.snippet)}</p>
      </div>
    </article>`).join("");
}

async function loadContinue() {
  const data = await api("/v1/activity");
  const done = data.tasks.find((task) => task.status === "completed");
  const box = document.getElementById("continue-box");
  if (!done) return;
  box.innerHTML = `<div class="grow"><h3>${escapeHtml(done.summary)}</h3><small>${escapeHtml(formatWhen(done.updated_utc))}</small></div><button class="btn" type="button" id="open-knowledge">Открыть знания</button>`;
  document.getElementById("open-knowledge").onclick = () => show("knowledge");
}

async function loadSettings() {
  const data = await api("/v1/settings");
  document.getElementById("base-url").value = data.base_url || "";
  document.getElementById("model").value = data.model || "";
  document.getElementById("api-key").value = "";
  document.getElementById("settings-status").textContent = data.key_set
    ? "Ключ сохранён. " + data.balance.note
    : "Ключ ещё не задан. " + data.balance.note;
}

document.getElementById("settings-form").onsubmit = async (event) => {
  event.preventDefault();
  const body = {
    base_url: document.getElementById("base-url").value,
    model: document.getElementById("model").value,
  };
  const key = document.getElementById("api-key").value;
  if (key) body.api_key = key;
  try {
    await api("/v1/settings", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    await loadSettings();
  } catch (error) {
    document.getElementById("settings-status").textContent = error.message;
  }
};

document.getElementById("backup-create").onclick = async () => {
  const box = document.getElementById("backup-status");
  try {
    const result = await api("/v1/backup", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
    box.textContent = result.summary;
  } catch (error) {
    box.textContent = error.message;
  }
};
document.getElementById("backup-restore").onclick = async () => {
  const box = document.getElementById("backup-status");
  try {
    const listed = await api("/v1/backup");
    const name = (listed.backups || []).slice(-1)[0];
    if (!name) {
      box.textContent = "Копий ещё нет.";
      return;
    }
    const result = await api("/v1/backup", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ restore: true, name }),
    });
    box.textContent = result.summary;
  } catch (error) {
    box.textContent = error.message;
  }
};
document.getElementById("update-check").onclick = async () => {
  const box = document.getElementById("backup-status");
  try {
    const result = await api("/v1/backup", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ check: true }) });
    box.textContent = result.summary;
  } catch (error) {
    box.textContent = error.message;
  }
};

document.getElementById("clear-key").onclick = async () => {
  await api("/v1/settings", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ clear_key: true }) });
  await loadSettings();
};

function connectCard(app) {
  const state = !app.installed ? "Не установлена" : app.connected ? "Подключена" : "Найдена";
  const button = app.installed && app.can_write
    ? `<button class="btn" type="button" data-connect="${escapeHtml(app.id)}" ${app.connected ? "data-undo=\"1\"" : ""}>${app.connected ? "Отключить" : "Подключить"}</button>`
    : "";
  const detail = app.detail
    ? `<details><summary>Подробнее</summary><p>${escapeHtml(app.detail)}</p></details>`
    : "";
  return `<article class="item"><div class="grow"><h3>${escapeHtml(app.title)}</h3><small>${state}</small><p>${escapeHtml(app.plain || app.note || "")}</p>${detail}</div><div class="row">${button}</div></article>`;
}

async function loadConnect() {
  const data = await api("/v1/connect");
  document.getElementById("connect-stdio").value = data.snippet.stdio;
  document.getElementById("connect-http").value = data.snippet.http;
  const apps = data.apps || [];
  const present = apps.filter((app) => app.installed);
  const absent = apps.filter((app) => !app.installed);
  document.getElementById("connect-apps").innerHTML = [...present, ...absent].map(connectCard).join("");
}

document.getElementById("connect-apps").onclick = async (event) => {
  const connect = event.target.closest("[data-connect]");
  if (!connect) return;
  const box = document.getElementById("connect-status");
  try {
    const result = await api("/v1/connect", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(connect.dataset.undo ? { id: connect.dataset.connect, undo: true } : { id: connect.dataset.connect }),
    });
    box.textContent = result.summary;
    loadConnect();
  } catch (error) {
    box.textContent = error.message;
  }
};

document.getElementById("connect-copy").onclick = async () => {
  const text = document.getElementById("connect-stdio").value + "\n\n" + document.getElementById("connect-http").value;
  const box = document.getElementById("connect-status");
  try {
    await navigator.clipboard.writeText(text);
    box.textContent = "Настройка скопирована. Вставьте её в свою программу.";
  } catch (error) {
    box.textContent = "Не удалось скопировать. Откройте «Подробнее» у программы или попросите вставить текст из окна.";
  }
};

async function loadCapture() {
  const data = await api("/v1/capture");
  const box = document.getElementById("capture-status");
  if (box && !box.textContent) box.textContent = data.note;
}

async function capture(body) {
  const box = document.getElementById("capture-status");
  try {
    const result = await api("/v1/capture", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    box.textContent = result.summary || result.note || "";
    loadDocuments();
  } catch (error) {
    box.textContent = error.message;
  }
}

document.getElementById("capture-once").onclick = () => capture({});
document.getElementById("capture-start").onclick = () => capture({ start: true });
document.getElementById("capture-stop").onclick = () => capture({ stop: true });

let telegramPlanVersion = 0;

function renderTelegram(data) {
  const bot = data.bot || {};
  telegramPlanVersion = data.plan && data.plan.version ? data.plan.version : 0;
  const line = document.getElementById("telegram-bot-line");
  const settingsLine = document.getElementById("settings-telegram-status");
  const codeLine = document.getElementById("settings-code");
  const botText = bot.note || "Не подключён.";
  if (line) line.textContent = botText;
  if (settingsLine) settingsLine.textContent = botText;
  if (codeLine) codeLine.textContent = bot.pairing_code ? "Код для своего бота: " + bot.pairing_code : "";
  const source = document.getElementById("telegram-status");
  if (source) source.textContent = data.note || "";
  const plan = document.getElementById("tg-plan");
  if (plan) {
    const chosen = (data.plan && data.plan.sources) || [];
    const pending = (data.plan && data.plan.pending) || [];
    const rows = chosen.map((item) => `<article class="item"><div class="grow"><h3>${escapeHtml(item.title)}</h3><small>${escapeHtml(item.kind === "group" ? "учебная группа" : "канал")}</small></div></article>`);
    if (pending.length) rows.push(`<p class="muted">В папке есть новые каналы. Они не читаются, пока вы их не подтвердите.</p>`);
    plan.innerHTML = rows.join("");
  }
  const reminders = document.getElementById("tg-reminders");
  if (reminders) {
    const items = data.reminders || [];
    reminders.innerHTML = items.length
      ? items.map((item) => `<article class="item"><div class="grow"><h3>${escapeHtml(item.text || "Практика")}</h3><small>${item.sent ? "отправлено" : "ждёт"} · ${escapeHtml(formatWhen(item.due_utc))}</small></div></article>`).join("")
      : "";
  }
}

async function loadTelegram() {
  const data = await api("/v1/telegram");
  renderTelegram(data);
}

document.getElementById("telegram-form").onsubmit = async (event) => {
  event.preventDefault();
  const box = document.getElementById("telegram-status");
  try {
    const result = await api("/v1/telegram", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        api_id: document.getElementById("tg-id").value,
        api_hash: document.getElementById("tg-hash").value,
        consent: document.getElementById("tg-consent").checked,
      }),
    });
    document.getElementById("tg-hash").value = "";
    renderTelegram(result);
  } catch (error) {
    box.textContent = error.message;
  }
};

document.getElementById("tg-clear").onclick = async () => {
  const result = await api("/v1/telegram", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ revoke: true }),
  });
  document.getElementById("tg-id").value = "";
  document.getElementById("tg-hash").value = "";
  document.getElementById("tg-consent").checked = false;
  renderTelegram(result);
};

document.getElementById("telegram-plan").onsubmit = async (event) => {
  event.preventDefault();
  const box = document.getElementById("telegram-status");
  const peers = [];
  const channelId = document.getElementById("tg-channel-id").value.trim();
  if (channelId) {
    peers.push({
      id: channelId,
      kind: "channel",
      broadcast: true,
      title: document.getElementById("tg-channel-title").value.trim() || "Канал",
    });
  }
  const folders = [];
  const folderId = document.getElementById("tg-folder-id").value.trim();
  if (folderId) {
    const include = document.getElementById("tg-folder-channels").value.split(",").map((item) => item.trim()).filter(Boolean).map((id) => ({
      id,
      kind: "channel",
      broadcast: true,
      title: document.getElementById("tg-channel-title").value.trim() || "Канал",
    }));
    folders.push({
      id: Number(folderId),
      title: document.getElementById("tg-folder-title").value.trim() || "Папка",
      automatic: false,
      include,
      pinned: [],
      exclude: [],
    });
  }
  const groups = [];
  const groupId = document.getElementById("tg-group-id").value.trim();
  if (groupId) {
    groups.push({
      id: groupId,
      title: document.getElementById("tg-group-title").value.trim() || "Учебная группа",
      qualified: true,
      participants_ok: document.getElementById("tg-group-people").checked,
      content_ok: document.getElementById("tg-group-rights").checked,
    });
  }
  try {
    const result = await api("/v1/telegram", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        selection: {
          consent_read: true,
          mode: document.getElementById("tg-mode").value,
          expected_version: telegramPlanVersion,
          rights: {
            read: true,
            retain: document.getElementById("tg-retain").checked,
            infer: document.getElementById("tg-model").checked,
            external_model: document.getElementById("tg-model").checked,
          },
          peers,
          folders,
          qualified_groups: groups,
        },
      }),
    });
    renderTelegram(result);
  } catch (error) {
    box.textContent = error.message;
  }
};

document.getElementById("phrase-form").onsubmit = async (event) => {
  event.preventDefault();
  const box = document.getElementById("phrase-status");
  try {
    const result = await api("/v1/telegram", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ phrase: document.getElementById("tg-phrase").value }),
    });
    box.textContent = (result.replies || []).join(" ");
    if (result.telegram) renderTelegram(result.telegram);
  } catch (error) {
    box.textContent = error.message;
  }
};

document.getElementById("bot-form").onsubmit = async (event) => {
  event.preventDefault();
  const box = document.getElementById("settings-telegram-status");
  const token = document.getElementById("tg-token").value;
  document.getElementById("tg-token").value = "";
  try {
    const result = await api("/v1/telegram", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ bot_token: token }),
    });
    renderTelegram(result);
  } catch (error) {
    box.textContent = error.message;
  }
};

document.getElementById("tg-disconnect").onclick = async () => {
  const result = await api("/v1/telegram", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ bot_clear: true }),
  });
  renderTelegram(result);
};

document.getElementById("remind-form").onsubmit = async (event) => {
  event.preventDefault();
  const box = document.getElementById("settings-telegram-status");
  const raw = document.getElementById("tg-remind-due").value;
  const body = { text: document.getElementById("tg-remind-text").value };
  if (raw) {
    const when = new Date(raw);
    if (Number.isNaN(when.getTime())) {
      box.textContent = "Дата напоминания записана неверно.";
      return;
    }
    body.due_utc = when.toISOString();
  }
  try {
    const result = await api("/v1/telegram", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ reminder: body }),
    });
    renderTelegram(result);
    box.textContent = "Напоминание поставлено. Если бот подключён, оно придёт и в Telegram.";
  } catch (error) {
    box.textContent = error.message;
  }
};

async function loadDocuments() {
  const data = await api("/v1/documents");
  const lessons = document.getElementById("lessons");
  const notes = document.getElementById("note-list");
  const all = data.documents || [];
  const noteItems = all.filter((item) => String(item.source || "").startsWith("заметка"));
  if (lessons) {
    lessons.innerHTML = all.length ? all.map(documentCard).join("") : `<div class="item"><div class="grow"><h3>В базе пока пусто</h3><small>Откройте курс в браузере и нажмите «Прочитать курс».</small></div><button class="btn" type="button" data-go="home">На главную</button></div>`;
  }
  if (notes) {
    notes.innerHTML = noteItems.length ? noteItems.map(documentCard).join("") : `<p class="muted">Заметок ещё нет.</p>`;
  }
}

function documentCard(item) {
  return `<article class="item"><div class="grow"><h3>${escapeHtml(item.title)}</h3><small>${escapeHtml(item.source)} · ${escapeHtml(formatWhen(item.created_utc))}</small></div></article>`;
}

document.getElementById("note-form").onsubmit = async (event) => {
  event.preventDefault();
  const text = document.getElementById("note-text").value.trim();
  const box = document.getElementById("note-status");
  if (!text) {
    box.textContent = "Напишите текст заметки.";
    return;
  }
  try {
    const result = await api("/v1/imports", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ files: [{ name: "заметка.txt", text }] }),
    });
    box.textContent = result.saved ? "Заметка сохранена." : "Такая заметка уже есть.";
    if (result.saved) document.getElementById("note-text").value = "";
    loadDocuments();
  } catch (error) {
    box.textContent = error.message;
  }
};

async function loadTasks() {
  const data = await api("/v1/activity");
  const box = document.getElementById("tasks");
  if (!data.tasks.length) {
    box.innerHTML = `<p class="muted">Задач ещё не было.</p>`;
    return;
  }
  box.innerHTML = data.tasks.map((task) => `
    <article class="item">
      <div class="grow">
        <h3>${escapeHtml(task.summary)}</h3>
        <small>${escapeHtml(formatStatus(task.status))} · ${escapeHtml(formatWhen(task.updated_utc))}</small>
        <p>${escapeHtml(task.detail || "")}</p>
      </div>
    </article>`).join("");
}

const MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября", "декабря"];
const STATUS = { completed: "готово", failed: "не вышло", running: "идёт", queued: "в очереди", blocked: "пока нельзя" };

function formatWhen(value) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  const hours = String(date.getHours()).padStart(2, "0");
  const minutes = String(date.getMinutes()).padStart(2, "0");
  return `${date.getDate()} ${MONTHS[date.getMonth()]}, ${hours}:${minutes}`;
}

function formatStatus(value) {
  return STATUS[value] || value;
}

function escapeHtml(value) {
  return String(value || "").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[char]));
}

const params = new URLSearchParams(location.search);
const asked = params.get("theme");
if (asked === "dark" || asked === "light") applyTheme(asked);
const initial = params.get("page");
show(pages.includes(initial) ? initial : "home");
loadContinue().catch((error) => status(error.message));
