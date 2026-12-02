/* app.js - ULTRON HUD controller: real APIs, Web Audio analyser, SpeechRecognition, Kokoro TTS */

const latestReply = document.getElementById("latest-reply");
const chatForm = document.getElementById("chat-form");
const chatInput = document.getElementById("chat-input");
const micBtn = document.getElementById("mic-btn");
const voiceToggle = document.getElementById("voice-toggle");
const coreStateLabel = document.getElementById("core-state-label");
const statusDot = document.getElementById("status-dot");
const waveCanvas = document.getElementById("waveform");
const waveCtx = waveCanvas.getContext("2d");

const drawer = document.getElementById("context-drawer");
const hudCenter = document.getElementById("hud-center");
const drawerTitle = document.getElementById("drawer-title");
const drawerBody = document.getElementById("drawer-body");
const stopBtn = document.getElementById("stop-btn");
const speakReplyBtn = document.getElementById("speak-reply-btn");
const activeSkillChip = document.getElementById("active-skill-chip");
const activeSkillName = document.getElementById("active-skill-name");
const micModeSelect = document.getElementById("mic-mode-select");

let localTtsReady = false;
let localSttReady = false;
let firstRunWizardShown = false;
let cachedStatus = null;
let audioCtx = null;
let activeAnalyser = null;
let analyserFrequencyData = null;
let analyserTimeData = null;
let activeSource = null;
let activeUtterance = null;
let activeChatController = null;
let activeSkillId = null;
let micStream = null;
let micAudioSource = null;
let micAnalyser = null;
let nativeMicLevel = 0;
let alwaysOnActive = false;
let micPollTimer = null;
let lastSttSeq = 0;
let uiMode = "idle"; // "idle" | "listening" | "thinking" | "speaking"

function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function setPinnedSkill(id, name) {
  activeSkillId = id || null;
  if (activeSkillId) {
    activeSkillName.textContent = name || activeSkillId;
    activeSkillChip.classList.remove("hidden");
  } else {
    activeSkillName.textContent = "";
    activeSkillChip.classList.add("hidden");
  }
}

document.getElementById("clear-skill-btn").addEventListener("click", () => {
  setPinnedSkill(null, "");
});

async function api(path, options = {}) {
  return fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
}

function setMode(mode) {
  uiMode = mode;
  const labels = {
    idle: "STANDBY",
    listening: "LISTENING",
    thinking: "PROCESSING",
    speaking: "TRANSMITTING",
  };
  coreStateLabel.textContent = labels[mode] || "STANDBY";
  if (hudCenter) {
    hudCenter.classList.remove("idle", "listening", "thinking", "speaking");
    hudCenter.classList.add(mode || "idle");
  }
  if (stopBtn) {
    stopBtn.classList.toggle("hidden", mode !== "thinking" && mode !== "speaking");
  }
}

function getAudioContext() {
  if (!audioCtx) {
    const Ctx = window.AudioContext || window.webkitAudioContext;
    audioCtx = new Ctx();
  }
  if (audioCtx.state === "suspended") {
    const resume = audioCtx.resume();
    if (resume && typeof resume.catch === "function") resume.catch(() => {});
  }
  return audioCtx;
}

function configureAnalyser(analyser) {
  analyser.fftSize = 256;
  analyser.minDecibels = -90;
  analyser.maxDecibels = -24;
  analyser.smoothingTimeConstant = 0.68;
  return analyser;
}

function setActiveAnalyser(analyser) {
  activeAnalyser = analyser;
  analyserFrequencyData = analyser ? new Uint8Array(analyser.frequencyBinCount) : null;
  analyserTimeData = analyser ? new Uint8Array(analyser.fftSize) : null;
}

function releaseMicStream() {
  if (micAudioSource) {
    try { micAudioSource.disconnect(); } catch (_) {}
    micAudioSource = null;
  }
  if (micStream) {
    micStream.getTracks().forEach((track) => track.stop());
    micStream = null;
  }
  if (activeAnalyser === micAnalyser) {
    setActiveAnalyser(null);
  }
  micAnalyser = null;
}

function stopActiveAudio() {
  if (activeSource) {
    try { activeSource.stop(); } catch (_) {}
    activeSource = null;
  }
  if (activeUtterance && "speechSynthesis" in window) {
    activeUtterance = null;
    window.speechSynthesis.cancel();
  }
  releaseMicStream();
  setActiveAnalyser(null);
}

// --- Live Audio-Reactive Waveform + Frequency-Split 3D Core Loop ---
function renderAudioLoop() {
  requestAnimationFrame(renderAudioLoop);
  const w = waveCanvas.width;
  const h = waveCanvas.height;
  waveCtx.clearRect(0, 0, w, h);

  let bands = { level: 0, low: 0, mid: 0, high: 0 };
  const bars = 40;
  const barW = w / bars;
  const gate = 0.035; // Keep room noise from driving the core.

  if (activeAnalyser && analyserFrequencyData && analyserTimeData) {
    activeAnalyser.getByteFrequencyData(analyserFrequencyData);
    activeAnalyser.getByteTimeDomainData(analyserTimeData);

    let sumAll = 0;
    let sumLow = 0, cntLow = 0;
    let sumMid = 0, cntMid = 0;
    let sumHigh = 0, cntHigh = 0;

    for (let i = 0; i < bars; i++) {
      const start = Math.floor((i * analyserFrequencyData.length) / bars);
      const end = Math.max(start + 1, Math.floor(((i + 1) * analyserFrequencyData.length) / bars));
      let bucket = 0;
      for (let j = start; j < end; j++) bucket += analyserFrequencyData[j] / 255;
      const val = bucket / (end - start);
      sumAll += val;
      if (i < 8) { sumLow += val; cntLow++; }
      else if (i < 22) { sumMid += val; cntMid++; }
      else { sumHigh += val; cntHigh++; }

      const barH = Math.max(2, val * (h - 6));
      waveCtx.fillStyle = uiMode === "speaking" ? "#ff1e38" : "#ff8c1a";
      waveCtx.fillRect(i * barW + 1, (h - barH) / 2, barW - 2, barH);
    }

    let rmsSum = 0;
    for (const sample of analyserTimeData) {
      const centered = (sample - 128) / 128;
      rmsSum += centered * centered;
    }
    const rms = Math.sqrt(rmsSum / analyserTimeData.length);
    const norm = (v) => (v < gate ? 0 : Math.min(1, (v - gate) * 2.2));
    bands = {
      level: Math.max(norm(sumAll / bars), Math.min(1, Math.max(0, (rms - 0.012) * 7))),
      low: norm(sumLow / Math.max(1, cntLow)),
      mid: norm(sumMid / Math.max(1, cntMid)),
      high: norm(sumHigh / Math.max(1, cntHigh)),
    };
  } else {
    const t = Date.now() * 0.004;
    const liveLevel = uiMode === "listening" ? nativeMicLevel : 0;
    for (let i = 0; i < bars; i++) {
      const idleWave = uiMode === "listening" && liveLevel > 0.01
        ? 0.08 + liveLevel * (0.45 + 0.55 * Math.abs(Math.sin(t * 2.5 + i * 0.45)))
        : uiMode === "thinking"
          ? 0.18 + Math.abs(Math.sin(t * 3.5 + i * 0.5)) * 0.22
          : 0.04;
      const barH = Math.max(2, idleWave * (h - 8));
      waveCtx.fillStyle = uiMode === "listening" ? "rgba(255, 140, 26, 0.72)" : "rgba(255, 30, 56, 0.35)";
      waveCtx.fillRect(i * barW + 1, (h - barH) / 2, barW - 2, barH);
    }
    if (uiMode === "listening" && liveLevel > 0.01) {
      bands = {
        level: liveLevel,
        low: liveLevel * 0.9,
        mid: liveLevel * 0.75,
        high: liveLevel * 0.6,
      };
    }
  }

  if (window.UltronCore) {
    window.UltronCore.setState(uiMode, bands);
  }
}

// --- Kokoro TTS with Web Audio Analyser ---
async function speak(text) {
  if (!voiceToggle.checked || !text) return;
  stopActiveAudio();

  if (localTtsReady) {
    try {
      const res = await api("/api/tts", {
        method: "POST",
        body: JSON.stringify({ text }),
      });
      if (res.status === 200) {
        const ctx = getAudioContext();
        const arrayBuf = await res.arrayBuffer();
        const audioBuf = await ctx.decodeAudioData(arrayBuf);

        const source = ctx.createBufferSource();
        source.buffer = audioBuf;
        const analyser = configureAnalyser(ctx.createAnalyser());

        source.connect(analyser);
        analyser.connect(ctx.destination);

        activeSource = source;
        setActiveAnalyser(analyser);
        setMode("speaking");

        source.onended = () => {
          if (activeSource === source) {
            activeSource = null;
            setActiveAnalyser(null);
            setMode("idle");
            if (alwaysOnActive) {
              setTimeout(() => { if (alwaysOnActive && uiMode === "idle") startNativeListening(); }, 250);
            }
          }
        };
        source.start(0);
        return;
      }
    } catch (_) {
      // Fallback to browser speech
    }
  }

  if ("speechSynthesis" in window) {
    window.speechSynthesis.cancel();
    const utter = new SpeechSynthesisUtterance(text);
    activeUtterance = utter;
    setMode("speaking");
    utter.onend = () => {
      if (activeUtterance === utter) {
        activeUtterance = null;
        setMode("idle");
        if (alwaysOnActive) {
          setTimeout(() => { if (alwaysOnActive && uiMode === "idle") startNativeListening(); }, 250);
        }
      }
    };
    utter.onerror = utter.onend;
    window.speechSynthesis.speak(utter);
  }
}

// --- Chat Command ---
let fullLatestReply = "Systems online. Awaiting your command.";

speakReplyBtn.addEventListener("click", () => {
  if (fullLatestReply) speak(fullLatestReply);
});

stopBtn.addEventListener("click", () => {
  if (activeChatController) {
    activeChatController.abort();
    activeChatController = null;
  }
  stopActiveAudio();
  setMode("idle");
});

document.getElementById("copy-reply-btn").addEventListener("click", async () => {
  await navigator.clipboard.writeText(fullLatestReply);
  const btn = document.getElementById("copy-reply-btn");
  btn.textContent = "COPIED";
  setTimeout(() => { btn.textContent = "COPY"; }, 1200);
});

chatForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  const text = chatInput.value.trim();
  if (!text) return;

  if (voiceToggle.checked) {
    try { getAudioContext(); } catch (_) {}
  }

  if (activeChatController) {
    activeChatController.abort();
  }
  activeChatController = new AbortController();

  chatInput.value = "";
  latestReply.textContent = "Processing...";
  setMode("thinking");
  try {
    const res = await api("/api/chat/stream", {
      method: "POST",
      signal: activeChatController.signal,
      body: JSON.stringify({ message: text, skill_id: activeSkillId }),
    });
    if (!res.ok) throw new Error("The assistant service did not respond.");

    let skillsUsed = [];
    let actionsTaken = [];
    try {
      skillsUsed = JSON.parse(res.headers.get("X-Ultron-Skills") || "[]");
    } catch (_) {}
    try {
      actionsTaken = JSON.parse(res.headers.get("X-Ultron-Actions") || "[]");
    } catch (_) {}

    let reply = "";
    if (res.body && res.body.getReader) {
      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let hasStarted = false;
      while (true) {
        const { value, done } = await reader.read();
        reply += decoder.decode(value || new Uint8Array(), { stream: !done });
        if (reply && !hasStarted) {
          coreStateLabel.textContent = "RESPONDING";
          hasStarted = true;
        }
        if (reply) latestReply.textContent = reply;
        if (done) break;
      }
    } else {
      reply = await res.text();
      latestReply.textContent = reply;
    }

    activeChatController = null;
    reply = reply.trim();
    fullLatestReply = reply;
    latestReply.textContent = reply;

    if (actionsTaken.includes("tasks")) loadTasks();
    if (actionsTaken.includes("facts")) loadFacts();

    if (skillsUsed.length || reply.length > 180) {
      drawer.classList.remove("hidden");
      drawerTitle.textContent = skillsUsed.length
        ? `DRAFT // ${skillsUsed.join(" + ").toUpperCase()}`
        : "ULTRON RESPONSE";
      drawerBody.innerHTML = `
        <pre style="white-space:pre-wrap;font-family:inherit;line-height:1.5">${escapeHtml(reply)}</pre>
        <button id="drawer-copy-btn" class="btn-hud" style="align-self:flex-start">COPY DRAFT</button>
      `;
      document.getElementById("drawer-copy-btn").onclick = async () => {
        await navigator.clipboard.writeText(reply);
        document.getElementById("drawer-copy-btn").textContent = "COPIED";
      };
    }

    if (voiceToggle.checked) {
      speak(reply);
    } else {
      setMode("idle");
      if (alwaysOnActive) {
        setTimeout(() => { if (alwaysOnActive && uiMode === "idle") startNativeListening(); }, 250);
      }
    }
  } catch (err) {
    activeChatController = null;
    if (err && err.name === "AbortError") {
      latestReply.textContent = "Transmission aborted.";
      setMode("idle");
      return;
    }
    const message = "ULTRON could not complete the request. Check the connection and try again.";
    fullLatestReply = message;
    latestReply.textContent = message;
    setMode("idle");
  }
});

// --- 3-Mode Local Mic Input (Auto-Silence, Push-to-Talk, Always-On) ---
function clearMicPoll() {
  if (micPollTimer) {
    clearInterval(micPollTimer);
    micPollTimer = null;
  }
}

function resetMicButton() {
  nativeMicLevel = 0;
  micBtn.classList.remove("listening");
  micBtn.textContent = alwaysOnActive ? "ON" : "MIC";
}

async function stopNativeListening(submitText = true) {
  clearMicPoll();
  resetMicButton();
  try {
    const res = await api("/api/stt/stop", { method: "POST" });
    const data = await res.json();
    if (data.seq) lastSttSeq = data.seq;
    const text = (data.text || "").trim();
    if (submitText && text) {
      chatInput.value = text;
      chatForm.requestSubmit();
      return;
    }
  } catch (_) {}
  if (uiMode === "listening") setMode("idle");
  if (alwaysOnActive && submitText) {
    setTimeout(() => { if (alwaysOnActive && uiMode === "idle") startNativeListening(); }, 350);
  }
}

async function startNativeListening() {
  const mode = micModeSelect ? micModeSelect.value : "auto";
  stopActiveAudio();
  clearMicPoll();
  try {
    const statusRes = await api("/api/stt/status");
    if (statusRes.ok) {
      const s = await statusRes.json();
      lastSttSeq = s.seq || 0;
    }
  } catch (_) {}

  setMode("listening");
  micBtn.classList.add("listening");
  micBtn.textContent = mode === "ptt" ? "HOLD" : "LIVE";

  try {
    const startRes = await api("/api/stt/start", {
      method: "POST",
      body: JSON.stringify({ mode }),
    });
    const startData = await startRes.json();
    if (!startData.ok) {
      latestReply.textContent = startData.error || "Microphone unavailable.";
      alwaysOnActive = false;
      resetMicButton();
      setMode("idle");
      return;
    }
  } catch (_) {
    alwaysOnActive = false;
    resetMicButton();
    setMode("idle");
    return;
  }

  micPollTimer = setInterval(async () => {
    try {
      const res = await api("/api/stt/status");
      if (!res.ok) return;
      const st = await res.json();
      nativeMicLevel = st.level || 0;
      if (st.transcribing) {
        coreStateLabel.textContent = "TRANSCRIBING";
      }
      if (!st.recording && !st.transcribing) {
        clearMicPoll();
        resetMicButton();
        if (st.seq && st.seq !== lastSttSeq) {
          lastSttSeq = st.seq;
          const text = (st.text || "").trim();
          if (text) {
            chatInput.value = text;
            chatForm.requestSubmit();
            return;
          }
        }
        if (st.error) latestReply.textContent = st.error;
        if (uiMode === "listening") setMode("idle");
        if (alwaysOnActive) {
          setTimeout(() => { if (alwaysOnActive && uiMode === "idle") startNativeListening(); }, 350);
        }
      }
    } catch (_) {}
  }, 120);
}

micModeSelect.addEventListener("change", () => {
  const mode = micModeSelect.value;
  alwaysOnActive = false;
  if (uiMode === "listening") stopNativeListening(false);
  resetMicButton();
  api("/api/settings", { method: "POST", body: JSON.stringify({ MIC_MODE: mode }) }).catch(() => {});
});

micBtn.addEventListener("mousedown", () => {
  if (micModeSelect.value === "ptt") {
    startNativeListening();
  }
});

micBtn.addEventListener("mouseup", () => {
  if (micModeSelect.value === "ptt" && uiMode === "listening") {
    stopNativeListening(true);
  }
});

micBtn.addEventListener("click", () => {
  const mode = micModeSelect.value;
  if (mode === "ptt") return;
  if (mode === "always_on") {
    alwaysOnActive = !alwaysOnActive;
    if (alwaysOnActive) {
      startNativeListening();
    } else {
      stopNativeListening(false);
    }
    return;
  }
  if (uiMode === "listening") {
    stopNativeListening(true);
  } else {
    startNativeListening();
  }
});

document.addEventListener("keydown", (e) => {
  if (
    e.code === "Space" &&
    !e.repeat &&
    micModeSelect.value === "ptt" &&
    !["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement?.tagName || "")
  ) {
    e.preventDefault();
    startNativeListening();
  }
});

document.addEventListener("keyup", (e) => {
  if (e.code === "Space" && micModeSelect.value === "ptt" && uiMode === "listening") {
    e.preventDefault();
    stopNativeListening(true);
  }
});

// --- Tasks ---
async function loadTasks() {
  try {
    const res = await api("/api/tasks");
    if (!res.ok) return;
    const data = await res.json();
    const tasks = data.tasks || [];
    document.getElementById("task-count").textContent = tasks.filter((t) => t.status === "open").length;

    const list = document.getElementById("task-list");
    list.innerHTML = "";
    for (const t of tasks) {
      const li = document.createElement("li");
      if (t.status === "done") li.classList.add("done");

      const span = document.createElement("span");
      span.textContent = t.title;
      span.style.cursor = "pointer";
      span.onclick = async () => {
        await api(`/api/tasks/${t.id}/toggle`, { method: "POST" });
        loadTasks();
      };

      const del = document.createElement("button");
      del.textContent = "×";
      del.className = "btn-ghost";
      del.onclick = async () => {
        await api(`/api/tasks/${t.id}`, { method: "DELETE" });
        loadTasks();
      };

      li.append(span, del);
      list.appendChild(li);
    }
  } catch (_) {}
}

document.getElementById("task-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const input = document.getElementById("task-input");
  const title = input.value.trim();
  if (!title) return;
  input.value = "";
  await api("/api/tasks", { method: "POST", body: JSON.stringify({ title }) });
  loadTasks();
});

// --- Facts & Notes ---
async function loadFacts() {
  try {
    const res = await api("/api/facts");
    if (!res.ok) return;
    const data = await res.json();
    const list = document.getElementById("facts-list");
    list.innerHTML = "";
    const entries = Object.entries(data.facts || {});
    if (!entries.length) {
      list.innerHTML = `<li style="color:var(--muted)">No saved facts yet.</li>`;
      return;
    }
    for (const [k, v] of entries) {
      const li = document.createElement("li");
      const span = document.createElement("span");
      const strong = document.createElement("strong");
      strong.textContent = `${k}:`;
      span.append(strong, document.createTextNode(` ${v}`));

      const del = document.createElement("button");
      del.textContent = "×";
      del.className = "btn-ghost";
      del.title = "Delete fact";
      del.onclick = async () => {
        await api(`/api/facts/${encodeURIComponent(k)}`, { method: "DELETE" });
        loadFacts();
      };

      li.append(span, del);
      list.appendChild(li);
    }
  } catch (_) {}
}

document.getElementById("fact-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const key = document.getElementById("fact-key").value.trim();
  const value = document.getElementById("fact-val").value.trim();
  if (!key || !value) return;
  await api("/api/facts", { method: "POST", body: JSON.stringify({ key, value }) });
  document.getElementById("fact-key").value = "";
  document.getElementById("fact-val").value = "";
  loadFacts();
});

async function openNoteDrawer(noteId) {
  drawer.classList.remove("hidden");
  drawerTitle.textContent = "MEETING NOTE";
  drawerBody.innerHTML = `<div style="color:var(--muted)">Loading note...</div>`;
  try {
    const res = await api(`/api/notes/${noteId}`);
    if (!res.ok) {
      drawerBody.innerHTML = `<div style="color:var(--crimson)">Note not found.</div>`;
      return;
    }
    const note = await res.json();
    drawerTitle.textContent = `NOTE // ${(note.title || "Meeting Note").toUpperCase()}`;
    drawerBody.innerHTML = `
      <div style="font-size:0.75rem;color:var(--muted)">${escapeHtml(note.created_at || "")}</div>
      <pre style="white-space:pre-wrap;font-family:inherit;line-height:1.5">${escapeHtml(note.summary || "")}</pre>
      <div style="display:flex;gap:8px">
        <button id="note-speak-btn" class="btn-hud">SPEAK SUMMARY</button>
        <button id="note-del-btn" class="btn-hud">DELETE NOTE</button>
      </div>
    `;
    document.getElementById("note-speak-btn").onclick = () => speak(note.summary || "");
    document.getElementById("note-del-btn").onclick = async () => {
      await api(`/api/notes/${noteId}`, { method: "DELETE" });
      drawer.classList.add("hidden");
      loadNotes();
    };
  } catch (_) {
    drawerBody.innerHTML = `<div style="color:var(--crimson)">Could not load note.</div>`;
  }
}

async function loadNotes() {
  try {
    const res = await api("/api/notes");
    if (!res.ok) return;
    const data = await res.json();
    const list = document.getElementById("notes-list");
    list.innerHTML = "";
    const notes = data.notes || [];
    if (!notes.length) {
      list.innerHTML = `<li style="color:var(--muted)">No meeting notes yet.</li>`;
      return;
    }
    for (const n of notes) {
      const li = document.createElement("li");
      li.className = "clickable";

      const span = document.createElement("span");
      const strong = document.createElement("strong");
      strong.textContent = n.title;
      span.append(strong, document.createTextNode(` — ${(n.summary || "").slice(0, 70)}...`));
      span.onclick = () => openNoteDrawer(n.id);

      const del = document.createElement("button");
      del.textContent = "×";
      del.className = "btn-ghost";
      del.title = "Delete note";
      del.onclick = async (e) => {
        e.stopPropagation();
        await api(`/api/notes/${n.id}`, { method: "DELETE" });
        loadNotes();
      };

      li.append(span, del);
      list.appendChild(li);
    }
  } catch (_) {}
}

// --- Status & Calendar ---
async function loadStatus() {
  try {
    const res = await api("/api/status");
    if (!res.ok) return;
    const data = await res.json();
    cachedStatus = data;
    localTtsReady = Boolean(data.piper_tts_ready);
    localSttReady = Boolean(data.stt_ready);
    if (data.mic_mode && micModeSelect) {
      micModeSelect.value = data.mic_mode;
    }

    const ready = Boolean(data.llm_ready ?? data.gemini_ready);
    statusDot.classList.toggle("ok", ready);

    const pGem = document.getElementById("pill-gemini");
    const provLabel = (data.llm_provider || "gemini").toUpperCase();
    pGem.textContent = `AI: ${ready ? provLabel : "NO KEY"}`;
    pGem.classList.toggle("online", ready);

    if (!ready && !firstRunWizardShown) {
      firstRunWizardShown = true;
      openPanel("setup");
    }

    const pTts = document.getElementById("pill-tts");
    pTts.textContent = `VOICE: ${localTtsReady ? "KOKORO" : "BROWSER"}`;
    pTts.classList.toggle("online", localTtsReady);

    const pYt = document.getElementById("pill-yt");
    pYt.textContent = `YT: ${data.youtube?.configured ? "ON" : "OFF"}`;
    pYt.classList.toggle("online", Boolean(data.youtube?.configured));

    const pIg = document.getElementById("pill-ig");
    if (pIg) {
      const igOn = Boolean(data.social?.configured && !data.social?.error);
      pIg.textContent = `IG: ${igOn ? "ON" : "OFF"}`;
      pIg.classList.toggle("online", igOn);
    }

    const pCal = document.getElementById("pill-cal");
    pCal.textContent = `CAL: ${data.calendar?.configured ? "ON" : "OFF"}`;
    pCal.classList.toggle("online", Boolean(data.calendar?.configured));

    const calList = document.getElementById("calendar-list");
    calList.innerHTML = "";
    if (data.calendar?.configured && Array.isArray(data.calendar.events)) {
      if (!data.calendar.events.length) {
        calList.innerHTML = `<li style="color:var(--muted)">No upcoming events.</li>`;
      } else {
        for (const ev of data.calendar.events) {
          const li = document.createElement("li");
          const sum = document.createElement("span");
          sum.textContent = ev.summary || "(No title)";
          const dt = document.createElement("span");
          dt.style.color = "var(--amber)";
          dt.style.fontSize = "0.75rem";
          dt.textContent = (ev.start || "").slice(0, 16);
          li.append(sum, dt);
          calList.appendChild(li);
        }
      }
    } else {
      const li = document.createElement("li");
      li.style.color = "var(--muted)";
      li.textContent = data.calendar?.message || "Calendar not configured.";
      calList.appendChild(li);
    }

    const qInfo = data.queue || {};
    const qBtn = document.getElementById("btn-queue-nav");
    if (qBtn) {
      const pCount = qInfo.pending_count || 0;
      const dCount = qInfo.due_count || 0;
      qBtn.textContent = dCount > 0 ? `UPLOAD QUEUE (${dCount} DUE)` : (pCount > 0 ? `UPLOAD QUEUE (${pCount})` : "UPLOAD QUEUE");
    }
    const dueItems = qInfo.due_items || [];
    for (const item of dueItems) {
      const key = `ultron_due_${item.id}`;
      if (!sessionStorage.getItem(key)) {
        sessionStorage.setItem(key, "1");
        appendMessage("ultron", `Upload reminder: "${item.title}" (${item.format_type}) is ready in Upload Queue for your approval.`);
        speak(`Heads up. Your post ${item.title} is ready in the upload queue.`);
        break;
      }
    }
  } catch (_) {}
}

document.getElementById("refresh-status-btn").addEventListener("click", loadStatus);

// --- Contextual Drawer ---
document.getElementById("drawer-close").addEventListener("click", () => {
  drawer.classList.add("hidden");
});

document.getElementById("pill-gemini").style.cursor = "pointer";
document.getElementById("pill-gemini").addEventListener("click", () => openPanel("setup"));

async function openPanel(kind) {
  drawer.classList.remove("hidden");

  if (kind === "setup") {
    drawerTitle.textContent = "PLUG & PLAY QUICK SETUP";
    drawerBody.innerHTML = `<div style="color:var(--muted)">Checking local AI &amp; providers...</div>`;
    try {
      const [setRes, ollamaRes] = await Promise.all([
        api("/api/settings"),
        api("/api/ollama/detect").catch(() => null),
      ]);
      const s = await setRes.json();
      const ollama = ollamaRes && ollamaRes.ok ? await ollamaRes.json() : { available: false, models: [] };
      const providers = s.providers || {};

      const guides = {
        gemini: { url: "https://aistudio.google.com/apikey", hint: "Sign in with Google → Create API Key → Paste below (Free tier available)." },
        nvidia: { url: "https://build.nvidia.com", hint: "Sign in to NVIDIA → Pick a Nemotron model → Get API Key (Free credits)." },
        groq: { url: "https://console.groq.com/keys", hint: "Sign in to Groq → Create API Key → Paste below (Fast free tier)." },
        openrouter: { url: "https://openrouter.ai/keys", hint: "Sign in to OpenRouter → Create Key → Works with :free models." },
        ollama: { url: "https://ollama.com/download", hint: "Install & run Ollama locally — 100% free, no API key required." },
        openai: { url: "https://platform.openai.com/api-keys", hint: "Sign in to OpenAI → Create new secret key (Paid)." },
        anthropic: { url: "https://console.anthropic.com/settings/keys", hint: "Sign in to Anthropic → Create Key (Paid)." },
        custom: { url: "", hint: "Enter any OpenAI-compatible Base URL, optional key, and model ID." },
      };

      const defaultProv = ollama.available ? "ollama" : (s.LLM_PROVIDER || "gemini");
      const defaultPreset = providers[defaultProv] || {};
      const showUrlInitially = defaultProv === "custom" || defaultProv === "ollama";

      drawerBody.innerHTML = `
        ${ollama.available ? `
          <div style="padding:10px;border:1px solid var(--amber);background:rgba(255,140,26,0.1);display:flex;justify-content:space-between;align-items:center;gap:8px">
            <div>
              <strong style="color:var(--amber)">Local Ollama Detected</strong>
              <div style="font-size:0.78rem;color:var(--steel)">Ready to run free locally with no API key (${escapeHtml((ollama.models || []).slice(0, 3).join(", ") || "ollama")}).</div>
            </div>
            <button type="button" id="wiz-use-ollama" class="btn-hud">USE OLLAMA</button>
          </div>
        ` : ""}
        <form id="wiz-form" style="display:flex;flex-direction:column;gap:8px">
          <label style="font-size:0.78rem;color:var(--muted)">1. Choose AI Provider</label>
          <select id="wiz-provider">
            ${Object.entries(providers).map(([id, info]) =>
              `<option value="${escapeHtml(id)}" ${id === defaultProv ? "selected" : ""}>${escapeHtml(info.label || id)}</option>`
            ).join("")}
          </select>
          <div id="wiz-guide" style="font-size:0.78rem;color:var(--steel);padding:8px;border:1px solid var(--border);background:rgba(5,6,9,0.5)"></div>

          <div id="wiz-key-wrap" style="display:flex;flex-direction:column;gap:6px">
            <label style="font-size:0.78rem;color:var(--muted)">2. API Key (hidden &amp; encrypted locally; optional for Ollama/LM Studio)</label>
            <input type="password" id="wiz-key" autocomplete="new-password" placeholder="Paste your API key here..." />
          </div>

          <label style="font-size:0.78rem;color:var(--muted)">3. Choose Model (recommended presets pre-loaded)</label>
          <div style="display:flex;gap:8px">
            <select id="wiz-model-select" style="flex:1"></select>
            <button type="button" id="wiz-load-models" class="btn-hud">LOAD ALL</button>
          </div>
          <input type="text" id="wiz-model-custom" class="hidden" placeholder="Enter custom model ID (e.g. local-model)" />

          <div id="wiz-url-wrap" class="${showUrlInitially ? "" : "hidden"}" style="display:flex;flex-direction:column;gap:4px">
            <label style="font-size:0.78rem;color:var(--muted)">Server Base URL</label>
            <input type="text" id="wiz-url" value="${escapeHtml(s.LLM_BASE_URL || defaultPreset.base_url || "")}" placeholder="http://localhost:1234/v1" />
          </div>
          <button type="button" id="wiz-toggle-url" class="btn-ghost" style="align-self:flex-start">${showUrlInitially ? "Hide Base URL" : "Advanced: Edit Base URL"}</button>

          <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:4px">
            <button type="submit" class="btn-hud">TEST &amp; SAVE</button>
            <button type="button" id="wiz-test-mic" class="btn-hud">TEST MIC (1S)</button>
            <button type="button" id="wiz-adv-settings" class="btn-ghost">FULL SETTINGS</button>
          </div>
        </form>
        <div id="wiz-msg" style="color:var(--amber);font-size:0.82rem"></div>
      `;

      const wizProv = document.getElementById("wiz-provider");
      const wizGuide = document.getElementById("wiz-guide");
      const wizUrlWrap = document.getElementById("wiz-url-wrap");
      const wizToggleUrl = document.getElementById("wiz-toggle-url");
      const wizUrl = document.getElementById("wiz-url");
      const wizModelSelect = document.getElementById("wiz-model-select");
      const wizModelCustom = document.getElementById("wiz-model-custom");
      const wizMsg = document.getElementById("wiz-msg");

      function populateWizModels(provId, liveModels = null) {
        const preset = providers[provId] || {};
        const rec = liveModels && liveModels.length
          ? liveModels
          : (provId === "ollama" && ollama.models?.length ? ollama.models : (preset.recommended_models || []));
        wizModelSelect.replaceChildren();
        for (const item of rec) {
          const id = typeof item === "string" ? item : item.id;
          const label = typeof item === "string" ? item : (item.label && item.label !== item.id ? `${item.label} (${item.id})` : item.id);
          const opt = document.createElement("option");
          opt.value = id;
          opt.textContent = label;
          wizModelSelect.append(opt);
        }
        const customOpt = document.createElement("option");
        customOpt.value = "__custom__";
        customOpt.textContent = "Other (type custom model ID)...";
        wizModelSelect.append(customOpt);

        const preferred = (provId === s.LLM_PROVIDER && s.LLM_MODEL) ? s.LLM_MODEL : (preset.default_model || "");
        if (preferred && [...wizModelSelect.options].some((o) => o.value === preferred)) {
          wizModelSelect.value = preferred;
          wizModelCustom.classList.add("hidden");
        } else if (rec.length) {
          wizModelSelect.selectedIndex = 0;
          wizModelCustom.classList.add("hidden");
        } else {
          wizModelSelect.value = "__custom__";
          wizModelCustom.classList.remove("hidden");
        }
      }

      function updateGuide() {
        const id = wizProv.value;
        const g = guides[id] || guides.custom;
        const linkHtml = g.url
          ? ` <a href="${escapeHtml(g.url)}" target="_blank" rel="noopener noreferrer" style="color:var(--amber);text-decoration:underline">Get API Key →</a>`
          : "";
        wizGuide.innerHTML = `${escapeHtml(g.hint)}${linkHtml}`;
      }

      updateGuide();
      populateWizModels(defaultProv);

      wizToggleUrl.onclick = () => {
        const hidden = wizUrlWrap.classList.toggle("hidden");
        wizToggleUrl.textContent = hidden ? "Advanced: Edit Base URL" : "Hide Base URL";
      };

      wizModelSelect.onchange = () => {
        wizModelCustom.classList.toggle("hidden", wizModelSelect.value !== "__custom__");
      };

      wizProv.onchange = () => {
        const id = wizProv.value;
        const preset = providers[id] || {};
        wizUrl.value = preset.base_url || "";
        const showUrl = id === "custom" || id === "ollama";
        wizUrlWrap.classList.toggle("hidden", !showUrl);
        wizToggleUrl.textContent = showUrl ? "Hide Base URL" : "Advanced: Edit Base URL";
        populateWizModels(id);
        updateGuide();
      };

      document.getElementById("wiz-load-models").onclick = async () => {
        const prov = wizProv.value;
        const key = document.getElementById("wiz-key").value.trim();
        const baseUrl = wizUrl.value.trim();
        if (key) {
          await api("/api/settings", {
            method: "POST",
            body: JSON.stringify({
              LLM_PROVIDER: prov,
              LLM_API_KEY: key,
              LLM_BASE_URL: baseUrl,
              GEMINI_API_KEY: prov === "gemini" ? key : "",
            }),
          });
          document.getElementById("wiz-key").value = "";
        }
        wizMsg.textContent = "Fetching live models...";
        const q = new URLSearchParams({ provider: prov, base_url: baseUrl });
        const mRes = await api(`/api/llm/models?${q.toString()}`);
        const mData = await mRes.json();
        if (mData.models && mData.models.length) {
          populateWizModels(prov, mData.models);
          wizMsg.textContent = `Loaded ${mData.models.length} models.`;
        } else {
          wizMsg.textContent = mData.error || "Using recommended models.";
        }
      };

      if (ollama.available) {
        document.getElementById("wiz-use-ollama").onclick = async () => {
          wizProv.value = "ollama";
          wizUrl.value = providers.ollama?.base_url || "http://localhost:11434/v1";
          populateWizModels("ollama");
          updateGuide();
          document.getElementById("wiz-form").requestSubmit();
        };
      }

      document.getElementById("wiz-adv-settings").onclick = () => openPanel("settings");

      document.getElementById("wiz-test-mic").onclick = async () => {
        wizMsg.textContent = "Listening for 1 second... speak now.";
        const mRes = await api("/api/stt/test", { method: "POST" });
        const mData = await mRes.json();
        wizMsg.textContent = mData.message || (mData.ok ? "Microphone working!" : "No audio detected.");
      };

      document.getElementById("wiz-form").onsubmit = async (e) => {
        e.preventDefault();
        const prov = wizProv.value;
        const key = document.getElementById("wiz-key").value.trim();
        const baseUrl = wizUrl.value.trim();
        const model = (wizModelSelect.value === "__custom__" ? wizModelCustom.value : wizModelSelect.value).trim();
        wizMsg.textContent = "Testing connection...";
        const testRes = await api("/api/llm/test", {
          method: "POST",
          body: JSON.stringify({ provider: prov, base_url: baseUrl, api_key: key, model }),
        });
        const testData = await testRes.json();
        if (!testData.ok) {
          wizMsg.textContent = testData.error || "Connection failed.";
          return;
        }
        await api("/api/settings", {
          method: "POST",
          body: JSON.stringify({
            LLM_PROVIDER: prov,
            LLM_API_KEY: key,
            LLM_BASE_URL: baseUrl,
            LLM_MODEL: model,
            GEMINI_API_KEY: prov === "gemini" ? key : "",
            GEMINI_MODEL: prov === "gemini" ? model : "",
          }),
        });
        document.getElementById("wiz-key").value = "";
        wizMsg.textContent = `${testData.message} Saved!`;
        loadStatus();
      };
    } catch (_) {
      drawerBody.innerHTML = `<div style="color:var(--crimson)">Could not load setup wizard.</div>`;
    }
  }

  if (kind === "stocks") {
    drawerTitle.textContent = "PRE-MARKET STOCK BRIEF";
    drawerBody.innerHTML = `<div style="color:var(--muted)">Fetching live market telemetry...</div>`;
    try {
      const res = await api("/api/stocks");
      const data = await res.json();
      const items = data.brief?.items || [];
      drawerBody.innerHTML = `
        <div>${items.map((i) => i.error
          ? `<div>${escapeHtml(i.symbol)}: unavailable</div>`
          : `<div style="display:flex;justify-content:space-between;padding:6px 0;border-bottom:1px solid rgba(255,30,56,0.12)">
              <strong>${escapeHtml(i.symbol)}</strong>
              <span>${escapeHtml(i.price)} <span style="color:${i.change >= 0 ? '#34d399' : '#ff1e38'}">(${i.change >= 0 ? '+' : ''}${escapeHtml(i.change_pct)}%)</span></span>
            </div>`
        ).join("")}</div>
        <button id="speak-stocks-btn" class="btn-hud" style="align-self:flex-start">SPEAK BRIEF</button>
      `;
      document.getElementById("speak-stocks-btn").onclick = () => speak(data.summary);
    } catch (_) {
      drawerBody.innerHTML = `<div style="color:var(--crimson)">Failed to load market telemetry.</div>`;
    }
  }

  if (kind === "meetings") {
    drawerTitle.textContent = "MEETING SUMMARIZER";
    drawerBody.innerHTML = `
      <form id="drawer-meeting-form" style="display:flex;flex-direction:column;gap:8px">
        <input type="text" id="dm-title" placeholder="Meeting title" />
        <textarea id="dm-text" rows="5" placeholder="Paste meeting transcript..."></textarea>
        <button type="submit" class="btn-hud" style="align-self:flex-start">SUMMARIZE &amp; SAVE</button>
      </form>
      <div id="dm-result" style="color:var(--amber)"></div>
    `;
    document.getElementById("drawer-meeting-form").onsubmit = async (e) => {
      e.preventDefault();
      const title = document.getElementById("dm-title").value.trim();
      const transcript = document.getElementById("dm-text").value.trim();
      if (!transcript) return;
      document.getElementById("dm-result").textContent = "Summarizing...";
      const res = await api("/api/meetings/summarize", {
        method: "POST",
        body: JSON.stringify({ title, transcript }),
      });
      const out = await res.json();
      document.getElementById("dm-result").textContent = out.summary || out.error || "Saved.";
      loadNotes();
    };
  }

  if (kind === "youtube") {
    drawerTitle.textContent = "YOUTUBE GROWTH & MONETIZATION HUB";
    const yt = cachedStatus?.youtube || {};
    if (!yt.configured) {
      drawerBody.innerHTML = `<div style="color:var(--muted)">${escapeHtml(yt.message || "YouTube API not configured.")}</div>`;
      return;
    }
    if (yt.error) {
      drawerBody.innerHTML = `<div style="color:var(--crimson)">${escapeHtml(yt.error)}</div>`;
      return;
    }

    const subs = Number(yt.subscribers || 0);
    const subGoal = Number(yt.sub_goal || 1000);
    const subPct = Math.min(100, Number(yt.sub_pct || 0));
    const watchHours = Number(yt.watch_hours || 0);
    const watchGoal = Number(yt.watch_goal || 4000);
    const watchPct = Math.min(100, Number(yt.watch_pct || 0));
    const whAuth = Boolean(yt.watch_hours_authorized);
    const videos = yt.recent_videos || [];

    drawerBody.innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
        <div>
          <strong style="color:var(--amber);font-size:1rem">${escapeHtml(yt.title || "Channel")}</strong>
          <div style="font-size:0.78rem;color:var(--muted)">Views: ${escapeHtml(yt.views || 0)} | Videos: ${escapeHtml(yt.videos || 0)}</div>
        </div>
        <a href="https://studio.youtube.com" target="_blank" rel="noopener noreferrer" class="btn-hud" style="text-decoration:none">OPEN YT STUDIO →</a>
      </div>

      <div style="padding:8px;border:1px solid var(--border);background:rgba(5,6,9,0.55);display:flex;flex-direction:column;gap:8px">
        <div>
          <div style="display:flex;justify-content:space-between;font-size:0.78rem;margin-bottom:4px">
            <span>MONETIZATION GOAL (YPP SUBS)</span>
            <strong style="color:var(--amber)">${escapeHtml(subs)} / ${escapeHtml(subGoal)} (${escapeHtml(subPct)}%)</strong>
          </div>
          <div style="height:6px;background:rgba(255,30,56,0.16);overflow:hidden">
            <div style="height:100%;width:${subPct}%;background:var(--amber)"></div>
          </div>
        </div>
        <div>
          <div style="display:flex;justify-content:space-between;font-size:0.78rem;margin-bottom:4px">
            <span>MONETIZATION GOAL (365D WATCH HOURS)</span>
            ${whAuth
              ? `<strong style="color:var(--cyan)">${escapeHtml(watchHours)} / ${escapeHtml(watchGoal)} hrs (${escapeHtml(watchPct)}%)</strong>`
              : `<button type="button" id="yt-wh-auth-btn" class="btn-hud" style="padding:2px 8px;font-size:0.72rem">AUTHORIZE WATCH HOURS &amp; UPLOAD</button>`}
          </div>
          <div style="height:6px;background:rgba(255,30,56,0.16);overflow:hidden">
            <div style="height:100%;width:${watchPct}%;background:var(--cyan)"></div>
          </div>
        </div>
      </div>

      <div style="display:flex;gap:8px;flex-wrap:wrap">
        <button type="button" id="yt-audit-btn" class="btn-hud">AUDIT MY CHANNEL</button>
        <button type="button" id="yt-ideas-btn" class="btn-hud">5 VIRAL IDEAS</button>
      </div>

      <form id="yt-pack-form" style="display:flex;gap:8px">
        <input type="text" id="yt-topic-in" placeholder="Video topic for full faceless upload pack..." />
        <button type="submit" class="btn-hud">BUILD UPLOAD PACK</button>
      </form>

      <div id="yt-coach-out" style="display:none;flex-direction:column;gap:8px;padding:10px;border:1px solid var(--border);background:rgba(5,6,9,0.65)">
        <div style="display:flex;justify-content:space-between;align-items:center">
          <strong style="color:var(--amber);font-size:0.78rem">GROWTH COACH OUTPUT</strong>
          <button type="button" id="yt-copy-btn" class="btn-ghost">COPY</button>
        </div>
        <pre id="yt-coach-text" style="white-space:pre-wrap;font-family:inherit;line-height:1.5"></pre>
      </div>

      <div style="font-size:0.75rem;color:var(--muted);letter-spacing:0.08em">RECENT UPLOADS</div>
      <div style="display:flex;flex-direction:column;gap:4px">
        ${videos.length ? videos.map((v) => `
          <div style="display:flex;justify-content:space-between;gap:8px;padding:6px 8px;border-left:2px solid var(--crimson);background:rgba(5,6,9,0.5);font-size:0.8rem">
            <span style="min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${escapeHtml(v.title)}</span>
            <span style="color:var(--amber);white-space:nowrap">${escapeHtml(v.views)} views · ${escapeHtml(v.likes)} likes</span>
          </div>
        `).join("") : `<div style="color:var(--muted)">No recent videos found.</div>`}
      </div>
    `;

    const whBtn = document.getElementById("yt-wh-auth-btn");
    if (whBtn) {
      whBtn.onclick = async () => {
        const res = await api("/api/queue/youtube/authorize", { method: "POST" });
        const d = await res.json();
        alert(d.ok ? (d.message || "Authorized!") : (d.error || "Authorization failed."));
        await loadStatus();
        openPanel("youtube");
      };
    }

    const outBox = document.getElementById("yt-coach-out");
    const outText = document.getElementById("yt-coach-text");
    async function runCoach(action, topic = "") {
      outBox.style.display = "flex";
      outText.textContent = "Analyzing channel data...";
      try {
        const res = await api("/api/youtube/coach", {
          method: "POST",
          body: JSON.stringify({ action, topic }),
        });
        const data = await res.json();
        outText.textContent = data.ok ? data.result : (data.error || "Could not generate growth output.");
      } catch (_) {
        outText.textContent = "Failed to reach YouTube Growth Coach.";
      }
    }

    document.getElementById("yt-audit-btn").onclick = () => runCoach("audit");
    document.getElementById("yt-ideas-btn").onclick = () => runCoach("ideas");
    document.getElementById("yt-pack-form").onsubmit = (e) => {
      e.preventDefault();
      const topic = document.getElementById("yt-topic-in").value.trim();
      if (!topic) return;
      runCoach("package", topic);
    };
    document.getElementById("yt-copy-btn").onclick = async () => {
      await navigator.clipboard.writeText(outText.textContent || "");
      const b = document.getElementById("yt-copy-btn");
      b.textContent = "COPIED";
      setTimeout(() => { b.textContent = "COPY"; }, 1200);
    };
  }

  if (kind === "social") {
    drawerTitle.textContent = "SOCIAL GROWTH HUB (IG · THREADS · FB)";
    drawerBody.innerHTML = `<div style="color:var(--muted)">Loading social telemetry...</div>`;
    let ig = { configured: false };
    try {
      const sRes = await api("/api/social/stats");
      if (sRes.ok) ig = await sRes.json();
    } catch (_) {}

    const platformUrls = {
      instagram: { label: "OPEN INSTAGRAM →", url: "https://www.instagram.com/" },
      threads: { label: "OPEN THREADS →", url: "https://www.threads.net/" },
      facebook: { label: "OPEN FB STUDIO →", url: "https://business.facebook.com/" },
    };

    const igSummary = ig.configured && !ig.error
      ? `<div style="padding:8px;border:1px solid var(--border);background:rgba(5,6,9,0.55);font-size:0.82rem">
           <strong style="color:var(--amber)">@${escapeHtml(ig.username || "instagram")}</strong>
           · Followers: <strong>${escapeHtml(ig.followers || 0)}</strong> · Posts: ${escapeHtml(ig.media_count || 0)}
         </div>`
      : `<div style="font-size:0.76rem;color:var(--muted)">${escapeHtml(ig.error || ig.message || "Works zero-setup below, or add optional Meta Token in Settings.")}</div>`;

    drawerBody.innerHTML = `
      ${igSummary}
      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
        <div style="display:flex;gap:6px">
          <button type="button" class="btn-hud soc-tab" data-plat="instagram" style="border-color:var(--amber);color:var(--amber)">INSTAGRAM</button>
          <button type="button" class="btn-hud soc-tab" data-plat="threads">THREADS</button>
          <button type="button" class="btn-hud soc-tab" data-plat="facebook">FACEBOOK</button>
        </div>
        <a id="soc-open-link" href="https://www.instagram.com/" target="_blank" rel="noopener noreferrer" class="btn-hud">OPEN INSTAGRAM →</a>
      </div>

      <form id="soc-form" style="display:flex;flex-direction:column;gap:8px">
        <input type="text" id="soc-topic" placeholder="Topic / Reel / Post idea..." />
        <textarea id="soc-notes" rows="3" placeholder="Optional: paste recent post stats, insights, or context for audit..."></textarea>
        <div style="display:flex;gap:8px;flex-wrap:wrap">
          <button type="submit" class="btn-hud">BUILD COPY-PASTE PACK</button>
          <button type="button" id="soc-ideas-btn" class="btn-hud">5 VIRAL IDEAS</button>
          <button type="button" id="soc-audit-btn" class="btn-hud">AUDIT POSTS</button>
        </div>
      </form>

      <div id="soc-out-box" style="display:none;flex-direction:column;gap:8px;padding:10px;border:1px solid var(--border);background:rgba(5,6,9,0.65)">
        <div style="display:flex;justify-content:space-between;align-items:center">
          <strong style="color:var(--amber);font-size:0.78rem">COPY-PASTE PACK</strong>
          <button type="button" id="soc-copy-btn" class="btn-ghost">COPY</button>
        </div>
        <pre id="soc-out-text" style="white-space:pre-wrap;font-family:inherit;line-height:1.5"></pre>
      </div>
    `;

    let activePlat = "instagram";
    const openLink = document.getElementById("soc-open-link");
    const outBox = document.getElementById("soc-out-box");
    const outText = document.getElementById("soc-out-text");

    drawerBody.querySelectorAll(".soc-tab").forEach((btn) => {
      btn.onclick = () => {
        activePlat = btn.dataset.plat;
        drawerBody.querySelectorAll(".soc-tab").forEach((b) => {
          const isSel = b.dataset.plat === activePlat;
          b.style.borderColor = isSel ? "var(--amber)" : "";
          b.style.color = isSel ? "var(--amber)" : "";
        });
        const info = platformUrls[activePlat] || platformUrls.instagram;
        openLink.href = info.url;
        openLink.textContent = info.label;
      };
    });

    async function runSocialCoach(action) {
      outBox.style.display = "flex";
      outText.textContent = `Generating ${activePlat.toUpperCase()} ${action}...`;
      try {
        const res = await api("/api/social/coach", {
          method: "POST",
          body: JSON.stringify({
            platform: activePlat,
            action,
            topic: document.getElementById("soc-topic").value.trim(),
            notes: document.getElementById("soc-notes").value.trim(),
          }),
        });
        const data = await res.json();
        outText.textContent = data.ok ? data.result : (data.error || "Could not generate social pack.");
      } catch (_) {
        outText.textContent = "Failed to reach Social Growth Coach.";
      }
    }

    document.getElementById("soc-form").onsubmit = (e) => {
      e.preventDefault();
      runSocialCoach("pack");
    };
    document.getElementById("soc-ideas-btn").onclick = () => runSocialCoach("ideas");
    document.getElementById("soc-audit-btn").onclick = () => runSocialCoach("audit");
    document.getElementById("soc-copy-btn").onclick = async () => {
      await navigator.clipboard.writeText(outText.textContent || "");
      const b = document.getElementById("soc-copy-btn");
      b.textContent = "COPIED";
      setTimeout(() => { b.textContent = "COPY"; }, 1200);
    };
  }

  if (kind === "queue") {
    drawerTitle.textContent = "UPLOAD APPROVAL QUEUE & STATS COACH";
    drawerBody.innerHTML = `<div style="color:var(--muted)">Loading upload queue...</div>`;
    try {
      const qRes = await api("/api/queue");
      const q = await qRes.json();
      const items = q.items || [];

      const renderItemsHtml = items.length ? items.map((it) => {
        const files = it.media_paths || [];
        const mp4File = files.find((f) => f.toLowerCase().endsWith(".mp4"));
        const imgFiles = files.filter((f) => /\.(png|jpg|jpeg)$/i.test(f));
        const baseName = (p) => p.split(/[\\/]/).pop();

        let mediaPreview = "";
        if (mp4File) {
          mediaPreview = `<video controls style="max-height:220px;width:100%;border-radius:6px;background:#000" src="/api/queue/media/${encodeURIComponent(baseName(mp4File))}"></video>`;
        } else if (imgFiles.length) {
          mediaPreview = `<div style="display:flex;gap:6px;overflow-x:auto">${imgFiles.map((f) => `<img src="/api/queue/media/${encodeURIComponent(baseName(f))}" style="height:140px;border:1px solid var(--border)" />`).join("")}</div>`;
        }

        return `
          <div style="border:1px solid var(--border);padding:12px;background:rgba(10,12,18,0.65);display:flex;flex-direction:column;gap:8px">
            <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
              <strong style="color:var(--cyan)">[${(it.format_type || "post").toUpperCase()}] ${escapeHtml(it.title || "Untitled")}</strong>
              <span class="status-pill">${escapeHtml(it.status || "pending_approval")}</span>
            </div>
            ${mediaPreview}
            <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;font-size:0.78rem;color:var(--muted)">
              <span>Schedule (ADHD alert):</span>
              <input type="datetime-local" id="sched-${it.id}" value="${escapeHtml(it.scheduled_for || "")}" style="max-width:210px" />
              <button class="btn-hud q-save-sched" data-id="${it.id}">SAVE TIME</button>
            </div>
            <div style="display:flex;gap:6px;flex-wrap:wrap">
              ${mp4File ? `
                <select id="yt-priv-${it.id}" style="max-width:110px">
                  <option value="private">YT: Private</option>
                  <option value="unlisted">YT: Unlisted</option>
                  <option value="public">YT: Public</option>
                </select>
                <button class="btn-hud q-yt-up" data-id="${it.id}">APPROVE &amp; UPLOAD YOUTUBE</button>
              ` : ""}
              <button class="btn-hud q-meta" data-id="${it.id}" data-plat="instagram">APPROVE &amp; COPY IG / META</button>
              <button class="btn-hud q-meta" data-id="${it.id}" data-plat="threads">APPROVE &amp; COPY THREADS</button>
              <button class="btn-hud q-posted" data-id="${it.id}">MARK POSTED</button>
              <button class="btn-hud q-del" data-id="${it.id}">DELETE</button>
            </div>
            <div id="q-msg-${it.id}" style="font-size:0.78rem;color:var(--amber)"></div>
          </div>`;
      }).join("") : `<div style="color:var(--muted)">Queue is empty. Create a video or carousel in ClipPulse and click "Send to ULTRON Approval Queue".</div>`;

      drawerBody.innerHTML = `
        <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;justify-content:space-between;border:1px solid var(--border);padding:10px">
          <div style="font-size:0.82rem;color:var(--muted)">YouTube Upload OAuth: <strong style="color:${q.youtube_authorized ? "var(--cyan)" : "var(--amber)"}">${q.youtube_authorized ? "AUTHORIZED" : "NOT AUTHORIZED"}</strong></div>
          <div style="display:flex;gap:6px;flex-wrap:wrap">
            <button id="q-yt-auth-btn" class="btn-hud">AUTHORIZE YOUTUBE UPLOAD</button>
            <button id="q-stats-coach-btn" class="btn-hud">STATS COACH: NEXT BEST IDEA</button>
          </div>
        </div>
        <div id="q-stats-box" style="display:none;border:1px solid var(--border);padding:10px;background:rgba(5,6,9,0.65)">
          <pre id="q-stats-text" style="white-space:pre-wrap;font-family:inherit;line-height:1.5;margin:0"></pre>
        </div>
        <div id="q-list" style="display:flex;flex-direction:column;gap:10px">${renderItemsHtml}</div>
      `;

      document.getElementById("q-yt-auth-btn").onclick = async () => {
        const res = await api("/api/queue/youtube/authorize", { method: "POST" });
        const d = await res.json();
        alert(d.ok ? (d.message || "Authorized!") : (d.error || "Authorization failed."));
        openPanel("queue");
      };

      document.getElementById("q-stats-coach-btn").onclick = async () => {
        const box = document.getElementById("q-stats-box");
        const txt = document.getElementById("q-stats-text");
        box.style.display = "block";
        txt.textContent = "Analyzing YouTube + Instagram stats and queue history...";
        const res = await api("/api/queue/stats-coach", { method: "POST" });
        const d = await res.json();
        txt.textContent = d.ok ? d.result : (d.error || "Could not analyze stats.");
      };

      drawerBody.querySelectorAll(".q-save-sched").forEach((b) => {
        b.onclick = async () => {
          const id = b.dataset.id;
          const val = document.getElementById(`sched-${id}`).value;
          await api(`/api/queue/${id}/schedule`, { method: "POST", body: JSON.stringify({ scheduled_for: val }) });
          document.getElementById(`q-msg-${id}`).textContent = "Schedule updated.";
          loadStatus();
        };
      });

      drawerBody.querySelectorAll(".q-yt-up").forEach((b) => {
        b.onclick = async () => {
          const id = b.dataset.id;
          const msg = document.getElementById(`q-msg-${id}`);
          const priv = document.getElementById(`yt-priv-${id}`).value;
          msg.textContent = "Uploading video to YouTube...";
          b.disabled = true;
          try {
            const res = await api(`/api/queue/${id}/approve-youtube`, { method: "POST", body: JSON.stringify({ privacy: priv }) });
            const d = await res.json();
            msg.innerHTML = d.ok
              ? `Uploaded! <a href="${d.studio_url}" target="_blank" style="color:var(--cyan)">Open in YT Studio</a>`
              : `Error: ${escapeHtml(d.error || "Upload failed")}`;
            loadStatus();
          } finally {
            b.disabled = false;
          }
        };
      });

      drawerBody.querySelectorAll(".q-meta").forEach((b) => {
        b.onclick = async () => {
          const id = b.dataset.id;
          const plat = b.dataset.plat;
          const msg = document.getElementById(`q-msg-${id}`);
          const res = await api(`/api/queue/${id}/meta-assist`, { method: "POST", body: JSON.stringify({ platform: plat }) });
          const d = await res.json();
          if (d.ok) {
            await navigator.clipboard.writeText(d.copy_text || "").catch(() => {});
            msg.innerHTML = `Caption copied + folder opened! <a href="${d.portal_url}" target="_blank" style="color:var(--cyan)">Open ${plat.toUpperCase()} Composer</a>`;
            window.open(d.portal_url, "_blank", "noopener,noreferrer");
            loadStatus();
          } else {
            msg.textContent = d.error || "Failed";
          }
        };
      });

      drawerBody.querySelectorAll(".q-posted").forEach((b) => {
        b.onclick = async () => {
          await api(`/api/queue/${b.dataset.id}/schedule`, { method: "POST", body: JSON.stringify({ status: "posted" }) });
          loadStatus();
          openPanel("queue");
        };
      });

      drawerBody.querySelectorAll(".q-del").forEach((b) => {
        b.onclick = async () => {
          await api(`/api/queue/${b.dataset.id}`, { method: "DELETE" });
          loadStatus();
          openPanel("queue");
        };
      });
    } catch (_) {
      drawerBody.innerHTML = `<div style="color:var(--amber)">Failed to load upload queue.</div>`;
    }
  }

  if (kind === "history") {
    drawerTitle.textContent = "CONVERSATION LOG";
    drawerBody.innerHTML = `
      <div style="display:flex;gap:8px;align-items:center">
        <input type="text" id="hist-search" placeholder="Search saved chat history..." />
        <button id="hist-export-btn" class="btn-hud">EXPORT</button>
        <button id="clear-hist-btn" class="btn-hud">CLEAR</button>
      </div>
      <div id="hist-list" style="display:flex;flex-direction:column;gap:8px"></div>
    `;
    const histList = document.getElementById("hist-list");
    const histSearch = document.getElementById("hist-search");
    let loadedMsgs = [];

    async function renderHistory(q = "") {
      try {
        const query = new URLSearchParams({ limit: "150" });
        if (q.trim()) query.set("q", q.trim());
        const res = await api(`/api/history?${query.toString()}`);
        const data = await res.json();
        loadedMsgs = data.messages || [];
        if (!loadedMsgs.length) {
          histList.innerHTML = `<div style="color:var(--muted)">No matching messages found.</div>`;
          return;
        }
        histList.innerHTML = loadedMsgs.map((m, idx) => `
          <div style="padding:8px;border:1px solid rgba(255,30,56,0.16);background:rgba(5,6,9,0.55)">
            <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:4px">
              <strong style="color:${m.role === 'user' ? 'var(--amber)' : 'var(--crimson)'}">${escapeHtml((m.role || "").toUpperCase())}</strong>
              <div style="display:flex;gap:6px;align-items:center">
                <span style="font-size:0.7rem;color:var(--muted)">${escapeHtml(m.created_at || "")}</span>
                <button type="button" class="btn-ghost hist-copy-btn" data-idx="${idx}">COPY</button>
                ${m.role === "assistant" ? `<button type="button" class="btn-ghost hist-speak-btn" data-idx="${idx}">SPEAK</button>` : ""}
              </div>
            </div>
            <div style="white-space:pre-wrap;overflow-wrap:anywhere;line-height:1.45">${escapeHtml(m.content)}</div>
          </div>
        `).join("");

        histList.querySelectorAll(".hist-copy-btn").forEach((btn) => {
          btn.onclick = async () => {
            const msg = loadedMsgs[Number(btn.dataset.idx)];
            if (!msg) return;
            await navigator.clipboard.writeText(msg.content || "");
            btn.textContent = "COPIED";
            setTimeout(() => { btn.textContent = "COPY"; }, 1000);
          };
        });
        histList.querySelectorAll(".hist-speak-btn").forEach((btn) => {
          btn.onclick = () => {
            const msg = loadedMsgs[Number(btn.dataset.idx)];
            if (!msg) return;
            fullLatestReply = msg.content || "";
            latestReply.textContent = fullLatestReply;
            speak(fullLatestReply);
          };
        });
      } catch (_) {
        histList.innerHTML = `<div style="color:var(--crimson)">Failed to load conversation history.</div>`;
      }
    }

    histSearch.oninput = () => renderHistory(histSearch.value);
    document.getElementById("hist-export-btn").onclick = () => {
      if (!loadedMsgs.length) return;
      const text = loadedMsgs.map((m) => `[${m.created_at || ""}] ${(m.role || "").toUpperCase()}:\n${m.content}`).join("\n\n---\n\n");
      const blob = new Blob([text], { type: "text/plain;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "ultron-chat-history.txt";
      a.click();
      URL.revokeObjectURL(url);
    };
    document.getElementById("clear-hist-btn").onclick = async () => {
      await api("/api/history", { method: "DELETE" });
      renderHistory("");
    };
    renderHistory("");
  }

  if (kind === "skills") {
    drawerTitle.textContent = "CREATOR & CUSTOM SKILLS";
    const res = await api("/api/skills");
    const data = await res.json();
    const skills = data.skills || [];
    drawerBody.innerHTML = `
      <div style="display:flex;flex-direction:column;gap:6px">
        ${skills.map((s) => `
          <div style="padding:8px;border:1px solid var(--border);background:rgba(5,6,9,0.6)">
            <div style="display:flex;justify-content:space-between;align-items:center;gap:8px">
              <strong style="color:var(--amber)">${escapeHtml(s.name)}</strong>
              <div style="display:flex;gap:6px;align-items:center">
                <button type="button" class="btn-ghost skill-use-btn" data-id="${escapeHtml(s.id)}" data-name="${escapeHtml(s.name)}">USE</button>
                <button type="button" class="btn-ghost skill-edit-btn" data-id="${escapeHtml(s.id)}">EDIT</button>
                <button type="button" class="btn-ghost skill-del-btn" data-id="${escapeHtml(s.id)}">DEL</button>
              </div>
            </div>
            <div style="font-size:0.8rem;color:var(--steel)">${escapeHtml(s.description)}</div>
            <div style="font-size:0.72rem;color:var(--muted);margin-top:2px">Triggers: ${escapeHtml((s.triggers || []).join(", "))}</div>
          </div>
        `).join("")}
      </div>
      <div style="border-top:1px solid var(--border);padding-top:10px;margin-top:6px">
        <strong id="skill-form-title" style="color:var(--amber);font-size:0.8rem">TEACH NEW SKILL (.MD)</strong>
        <form id="new-skill-form" style="display:flex;flex-direction:column;gap:6px;margin-top:6px">
          <input type="hidden" id="sk-id" value="" />
          <input type="text" id="sk-name" placeholder="Skill Name (e.g. X Threads)" required />
          <input type="text" id="sk-triggers" placeholder="Triggers (comma-separated, e.g. tweet, thread, x)" />
          <input type="text" id="sk-desc" placeholder="Short description" />
          <textarea id="sk-body" rows="3" placeholder="Skill instructions / rules..." required></textarea>
          <button type="submit" class="btn-hud" style="align-self:flex-start">SAVE SKILL</button>
        </form>
      </div>
    `;
    drawerBody.querySelectorAll(".skill-use-btn").forEach((btn) => {
      btn.onclick = () => {
        setPinnedSkill(btn.dataset.id, btn.dataset.name);
        drawer.classList.add("hidden");
        chatInput.focus();
      };
    });
    drawerBody.querySelectorAll(".skill-edit-btn").forEach((btn) => {
      btn.onclick = async () => {
        const skRes = await api(`/api/skills/${encodeURIComponent(btn.dataset.id)}`);
        if (!skRes.ok) return;
        const sk = await skRes.json();
        document.getElementById("skill-form-title").textContent = `EDIT SKILL (${sk.id}.md)`;
        document.getElementById("sk-id").value = sk.id;
        document.getElementById("sk-name").value = sk.name || "";
        document.getElementById("sk-triggers").value = (sk.triggers || []).join(", ");
        document.getElementById("sk-desc").value = sk.description || "";
        document.getElementById("sk-body").value = sk.body || "";
      };
    });
    drawerBody.querySelectorAll(".skill-del-btn").forEach((btn) => {
      btn.onclick = async () => {
        if (activeSkillId === btn.dataset.id) setPinnedSkill(null, "");
        await api(`/api/skills/${encodeURIComponent(btn.dataset.id)}`, { method: "DELETE" });
        openPanel("skills");
      };
    });
    document.getElementById("new-skill-form").onsubmit = async (e) => {
      e.preventDefault();
      const name = document.getElementById("sk-name").value.trim();
      const id = document.getElementById("sk-id").value.trim() || name;
      await api("/api/skills", {
        method: "POST",
        body: JSON.stringify({
          id,
          name,
          triggers: document.getElementById("sk-triggers").value.trim(),
          description: document.getElementById("sk-desc").value.trim(),
          body: document.getElementById("sk-body").value.trim(),
        }),
      });
      openPanel("skills");
    };
  }

  if (kind === "settings") {
    drawerTitle.textContent = "SYSTEM SETTINGS";
    const res = await api("/api/settings");
    const s = await res.json();
    const providers = s.providers || {};
    const activeProvider = s.LLM_PROVIDER || "gemini";
    const activeModel = s.LLM_MODEL || s.GEMINI_MODEL || "";
    const hasKey = Boolean(s.has_llm_key ?? s.has_gemini_key);

    drawerBody.innerHTML = `
      <form id="settings-form" style="display:flex;flex-direction:column;gap:8px">
        <label style="font-size:0.78rem;color:var(--muted)">AI Provider (BYO Key &amp; Model)</label>
        <select id="set-provider">
          ${Object.entries(providers).map(([id, info]) =>
            `<option value="${escapeHtml(id)}" ${id === activeProvider ? "selected" : ""}>${escapeHtml(info.label || id)}</option>`
          ).join("")}
        </select>

        <label style="font-size:0.78rem;color:var(--muted)">API Base URL (auto-filled for presets)</label>
        <input type="text" id="set-base-url" value="${escapeHtml(s.LLM_BASE_URL || "")}" placeholder="https://integrate.api.nvidia.com/v1" />

        <div style="display:flex;justify-content:space-between;align-items:center">
          <label id="llm-key-label" style="font-size:0.78rem;color:var(--muted)">Provider API Key (${hasKey ? "Configured" : "Not Set / Optional for Ollama"})</label>
          <button type="button" id="clear-llm-btn" class="btn-ghost">CLEAR</button>
        </div>
        <input type="password" id="set-llm-key" autocomplete="new-password" placeholder="Paste API key (leave blank to keep)" />

        <label style="font-size:0.78rem;color:var(--muted)">Model (pick from list or type any model ID)</label>
        <div style="display:flex;gap:8px">
          <select id="set-model" style="flex:1"></select>
          <button type="button" id="load-models" class="btn-hud">LOAD MODELS</button>
        </div>
        <input type="text" id="set-model-custom" value="${escapeHtml(activeModel)}" placeholder="Or enter exact model ID (e.g. nvidia/llama-3.3-nemotron-super-49b-v1.5)" />

        <div style="display:flex;justify-content:space-between;align-items:center">
          <label id="yt-key-label" style="font-size:0.78rem;color:var(--muted)">YouTube API Key (${s.has_youtube_key ? "Configured" : "Not Set"})</label>
          <button type="button" id="clear-yt-btn" class="btn-ghost">CLEAR</button>
        </div>
        <input type="password" id="set-yt-key" autocomplete="new-password" placeholder="Paste YouTube API key (leave blank to keep)" />
        <label style="font-size:0.78rem;color:var(--muted)">YouTube Channel ID</label>
        <input type="text" id="set-yt-ch" value="${escapeHtml(s.YOUTUBE_CHANNEL_ID || "")}" placeholder="UC..." />
        <div style="display:flex;justify-content:space-between;align-items:center">
          <label id="meta-token-label" style="font-size:0.78rem;color:var(--muted)">Meta / IG Graph Token (${s.has_meta_token ? "Configured" : "Optional"})</label>
          <button type="button" id="clear-meta-btn" class="btn-ghost">CLEAR</button>
        </div>
        <input type="password" id="set-meta-token" autocomplete="new-password" placeholder="Paste Meta Graph access token (optional)" />
        <label style="font-size:0.78rem;color:var(--muted)">Instagram User ID (optional)</label>
        <input type="text" id="set-ig-id" value="${escapeHtml(s.IG_USER_ID || "")}" placeholder="1784..." />
        <label style="font-size:0.78rem;color:var(--muted)">Google Calendar OAuth JSON file (optional)</label>
        <div style="display:flex;gap:8px">
          <input type="text" id="set-calendar-path" style="flex:1" value="${escapeHtml(s.GOOGLE_CLIENT_SECRET_PATH || "")}" placeholder="Full path to your Google OAuth client JSON" />
          <button type="button" id="auth-calendar-btn" class="btn-hud">AUTHORIZE</button>
        </div>
        <div style="display:flex;gap:8px">
          <div style="flex:1;display:flex;flex-direction:column;gap:4px">
            <label style="font-size:0.78rem;color:var(--muted)">Kokoro Voice (bm_george, am_onyx, bm_daniel)</label>
            <input type="text" id="set-voice" value="${escapeHtml(s.KOKORO_VOICE || "bm_george")}" />
          </div>
          <div style="width:110px;display:flex;flex-direction:column;gap:4px">
            <label style="font-size:0.78rem;color:var(--muted)">Speed</label>
            <input type="number" id="set-speed" min="0.5" max="2.0" step="0.05" value="${escapeHtml(s.KOKORO_SPEED || "0.95")}" />
          </div>
        </div>
        <label style="font-size:0.78rem;color:var(--muted)">Stock Symbols</label>
        <input type="text" id="set-stocks" value="${escapeHtml(s.STOCK_SYMBOLS || "")}" />
        <button type="submit" class="btn-hud" style="align-self:flex-start">SAVE SETTINGS</button>
      </form>
      <div id="set-msg" style="color:var(--amber);font-size:0.82rem"></div>
    `;

    const providerSelect = document.getElementById("set-provider");
    const baseUrlInput = document.getElementById("set-base-url");
    const modelSelect = document.getElementById("set-model");
    const modelCustom = document.getElementById("set-model-custom");

    function populateDefaultModel(provId, preferredModel) {
      const preset = providers[provId] || {};
      const rec = preset.recommended_models || [];
      const defaultId = preferredModel || preset.default_model || rec[0] || "";
      modelSelect.replaceChildren();
      const list = [...new Set([...(defaultId ? [defaultId] : []), ...rec])];
      for (const m of list) {
        const opt = document.createElement("option");
        opt.value = m;
        opt.textContent = m;
        modelSelect.append(opt);
      }
      if (defaultId) modelSelect.value = defaultId;
      modelCustom.value = defaultId;
    }

    populateDefaultModel(activeProvider, activeModel);

    providerSelect.onchange = () => {
      const provId = providerSelect.value;
      const preset = providers[provId] || {};
      baseUrlInput.value = preset.base_url || "";
      populateDefaultModel(provId, preset.default_model || "");
    };

    modelSelect.onchange = () => {
      modelCustom.value = modelSelect.value;
    };

    document.getElementById("clear-llm-btn").onclick = async () => {
      await api("/api/settings", {
        method: "POST",
        body: JSON.stringify({ clear_llm_key: true, LLM_PROVIDER: providerSelect.value }),
      });
      s.has_llm_key = false;
      document.getElementById("llm-key-label").textContent = "Provider API Key (Not Set / Optional for Ollama)";
      document.getElementById("set-msg").textContent = "Provider API key cleared.";
      loadStatus();
    };
    document.getElementById("clear-yt-btn").onclick = async () => {
      await api("/api/settings", { method: "POST", body: JSON.stringify({ clear_youtube_key: true }) });
      s.has_youtube_key = false;
      document.getElementById("yt-key-label").textContent = "YouTube API Key (Not Set)";
      document.getElementById("set-msg").textContent = "YouTube API key cleared.";
      loadStatus();
    };
    document.getElementById("clear-meta-btn").onclick = async () => {
      await api("/api/settings", { method: "POST", body: JSON.stringify({ clear_meta_token: true }) });
      s.has_meta_token = false;
      document.getElementById("meta-token-label").textContent = "Meta / IG Graph Token (Optional)";
      document.getElementById("set-msg").textContent = "Meta token cleared.";
    };
    document.getElementById("auth-calendar-btn").onclick = async () => {
      const msg = document.getElementById("set-msg");
      const calPath = document.getElementById("set-calendar-path").value.trim();
      await api("/api/settings", {
        method: "POST",
        body: JSON.stringify({ GOOGLE_CLIENT_SECRET_PATH: calPath }),
      });
      msg.textContent = "Opening browser for Google Calendar OAuth...";
      const authRes = await api("/api/calendar/auth", { method: "POST" });
      const authData = await authRes.json();
      msg.textContent = authData.ok ? authData.message : (authData.error || "Calendar authorization failed.");
      loadStatus();
    };
    document.getElementById("load-models").onclick = async () => {
      const message = document.getElementById("set-msg");
      const provId = providerSelect.value;
      const baseUrl = baseUrlInput.value.trim();
      const enteredKey = document.getElementById("set-llm-key").value.trim();
      if (enteredKey || provId !== activeProvider || baseUrl !== (s.LLM_BASE_URL || "")) {
        const saveBody = { LLM_PROVIDER: provId, LLM_BASE_URL: baseUrl };
        if (enteredKey) {
          saveBody.LLM_API_KEY = enteredKey;
          if (provId === "gemini") saveBody.GEMINI_API_KEY = enteredKey;
        }
        const saved = await api("/api/settings", { method: "POST", body: JSON.stringify(saveBody) });
        if (!saved.ok) {
          message.textContent = "Could not save provider settings.";
          return;
        }
        if (enteredKey) {
          s.has_llm_key = true;
          document.getElementById("set-llm-key").value = "";
          document.getElementById("llm-key-label").textContent = "Provider API Key (Configured)";
          loadStatus();
        }
      }
      message.textContent = `Loading models from ${provId.toUpperCase()}…`;
      const query = new URLSearchParams({ provider: provId, base_url: baseUrl });
      const response = await api(`/api/llm/models?${query.toString()}`);
      const data = await response.json();
      const selected = modelCustom.value.trim() || modelSelect.value;
      modelSelect.replaceChildren();
      for (const model of data.models || []) {
        const option = document.createElement("option");
        option.value = model.id;
        option.textContent = model.label && model.label !== model.id ? `${model.label} (${model.id})` : model.id;
        modelSelect.append(option);
      }
      if (selected && ![...modelSelect.options].some((option) => option.value === selected)) {
        const option = document.createElement("option");
        option.value = selected;
        option.textContent = selected;
        modelSelect.append(option);
      }
      if (selected) modelSelect.value = selected;
      message.textContent = data.error || (data.models?.length ? `Loaded ${data.models.length} models.` : "No models returned. Enter a model ID below.");
    };
    document.getElementById("settings-form").onsubmit = async (e) => {
      e.preventDefault();
      const provId = providerSelect.value;
      const enteredKey = document.getElementById("set-llm-key").value.trim();
      const ytKeyWasEntered = Boolean(document.getElementById("set-yt-key").value.trim());
      const chosenModel = modelCustom.value.trim() || modelSelect.value;
      const payload = {
        LLM_PROVIDER: provId,
        LLM_API_KEY: enteredKey,
        LLM_BASE_URL: baseUrlInput.value.trim(),
        LLM_MODEL: chosenModel,
        GEMINI_API_KEY: provId === "gemini" ? enteredKey : "",
        GEMINI_MODEL: provId === "gemini" ? chosenModel : "",
        YOUTUBE_API_KEY: document.getElementById("set-yt-key").value.trim(),
        YOUTUBE_CHANNEL_ID: document.getElementById("set-yt-ch").value.trim(),
        META_ACCESS_TOKEN: document.getElementById("set-meta-token").value.trim(),
        IG_USER_ID: document.getElementById("set-ig-id").value.trim(),
        GOOGLE_CLIENT_SECRET_PATH: document.getElementById("set-calendar-path").value.trim(),
        KOKORO_VOICE: document.getElementById("set-voice").value.trim(),
        KOKORO_SPEED: document.getElementById("set-speed").value.trim(),
        STOCK_SYMBOLS: document.getElementById("set-stocks").value.trim(),
      };
      const response = await api("/api/settings", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      if (response.ok && enteredKey) {
        s.has_llm_key = true;
        document.getElementById("llm-key-label").textContent = "Provider API Key (Configured)";
      }
      if (response.ok && ytKeyWasEntered) {
        s.has_youtube_key = true;
        document.getElementById("yt-key-label").textContent = "YouTube API Key (Configured)";
      }
      document.getElementById("set-msg").textContent = response.ok
        ? "Settings saved."
        : "Could not save settings.";
      if (response.ok) {
        document.getElementById("set-llm-key").value = "";
        document.getElementById("set-yt-key").value = "";
        document.getElementById("set-meta-token").value = "";
      }
      loadStatus();
    };
  }
}

document.querySelectorAll(".btn-shortcut").forEach((btn) => {
  btn.addEventListener("click", () => openPanel(btn.dataset.panel));
});

// --- Clock ---
function updateClock() {
  const now = new Date();
  document.getElementById("hud-clock").textContent = now.toLocaleString("en-IN", {
    day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit", second: "2-digit",
  });
}
setInterval(updateClock, 1000);
updateClock();

// --- Boot ---
if (window.UltronCore) {
  window.UltronCore.init(document.getElementById("core-canvas"));
}
renderAudioLoop();
loadStatus();
loadTasks();
loadFacts();
loadNotes();

// Keep the local desktop service alive even if Edge hands the app window to an
// existing browser process. The launcher exits after these check-ins stop.
function keepDesktopServiceAlive() {
  fetch("/api/desktop/heartbeat", { method: "POST", cache: "no-store", keepalive: true }).catch(() => {});
}
keepDesktopServiceAlive();
setInterval(keepDesktopServiceAlive, 10000);
setInterval(loadStatus, 60000);
