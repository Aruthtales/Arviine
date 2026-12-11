/** Arviine main app — klien NDJSON tipis ke Agent Core (PRD §7.3, slice 1). */
import { invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";

/** Pesan NDJSON dari Core; field bervariasi per type. */
interface CoreMessage {
  type: string;
  text?: string;
  state?: string;
  model?: string;
  core_version?: string;
  run_id?: string;
  code?: string;
  message?: string;
  session_id?: string;
  active_session_id?: string;
  title?: string;
  messages?: Array<{ sender?: string; text?: string; isError?: boolean }>;
  sessions?: Array<{ id: string; title: string; updated_at?: number; message_count?: number }>;
  commands?: string[];
  models?: string[];
  session_title?: string;
  active_model?: string;
  has_summary?: boolean;
  preset?: string;
  base_url?: string;
  presets?: Record<string, { base_url?: string }>;
  api_key_masked?: string;
}

/** Setting LLM yang ditampilkan panel; API key mentah tidak pernah dikirim Core ke UI. */
interface SettingsState {
  preset: string;
  model: string;
  base_url: string;
  api_key_masked: string;
  presets: Record<string, { base_url?: string }>;
}

const connEl = document.getElementById("conn") as HTMLSpanElement;
const modelSelect = document.getElementById("model-select") as HTMLSelectElement;
const stateEl = document.getElementById("state") as HTMLSpanElement;
const transcriptEl = document.getElementById("transcript") as HTMLElement;
const formEl = document.getElementById("composer") as HTMLFormElement;
const inputEl = document.getElementById("input") as HTMLInputElement;
const stopBtn = document.getElementById("stop") as HTMLButtonElement;
const sessionsEl = document.getElementById("sessions") as HTMLElement;
const newSessionBtn = document.getElementById("new-session") as HTMLButtonElement;
const slashEl = document.getElementById("slash-hints") as HTMLElement;
const settingsBtn = document.getElementById("settings-btn") as HTMLButtonElement;
const settingsDialog = document.getElementById("settings-dialog") as HTMLDialogElement;
const settingsForm = document.getElementById("settings-form") as HTMLFormElement;
const presetInput = document.getElementById("settings-preset") as HTMLSelectElement;
const baseUrlInput = document.getElementById("settings-base-url") as HTMLInputElement;
const settingsModelInput = document.getElementById("settings-model") as HTMLInputElement;
const apiKeyInput = document.getElementById("settings-api-key") as HTMLInputElement;
const settingsStatus = document.getElementById("settings-status") as HTMLParagraphElement;
const settingsTestBtn = document.getElementById("settings-test") as HTMLButtonElement;
const settingsCloseBtn = document.getElementById("settings-close") as HTMLButtonElement;

/** Daftar perintah lokal untuk autocomplete; Core tetap jadi eksekutornya. */
const SLASH_COMMANDS = [
  "/clear", "/new", "/resume", "/sessions", "/session",
  "/compact", "/model", "/models", "/help",
];

let activeRunId = "";
let currentBubble: HTMLDivElement | null = null;
let currentSettings: SettingsState | null = null;

/** Tambah gelembung chat ke transcript dan scroll ke bawah. */
function addBubble(sender: "user" | "assistant" | "system" | "error", text: string): HTMLDivElement {
  const bubble = document.createElement("div");
  bubble.className = `bubble ${sender}`;
  bubble.textContent = text;
  transcriptEl.appendChild(bubble);
  transcriptEl.scrollTop = transcriptEl.scrollHeight;
  return bubble;
}

/** Perbarui indikator koneksi di header. */
function setConnected(ok: boolean): void {
  connEl.textContent = ok ? "terhubung" : "terputus";
  connEl.classList.toggle("off", !ok);
}

/** Tangani satu pesan Core: state, streaming token, dan error. */
function handleMessage(msg: CoreMessage): void {
  switch (msg.type) {
    case "hello_ok":
      setConnected(true);
      void requestSessions();
      void requestSettings();
      void requestModels();
      break;
    case "_disconnected":
      setConnected(false);
      break;
    case "state":
      stateEl.textContent = msg.state ?? "idle";
      break;
    case "run_started":
      activeRunId = msg.run_id ?? "";
      stopBtn.hidden = false;
      currentBubble = null;
      break;
    case "user_message":
      // Pesan dari klien lain (floating QML); yang mengirim sudah render lokal.
      addBubble("user", msg.text ?? "");
      break;
    case "session_cleared":
      transcriptEl.replaceChildren();
      addBubble("system", "Riwayat sesi dibersihkan.");
      break;
    case "token":
      if (!currentBubble) currentBubble = addBubble("assistant", "");
      currentBubble.textContent += msg.text ?? "";
      transcriptEl.scrollTop = transcriptEl.scrollHeight;
      break;
    case "final":
      stopBtn.hidden = true;
      activeRunId = "";
      currentBubble = null;
      void requestSessions();
      break;
    case "sessions_list":
      renderSessions(msg.sessions ?? [], msg.active_session_id ?? "");
      break;
    case "session_created":
      transcriptEl.replaceChildren();
      addBubble("system", `Sesi baru: ${msg.title ?? "Percakapan"}`);
      void requestSessions();
      break;
    case "session_resumed":
      transcriptEl.replaceChildren();
      for (const item of msg.messages ?? []) {
        addBubble(item.isError ? "error" : (item.sender === "user" ? "user" : "assistant"), item.text ?? "");
      }
      addBubble("system", `Dilanjutkan: ${msg.title ?? "Percakapan"}`);
      void requestSessions();
      break;
    case "session_deleted":
      void requestSessions();
      break;
    case "models_list":
      renderModels(msg.models ?? [], msg.model ?? currentSettings?.model ?? "");
      addBubble("system", `Model tersedia:\n${(msg.models ?? []).join("\n") || "(kosong)"}`);
      break;
    case "settings":
      applySettings(msg);
      break;
    case "settings_changed":
      applySettings(msg);
      addBubble("system", `Provider diubah ke ${msg.preset ?? "?"} / ${msg.model ?? "?"}.`);
      break;
    case "connection_ok":
      settingsStatus.textContent = `Terhubung. ${(msg.models ?? []).length} model tersedia.`;
      renderModels(msg.models ?? [], currentSettings?.model ?? "");
      break;
    case "connection_failed":
      settingsStatus.textContent = `[${msg.code ?? "error"}] ${msg.message ?? "Gagal terhubung"}`;
      break;
    case "command_help":
      addBubble("system", `Perintah:\n${(msg.commands ?? []).join("\n")}`);
      break;
    case "session_info":
      addBubble("system", `Sesi: ${msg.session_title ?? "Percakapan"}\nModel: ${msg.active_model ?? "Z"}\nRingkasan: ${msg.has_summary ? "aktif" : "belum ada"}`);
      break;
    case "command_ok":
      if (settingsDialog.open) {
        apiKeyInput.value = "";
        settingsStatus.textContent = "Pengaturan tersimpan.";
        settingsDialog.close();
      }
      break;
    case "error":
      addBubble("error", `[${msg.code ?? "internal"}] ${msg.message ?? "Error tidak diketahui"}`);
      if (settingsDialog.open) {
        settingsStatus.textContent = `[${msg.code ?? "error"}] ${msg.message ?? "Error"}`;
      }
      stopBtn.hidden = true;
      break;
    default:
      // Slice 1: tool cards, history, settings menyusul di slice berikutnya.
      break;
  }
}

/** Minta Core mengirim daftar sesi untuk sidebar. */
function requestSessions(): Promise<void> {
  return invoke("core_send", { msg: { type: "list_sessions", limit: 50 } });
}

/** Minta ringkasan setting LLM; API key hanya berbentuk mask. */
function requestSettings(): Promise<void> {
  return invoke("core_send", { msg: { type: "get_settings" } });
}

/** Minta daftar model dari endpoint aktif untuk selector model. */
function requestModels(): Promise<void> {
  return invoke("core_send", { msg: { type: "get_models" } });
}

/** Isi state setting dari pesan Core dan sinkronkan selector model. */
function applySettings(msg: Partial<CoreMessage>): void {
  currentSettings = {
    preset: msg.preset ?? "9router",
    model: msg.active_model ?? msg.model ?? "",
    base_url: msg.base_url ?? "",
    api_key_masked: msg.api_key_masked ?? "",
    presets: msg.presets ?? {},
  };
  presetInput.value = currentSettings.preset;
  baseUrlInput.value = currentSettings.base_url;
  settingsModelInput.value = currentSettings.model;
  apiKeyInput.placeholder = currentSettings.api_key_masked
    ? `Tersimpan ${currentSettings.api_key_masked} — kosongkan untuk tidak mengubah`
    : "Kosongkan untuk tidak mengubah";
  if (currentSettings.model) {
    const active = currentSettings.model;
    const exists = Array.from(modelSelect.options).some((option) => option.value === active);
    if (!exists) {
      const option = document.createElement("option");
      option.value = active;
      option.textContent = active;
      modelSelect.appendChild(option);
    }
    modelSelect.value = active;
  }
}

/** Isi dropdown model; model aktif tetap dipertahankan bila ada. */
function renderModels(models: string[], active: string): void {
  modelSelect.replaceChildren();
  const options = active && !models.includes(active) ? [active, ...models] : models;
  for (const name of options) {
    const option = document.createElement("option");
    option.value = name;
    option.textContent = name;
    option.selected = name === active;
    modelSelect.appendChild(option);
  }
}

/** Kumpulkan draft settings dari form; API key dikirim hanya bila diisi. */
function settingsPayload(): Record<string, string> {
  return {
    type: "set_settings",
    preset: presetInput.value,
    base_url: baseUrlInput.value.trim(),
    model: settingsModelInput.value.trim(),
    ...(apiKeyInput.value ? { api_key: apiKeyInput.value.trim() } : {}),
  };
}

/** Render daftar sesi dengan textContent agar judul tersimpan tidak menjadi HTML aktif. */
function renderSessions(
  sessions: NonNullable<CoreMessage["sessions"]>,
  activeId: string,
): void {
  sessionsEl.replaceChildren();
  for (const session of sessions) {
    const button = document.createElement("button");
    button.className = "session-item";
    button.textContent = `${session.title} · ${session.message_count ?? 0}`;
    button.setAttribute("aria-current", session.id === activeId ? "true" : "false");
    button.addEventListener("click", () => {
      void invoke("core_send", { msg: { type: "resume_session", session_id: session.id } });
    });
    sessionsEl.appendChild(button);
  }
  if (!sessions.length) {
    const empty = document.createElement("p");
    empty.className = "empty";
    empty.textContent = "Belum ada riwayat sesi.";
    sessionsEl.appendChild(empty);
  }
}

newSessionBtn.addEventListener("click", () => {
  void invoke("core_send", { msg: { type: "new_session", title: "" } });
});

/** Tampilkan saran perintah saat input diawali '/'. */
function updateSlashHints(): void {
  const value = inputEl.value.trim().toLowerCase();
  slashEl.replaceChildren();
  if (!value.startsWith("/") || value.includes(" ")) return;
  for (const cmd of SLASH_COMMANDS) {
    if (!cmd.startsWith(value)) continue;
    const button = document.createElement("button");
    button.type = "button";
    button.className = "slash-hint";
    button.textContent = cmd;
    button.addEventListener("click", () => {
      inputEl.value = `${cmd} `;
      inputEl.focus();
      updateSlashHints();
    });
    slashEl.appendChild(button);
  }
}

inputEl.addEventListener("input", updateSlashHints);

formEl.addEventListener("submit", (e) => {
  e.preventDefault();
  const text = inputEl.value.trim();
  if (!text || activeRunId) return;
  inputEl.value = "";
  slashEl.replaceChildren();
  void invoke("core_send", { msg: { type: "chat", text } });
  // Bubble user digambar dari event `user_message` yang di-broadcast Core.
});

stopBtn.addEventListener("click", () => {
  void invoke("core_send", { msg: { type: "cancel", run_id: activeRunId } });
});

settingsBtn.addEventListener("click", () => {
  if (currentSettings) applySettings(currentSettings);
  settingsDialog.showModal();
});

settingsCloseBtn.addEventListener("click", () => settingsDialog.close());

presetInput.addEventListener("change", () => {
  const preset = currentSettings?.presets[presetInput.value];
  if (preset?.base_url) baseUrlInput.value = preset.base_url;
});

settingsTestBtn.addEventListener("click", () => {
  settingsStatus.textContent = "Menguji koneksi...";
  const payload = settingsPayload();
  void invoke("core_send", { msg: { ...payload, type: "test_connection" } });
});

settingsForm.addEventListener("submit", (event) => {
  event.preventDefault();
  const payload = settingsPayload();
  void invoke("core_send", { msg: payload });
  settingsStatus.textContent = "Menyimpan pengaturan...";
});

modelSelect.addEventListener("change", () => {
  if (!modelSelect.value) return;
  void invoke("core_send", { msg: { type: "set_model", model: modelSelect.value } });
});

async function boot(): Promise<void> {
  await listen<CoreMessage>("core://message", (event) => handleMessage(event.payload));
  await invoke("core_connect");
}

void boot();
