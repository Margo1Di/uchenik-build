const pages = ["home", "learning", "chat", "knowledge", "notes", "skills", "development", "connect", "telegram", "settings", "activity"];

function show(name) {
  pages.forEach((page) => {
    document.getElementById(page).hidden = page !== name;
  });
  document.querySelectorAll("nav a").forEach((link) => {
    link.classList.toggle("active", link.dataset.go === name);
  });
  if (name === "chat") loadTurns();
  if (name === "knowledge") loadKnowledge("");
  if (name === "activity") loadTasks();
  if (name === "settings") loadSettings();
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

function selectedText() {
  const sel = window.getSelection();
  if (!sel || sel.isCollapsed) return "";
  const node = sel.anchorNode && (sel.anchorNode.parentElement || sel.anchorNode);
  if (node && node.closest && node.closest("input, textarea")) return "";
  return String(sel).replace(/\s+/g, " ").trim().slice(0, 8000);
}

async function ask(text) {
  const result = await api("/v1/dialogue", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message: text, selection: selectedText() }),
  });
  show("chat");
  await loadTurns();
  if (result.needs_choice) showFix(result);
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
  await loadKnowledge(document.getElementById("search-q").value.trim());
};

async function loadKnowledge(query) {
  const data = await api("/v1/knowledge?q=" + encodeURIComponent(query || ""));
  renderHits(data.hits);
}

function renderHits(hits) {
  const box = document.getElementById("hits");
  if (!hits.length) {
    box.innerHTML = `<p class="muted">Ничего не нашлось. Это честный пустой ответ, не догадка.</p>`;
    return;
  }
  box.innerHTML = hits.map((hit) => {
    const tags = (hit.tags || []).map((tag) => `<span class="tag">${escapeHtml(tag)}</span>`).join(" ");
    const when = hit.created_utc ? ` · ${escapeHtml(formatWhen(hit.created_utc))}` : "";
    return `
    <article class="item">
      <div class="grow">
        <h3>${escapeHtml(hit.title)}</h3>
        <small>${escapeHtml(hit.source)}${when}</small>
        <p>${escapeHtml(hit.snippet)}</p>
        ${tags ? `<p>${tags}</p>` : ""}
      </div>
    </article>`;
  }).join("");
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
  await loadVoice();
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
  const download = document.getElementById("update-download");
  download.hidden = true;
  try {
    const result = await api("/v1/backup", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ check: true }) });
    box.textContent = result.summary;
    download.hidden = !result.can_download;
  } catch (error) {
    box.textContent = error.message;
  }
};
document.getElementById("update-download").onclick = async () => {
  const box = document.getElementById("backup-status");
  try {
    const result = await api("/v1/backup", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ download: true }) });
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

async function loadTelegram() {
  const data = await api("/v1/telegram");
  document.getElementById("telegram-status").textContent = data.api_set
    ? "Данные приложения сохранены на этом компьютере. " + data.note
    : data.note;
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
      }),
    });
    document.getElementById("tg-hash").value = "";
    box.textContent = result.note;
  } catch (error) {
    box.textContent = error.message;
  }
};

document.getElementById("tg-clear").onclick = async () => {
  const result = await api("/v1/telegram", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ clear: true }),
  });
  document.getElementById("tg-id").value = "";
  document.getElementById("tg-hash").value = "";
  document.getElementById("telegram-status").textContent = result.note;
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
const STATUS = { completed: "готово", failed: "не вышло", running: "идёт", queued: "в очереди" };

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

let voiceState = null;
let voiceRec = null;
let voiceArm = null;
let voiceMode = "";
let voiceLock = false;
let voiceSession = 0;

function voiceNote(text) {
  const note = document.getElementById("voice-note");
  const settings = document.getElementById("voice-settings-note");
  const home = document.getElementById("home");
  const homeStatus = document.getElementById("home-status");
  if (note) note.textContent = text || "";
  if (settings && text) settings.textContent = text;
  if (homeStatus && home && !home.hidden && text) homeStatus.textContent = text;
}

function paintVoice(data) {
  voiceState = data;
  document.querySelectorAll(".mic").forEach((button) => {
    const on = !!(voiceRec || data.listening);
    button.classList.toggle("listening", on);
    button.textContent = on ? "Стоп" : "Говорить";
    button.setAttribute("aria-pressed", on ? "true" : "false");
  });
  const mic = document.getElementById("voice-mic-switch");
  const quiet = document.getElementById("voice-quiet");
  const tts = document.getElementById("voice-tts");
  const call = document.getElementById("voice-call");
  const priv = document.getElementById("voice-private");
  if (mic) mic.textContent = data.mic_enabled ? "Выключить микрофон" : "Включить микрофон";
  if (quiet) quiet.textContent = data.quiet ? "Тихий режим включён" : "Тихий режим";
  if (tts) tts.textContent = data.tts_enabled ? "Не говорить вслух" : "Отвечать голосом";
  if (call) call.textContent = data.conference_mic === "open" ? "Созвон закончился" : "Я на созвоне";
  if (priv) priv.textContent = data.isolation_confirmed ? "Говорю только сюда" : "Говорю только сюда";
  const settings = document.getElementById("voice-settings-note");
  if (settings) {
    const ready = data.model_ready ? "Распознавание уже на этом компьютере." : "Распознавание ещё не скачано. В первый раз понадобится интернет, около 23 МБ.";
    const progress = data.download && data.download.message ? data.download.message : "";
    settings.textContent = [data.note, progress, ready].filter(Boolean).join(" ");
  }
}

async function loadVoice() {
  try {
    paintVoice(await api("/v1/voice"));
  } catch (error) {
    voiceNote(error.message);
  }
}

async function patchVoice(body) {
  const payload = Object.assign({ expected_version: voiceState ? voiceState.version : undefined }, body);
  const data = await api("/v1/voice", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  paintVoice(data);
  if (data.note) voiceNote(data.note);
  return data;
}

function showFix(result) {
  const box = document.getElementById("voice-fix");
  if (!box || !result || !result.saved_id) return;
  const alternatives = result.alternatives || [];
  box.hidden = false;
  box.innerHTML = `
    <p>Если имелось в виду другое, поправьте текст.</p>
    <textarea class="field full" id="fix-body" aria-label="Что сохранить"></textarea>
    <div class="row">
      <button class="btn primary" type="button" id="fix-yes">Да, это</button>
      <button class="btn" type="button" id="fix-save">Сохранить поправку</button>
      ${alternatives.map((item, index) => `<button class="btn" type="button" data-alt="${index}">Сохранить: ${escapeHtml(item.label || "другое")}</button>`).join("")}
    </div>`;
  box.querySelector("#fix-body").value = result.preview || "";
  box.querySelector("#fix-yes").onclick = () => sendFix({ confirm: true, saved_id: result.saved_id });
  box.querySelector("#fix-save").onclick = () => sendFix({ saved_id: result.saved_id, body: box.querySelector("#fix-body").value });
  box.querySelectorAll("[data-alt]").forEach((button) => {
    button.onclick = () => {
      const item = alternatives[Number(button.dataset.alt)];
      if (item) sendFix({ saved_id: result.saved_id, body: item.text || "" });
    };
  });
}

async function sendFix(body) {
  const box = document.getElementById("voice-fix");
  try {
    const result = await api("/v1/knowledge/save", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (box) box.hidden = true;
    voiceNote(result.summary || "Сохранил.");
    await loadTurns();
  } catch (error) {
    voiceNote(error.message);
  }
}

function floatTo16k(chunks, rate) {
  let total = 0;
  chunks.forEach((chunk) => { total += chunk.length; });
  const joined = new Float32Array(total);
  let offset = 0;
  chunks.forEach((chunk) => { joined.set(chunk, offset); offset += chunk.length; });
  if (!rate || rate === 16000) return joined;
  const outLen = Math.max(1, Math.round(joined.length * 16000 / rate));
  const out = new Float32Array(outLen);
  const scale = rate / 16000;
  for (let i = 0; i < outLen; i += 1) {
    const pos = i * scale;
    const left = Math.min(joined.length - 1, Math.floor(pos));
    const right = Math.min(joined.length - 1, left + 1);
    const mix = pos - left;
    out[i] = joined[left] * (1 - mix) + joined[right] * mix;
  }
  return out;
}

function wavBase64(samples) {
  const buffer = new ArrayBuffer(44 + samples.length * 2);
  const view = new DataView(buffer);
  const write = (pos, text) => { for (let i = 0; i < text.length; i += 1) view.setUint8(pos + i, text.charCodeAt(i)); };
  write(0, "RIFF");
  view.setUint32(4, 36 + samples.length * 2, true);
  write(8, "WAVE");
  write(12, "fmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, 16000, true);
  view.setUint32(28, 32000, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  write(36, "data");
  view.setUint32(40, samples.length * 2, true);
  let pos = 44;
  for (let i = 0; i < samples.length; i += 1) {
    const sample = Math.max(-1, Math.min(1, samples[i] || 0));
    view.setInt16(pos, sample < 0 ? sample * 0x8000 : sample * 0x7fff, true);
    pos += 2;
  }
  const bytes = new Uint8Array(buffer);
  let binary = "";
  for (let i = 0; i < bytes.length; i += 0x8000) {
    binary += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
  }
  return btoa(binary);
}

async function beginMic() {
  if (voiceLock || voiceRec) return;
  voiceLock = true;
  const session = ++voiceSession;
  try {
    await openMic(session);
  } finally {
    voiceLock = false;
  }
}

async function openMic(session) {
  if (!voiceState) await loadVoice();
  if (session !== voiceSession) return;
  if (voiceState && !voiceState.can_listen) {
    voiceNote(voiceState.note || "Сейчас я не слушаю. Напишите текстом.");
    return;
  }
  if (voiceState && !voiceState.model_ready) {
    voiceNote("В первый раз скачиваю распознавание речи, около 23 МБ. Интернет нужен только для этого.");
  }
  let stream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true } });
  } catch (error) {
    voiceNote("Нет доступа к микрофону. Разрешите его в системе или напишите текстом.");
    return;
  }
  if (session !== voiceSession) {
    stream.getTracks().forEach((track) => track.stop());
    return;
  }
  try {
    await patchVoice({ listening: true });
  } catch (error) {
    stream.getTracks().forEach((track) => track.stop());
    voiceNote(error.message);
    return;
  }
  if (session !== voiceSession || (voiceState && !voiceState.can_listen)) {
    stream.getTracks().forEach((track) => track.stop());
    if (voiceState && !voiceState.can_listen) voiceNote(voiceState.note || "Сейчас я не слушаю. Напишите текстом.");
    return;
  }
  const ctx = new AudioContext();
  const source = ctx.createMediaStreamSource(stream);
  const proc = ctx.createScriptProcessor(4096, 1, 1);
  const mute = ctx.createGain();
  mute.gain.value = 0;
  const chunks = [];
  const maxSamples = ctx.sampleRate * 60;
  let total = 0;
  proc.onaudioprocess = (event) => {
    if (total >= maxSamples) return;
    const data = event.inputBuffer.getChannelData(0);
    total += data.length;
    chunks.push(new Float32Array(data));
  };
  source.connect(proc);
  proc.connect(mute);
  mute.connect(ctx.destination);
  voiceRec = { stream, ctx, proc, chunks, rate: ctx.sampleRate };
  if (voiceState) paintVoice(voiceState);
}

async function endMic() {
  voiceSession += 1;
  const rec = voiceRec;
  voiceRec = null;
  if (voiceState) paintVoice(voiceState);
  if (!rec) return;
  rec.proc.disconnect();
  rec.stream.getTracks().forEach((track) => track.stop());
  try { await patchVoice({ listening: false }); } catch (error) {}
  const samples = floatTo16k(rec.chunks, rec.rate);
  try { await rec.ctx.close(); } catch (error) {}
  voiceNote("Распознаю речь на этом компьютере.");
  const progressTimer = setInterval(() => {
    api("/v1/voice").then((data) => {
      if (data.download && data.download.message) voiceNote(data.download.message);
    }).catch(() => {});
  }, 700);
  try {
    const result = await api("/v1/voice/utterance", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        audio_base64: wavBase64(samples),
        stream: "owner_mic",
        selection: selectedText(),
        expected_version: voiceState ? voiceState.version : undefined,
      }),
    });
    if (result.version && voiceState) voiceState.version = result.version;
    voiceNote(result.summary || result.note || "");
    if (result.answer) {
      show("chat");
      await loadTurns();
      if (result.needs_choice) showFix(result);
    }
    await loadVoice();
  } catch (error) {
    voiceNote(error.message);
    await loadVoice();
  } finally {
    clearInterval(progressTimer);
  }
}

document.querySelectorAll(".mic").forEach((button) => {
  button.addEventListener("pointerdown", (event) => {
    if (event.button !== 0) return;
    try { button.setPointerCapture(event.pointerId); } catch (error) {}
    voiceArm = setTimeout(() => {
      voiceArm = null;
      voiceMode = "hold";
      beginMic();
    }, 250);
  });
  button.addEventListener("pointerup", () => {
    if (voiceArm) {
      clearTimeout(voiceArm);
      voiceArm = null;
      voiceMode = "toggle";
      if (voiceRec) endMic();
      else beginMic();
      return;
    }
    if (voiceMode === "hold") endMic();
  });
});

document.getElementById("voice-interrupt").onclick = async () => {
  try {
    const result = await api("/v1/voice/interrupt", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ expected_version: voiceState ? voiceState.version : undefined }),
    });
    paintVoice(result);
    voiceNote(result.summary || "");
  } catch (error) {
    voiceNote(error.message);
  }
};

document.getElementById("voice-mic-switch").onclick = () => patchVoice({ mic_enabled: !(voiceState && voiceState.mic_enabled) }).catch((error) => voiceNote(error.message));
document.getElementById("voice-private").onclick = () => patchVoice({ isolation_confirmed: true, conference_mic: "unknown" }).catch((error) => voiceNote(error.message));
document.getElementById("voice-call").onclick = () => {
  const open = voiceState && voiceState.conference_mic === "open";
  patchVoice({ conference_mic: open ? "closed" : "open" }).catch((error) => voiceNote(error.message));
};
document.getElementById("voice-quiet").onclick = () => patchVoice({ quiet: !(voiceState && voiceState.quiet) }).catch((error) => voiceNote(error.message));
document.getElementById("voice-tts").onclick = () => patchVoice({ tts_enabled: !(voiceState && voiceState.tts_enabled) }).catch((error) => voiceNote(error.message));

async function loadTurns() {
  const data = await api("/v1/dialogue");
  const box = document.getElementById("turns");
  if (!data.turns.length) {
    box.innerHTML = `<p class="muted">История пуста. Спросите с главной или отсюда.</p>`;
  } else {
    box.innerHTML = data.turns.map((turn) => {
      const klass = turn.role === "user" ? "bubble" : "reply";
      const who = turn.role === "user" ? "Вы" : "Ученик";
      return `<div class="${klass}"><small>${who}</small><p>${escapeHtml(turn.body)}</p></div>`;
    }).join("");
  }
  if (data.pending) showFix(data.pending);
}

const params = new URLSearchParams(location.search);
const asked = params.get("theme");
if (asked === "dark" || asked === "light") applyTheme(asked);
const initial = params.get("page");
show(pages.includes(initial) ? initial : "home");
loadContinue().catch((error) => status(error.message));
