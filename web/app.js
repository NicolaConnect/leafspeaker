// LeafSpeaker web UI — dependency-free ES module.

const $ = (sel, el = document) => el.querySelector(sel);
const $$ = (sel, el = document) => [...el.querySelectorAll(sel)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const icon = (id, cls = "") => `<svg class="${cls}" viewBox="0 0 24 24" aria-hidden="true"><use href="#i-${id}"/></svg>`;
const fmtTime = (ms) => { const s = Math.max(0, Math.floor((ms || 0) / 1000)); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; };
const fmtUptime = (sec) => {
  if (sec == null) return "—";
  const d = Math.floor(sec / 86400), h = Math.floor((sec % 86400) / 3600), m = Math.floor((sec % 3600) / 60);
  return d ? `${d}d ${h}h` : h ? `${h}h ${m}m` : `${m}m`;
};
const coverSrc = (url) => (url ? `/api/cover?u=${encodeURIComponent(url)}` : "");
const LEAF_HUE = 122;

const S = {
  info: null,
  status: null,
  settings: null,
  queue: null,
  playerOnline: false,
  pos: { base: 0, at: 0 },
  dragging: false,
  dragFrac: 0,
  cover: "",
  trackUri: "",
  wave: { amp: 0, phase: 0, last: 0 },
  volumeHold: 0,
};

/* ------------------------------------------------------------------ API */
class ApiError extends Error {
  constructor(message, status, data) { super(message); this.status = status; this.data = data; }
}

async function api(path, { method = "GET", body, retryAuth = true } = {}) {
  const opts = { method, credentials: "same-origin", headers: {} };
  if (body !== undefined) { opts.headers["Content-Type"] = "application/json"; opts.body = JSON.stringify(body); }
  const res = await fetch(path, opts);
  let data = null;
  try { data = await res.json(); } catch { /* empty body */ }
  if (res.status === 401 && retryAuth && data?.error === "auth_required") {
    if (await loginDialog()) return api(path, { method, body, retryAuth: false });
    throw new ApiError("Sign-in cancelled", 401, data);
  }
  if (!res.ok) throw new ApiError(data?.message || `Request failed (${res.status})`, res.status, data);
  return data;
}

const player = (action, body) => api(`/api/player/${action}`, { method: "POST", body }).catch((e) => toast(e.message));

/* ----------------------------------------------------------- snackbar */
let toastTimer;
function toast(msg, ms = 3200) {
  const el = $("#snackbar");
  el.textContent = msg;
  el.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove("show"), ms);
}

/* -------------------------------------------------------------- dialog */
function dialog(html, bind) {
  const dlg = $("#dialog");
  dlg.innerHTML = html;
  return new Promise((resolve) => {
    let settled = false;
    const done = (v) => { if (settled) return; settled = true; dlg.close(); resolve(v); };
    // close() fires its event asynchronously: when one dialog chains into the
    // next, the old event lands on the new handler. Only a real close counts.
    dlg.onclose = () => { if (!dlg.open) done(null); };
    dlg.onclick = (e) => {
      if (e.target === dlg) return done(null);
      const b = e.target.closest("[data-v]");
      if (b) done(b.dataset.v);
    };
    bind?.(dlg, done);
    dlg.showModal();
    $("input", dlg)?.focus();
  });
}

const confirmDialog = (title, text, okLabel = "Confirm", danger = false) =>
  dialog(`<h2>${esc(title)}</h2><p>${esc(text)}</p>
    <div class="btn-row"><button class="btn text" data-v="">Cancel</button>
    <button class="btn ${danger ? "danger" : "filled"}" data-v="ok">${esc(okLabel)}</button></div>`).then((v) => v === "ok");

function promptDialog({ title, text = "", label, value = "", type = "text", ok = "Save", placeholder = "" }) {
  return dialog(`<h2>${esc(title)}</h2>${text ? `<p>${esc(text)}</p>` : ""}
    <form method="dialog" class="field"><label for="dlg-in">${esc(label)}</label>
      <input id="dlg-in" class="input" type="${type}" value="${esc(value)}" placeholder="${esc(placeholder)}" autocomplete="off"></form>
    <div class="btn-row"><button class="btn text" data-v="">Cancel</button><button class="btn filled" id="dlg-ok">${esc(ok)}</button></div>`,
  (dlg, done) => {
    const submit = () => done($("#dlg-in", dlg).value);
    $("#dlg-ok", dlg).onclick = submit;
    $("form", dlg).onsubmit = (e) => { e.preventDefault(); submit(); };
  });
}

function loginDialog() {
  return dialog(`<h2>Sign in</h2><p>Enter the speaker password to change settings.</p>
    <form class="field"><label for="pw">Password</label><input id="pw" class="input" type="password" autocomplete="current-password"></form>
    <p class="muted" id="pw-err" style="color:var(--error);margin:0"></p>
    <div class="btn-row"><button class="btn text" data-v="">Cancel</button><button class="btn filled" id="pw-ok">Sign in</button></div>`,
  (dlg, done) => {
    const submit = async () => {
      try {
        await api("/api/auth/login", { method: "POST", body: { password: $("#pw", dlg).value }, retryAuth: false });
        done("ok");
      } catch (e) { $("#pw-err", dlg).textContent = e.message; }
    };
    $("#pw-ok", dlg).onclick = submit;
    $("form", dlg).onsubmit = (e) => { e.preventDefault(); submit(); };
  }).then((v) => v === "ok");
}

/* ------------------------------------------------------ dynamic colour */
function applyAccent(url) {
  const root = document.documentElement;
  const art = $("#backdrop-art");
  if (!url) {
    root.style.setProperty("--h", LEAF_HUE); root.style.setProperty("--c", 1);
    art.classList.remove("on");
    return;
  }
  const src = coverSrc(url);
  art.style.backgroundImage = `url("${src}")`;
  art.classList.add("on");
  const img = new Image();
  img.onload = () => {
    try {
      const c = document.createElement("canvas");
      c.width = c.height = 24;
      const ctx = c.getContext("2d", { willReadFrequently: true });
      ctx.drawImage(img, 0, 0, 24, 24);
      const px = ctx.getImageData(0, 0, 24, 24).data;
      let x = 0, y = 0, wsum = 0, ssum = 0;
      for (let i = 0; i < px.length; i += 4) {
        const r = px[i] / 255, g = px[i + 1] / 255, b = px[i + 2] / 255;
        const max = Math.max(r, g, b), min = Math.min(r, g, b), l = (max + min) / 2, d = max - min;
        if (d < 0.08) continue;
        const s = d / (1 - Math.abs(2 * l - 1));
        let h = max === r ? ((g - b) / d) % 6 : max === g ? (b - r) / d + 2 : (r - g) / d + 4;
        h = (h * 60 + 360) % 360;
        const w = s * s * (1 - Math.abs(l - 0.5) * 1.6);
        x += Math.cos((h * Math.PI) / 180) * w; y += Math.sin((h * Math.PI) / 180) * w;
        wsum += w; ssum += s * w;
      }
      if (wsum < 0.5) { root.style.setProperty("--h", LEAF_HUE); root.style.setProperty("--c", 0.35); return; }
      const hue = ((Math.atan2(y, x) * 180) / Math.PI + 360) % 360;
      const chroma = Math.min(1.35, Math.max(0.45, (ssum / wsum) * 1.25));
      root.style.setProperty("--h", hue.toFixed(1));
      root.style.setProperty("--c", chroma.toFixed(2));
    } catch { /* tainted canvas: keep previous */ }
  };
  img.src = src;
}

/* ------------------------------------------------------------ header */
function renderHeader() {
  const i = S.info;
  if (!i) return;
  $("#device-name").textContent = i.device_name || "LeafSpeaker";
  const net = i.network || {};
  let cls = "", text = "Offline";
  if (net.mode === "hotspot") { cls = "warn"; text = "Setup hotspot"; }
  else if (!S.playerOnline) { cls = "warn"; text = "Starting player…"; }
  else if (S.status?.active) { cls = "ok"; text = S.status.paused ? "Paused" : "Playing"; }
  else { cls = "ok"; text = net.ssid ? `Ready · ${net.ssid}` : "Ready"; }
  $("#device-sub").innerHTML = `<span class="dot ${cls}"></span>${esc(text)}`;
}

/* ----------------------------------------------------- now playing view */
const position = () => {
  const t = S.status?.track;
  if (!t) return 0;
  const p = S.status.paused || S.status.buffering ? S.pos.base : S.pos.base + (performance.now() - S.pos.at);
  return Math.min(p, t.duration || p);
};

function renderIdle(view) {
  const name = S.info?.device_name || "LeafSpeaker";
  const starting = !S.playerOnline;
  view.innerHTML = `<section class="idle"><div>
    <div class="idle-art">${icon("leaf")}</div>
    <h1>${starting ? "Waking up…" : "Ready when you are"}</h1>
    <p>${starting ? "The player is starting. This takes a few seconds after boot." :
      `Play anything on Spotify and send it to <b>${esc(name)}</b>.`}</p>
    ${starting ? "" : `<div class="steps">
      <div class="step"><b>1</b><span>Open Spotify on a phone, tablet or computer on the same Wi-Fi.</span></div>
      <div class="step"><b>2</b><span>Tap the ${icon("cast")} devices icon in the player.</span></div>
      <div class="step"><b>3</b><span>Choose <b>${esc(name)}</b>. It stays signed in for next time.</span></div>
    </div>`}
  </div></section>`;
  view.dataset.mode = "idle";
}

function renderPlayer(view) {
  view.innerHTML = `<section class="np">
    <div class="cover-wrap" id="cover-wrap"><img class="cover" id="cover" alt=""></div>
    <div class="meta">
      <div class="context-chip" id="ctx" hidden>${icon("queue")}<span></span></div>
      <h1 class="title" id="title"></h1>
      <p class="artist" id="artist"></p>
      <div class="progress" id="progress" role="slider" aria-label="Seek" tabindex="0">
        <div class="progress-track"><svg id="wave-svg" preserveAspectRatio="none">
          <path class="rest" id="rest"/><path class="wave" id="wave"/><circle class="thumb" id="thumb" r="7" cy="14"/></svg></div>
        <div class="times"><span id="t-pos">0:00</span><span id="t-dur">0:00</span></div>
      </div>
      <div class="controls">
        <button class="icon-btn" id="b-shuffle" aria-label="Shuffle">${icon("shuffle")}</button>
        <button class="icon-btn skip" id="b-prev" aria-label="Previous">${icon("prev")}</button>
        <button class="play" id="b-play" aria-label="Play or pause">${icon("play")}</button>
        <button class="icon-btn skip" id="b-next" aria-label="Next">${icon("next")}</button>
        <button class="icon-btn" id="b-repeat" aria-label="Repeat">${icon("repeat")}</button>
      </div>
      <div class="volume">
        <button class="icon-btn" id="b-mute" aria-label="Mute">${icon("volume")}</button>
        <input class="slider" id="vol" type="range" min="0" max="100" step="1" aria-label="Volume">
      </div>
      <div class="tech" id="tech"></div>
    </div>
  </section>
  <section class="queue" id="queue-sec" hidden>
    <div class="section-title">Up next</div>
    <div class="card"><div class="list" id="queue"></div></div>
  </section>`;
  view.dataset.mode = "player";

  $("#b-play").onclick = () => {
    S.status.paused = !S.status.paused; // optimistic
    S.pos = { base: position(), at: performance.now() };
    updatePlayer();
    player("playpause");
  };
  $("#b-next").onclick = () => player("next");
  $("#b-prev").onclick = () => player("prev");
  $("#b-shuffle").onclick = () => player("shuffle", { value: !S.status.shuffle_context });
  $("#b-repeat").onclick = () => {
    const st = S.status;
    if (!st.repeat_context && !st.repeat_track) player("repeat_context", { value: true });
    else if (st.repeat_context && !st.repeat_track) player("repeat_track", { value: true });
    else { player("repeat_track", { value: false }); player("repeat_context", { value: false }); }
  };

  let volTimer, lastVol = 0;
  const vol = $("#vol");
  vol.oninput = () => {
    S.volumeHold = performance.now();
    vol.style.setProperty("--p", `${vol.value}%`);
    clearTimeout(volTimer);
    volTimer = setTimeout(() => {
      const steps = S.status?.volume_steps || 100;
      player("volume", { volume: Math.round((vol.value / 100) * steps) });
    }, 90);
  };
  $("#b-mute").onclick = () => {
    const steps = S.status?.volume_steps || 100;
    const cur = S.status?.volume || 0;
    if (cur > 0) { lastVol = cur; player("volume", { volume: 0 }); }
    else player("volume", { volume: lastVol || Math.round(steps * 0.4) });
  };

  const prog = $("#progress");
  const frac = (e) => { const r = prog.getBoundingClientRect(); return Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)); };
  prog.onpointerdown = (e) => {
    if (!S.status?.track) return;
    S.dragging = true; S.dragFrac = frac(e);
    prog.setPointerCapture(e.pointerId); prog.classList.add("dragging");
  };
  prog.onpointermove = (e) => { if (S.dragging) S.dragFrac = frac(e); };
  prog.onpointerup = prog.onpointercancel = () => {
    if (!S.dragging) return;
    S.dragging = false; prog.classList.remove("dragging");
    const p = Math.round(S.dragFrac * (S.status.track?.duration || 0));
    S.pos = { base: p, at: performance.now() };
    player("seek", { position: p });
  };
  prog.onkeydown = (e) => {
    if (!S.status?.track) return;
    const d = e.key === "ArrowRight" ? 10000 : e.key === "ArrowLeft" ? -10000 : 0;
    if (!d) return;
    e.preventDefault();
    const p = Math.max(0, position() + d);
    S.pos = { base: p, at: performance.now() };
    player("seek", { position: p });
  };
}

function updatePlayer() {
  const st = S.status, t = st?.track;
  if (!t) return;
  const wrap = $("#cover-wrap"), img = $("#cover");
  if (S.cover !== t.album_cover_url) {
    S.cover = t.album_cover_url || "";
    img.src = coverSrc(S.cover) || "/icons/leaf.svg";
    img.classList.remove("cover-fade"); void img.offsetWidth; img.classList.add("cover-fade");
    applyAccent(S.cover);
  }
  wrap.classList.toggle("paused", !!st.paused);
  img.alt = `${t.album_name || ""} cover`;
  $("#title").textContent = t.name || "Unknown track";
  $("#artist").textContent = (t.artist_names || []).join(", ");
  const ctx = $("#ctx");
  ctx.hidden = !st.context_name;
  $("span", ctx).textContent = st.context_name || "";
  $("#t-dur").textContent = fmtTime(t.duration);

  const play = $("#b-play");
  play.classList.toggle("playing", !st.paused);
  play.innerHTML = icon(st.paused ? "play" : "pause");
  play.setAttribute("aria-label", st.paused ? "Play" : "Pause");
  $("#b-shuffle").classList.toggle("on", !!st.shuffle_context);
  const rep = $("#b-repeat");
  rep.classList.toggle("on", !!(st.repeat_context || st.repeat_track));
  rep.innerHTML = icon(st.repeat_track ? "repeat-one" : "repeat");

  if (performance.now() - S.volumeHold > 1200) {
    const pct = Math.round(((st.volume || 0) / (st.volume_steps || 100)) * 100);
    const vol = $("#vol");
    vol.value = pct; vol.style.setProperty("--p", `${pct}%`);
  }
  $("#b-mute").innerHTML = icon((st.volume || 0) === 0 ? "volume-off" : "volume");

  const tech = [];
  if (t.codec) tech.push(t.codec.toUpperCase());
  if (t.bitrate) tech.push(`${Math.round(t.bitrate / 1000)} kbps`);
  if (t.sample_rate) tech.push(`${(t.sample_rate / 1000).toFixed(1)} kHz`);
  $("#tech").innerHTML = tech.map((x) => `<span class="pill">${esc(x)}</span>`).join("");
}

function renderQueue() {
  const sec = $("#queue-sec");
  if (!sec) return;
  const next = (S.queue?.next_tracks || []).filter((q) => q.track).slice(0, 5);
  sec.hidden = next.length === 0;
  $("#queue").innerHTML = next.map(({ track: t }) => `<div class="row">
      <img class="row-thumb" src="${esc(coverSrc(t.album_cover_url))}" alt="" loading="lazy">
      <div class="row-body"><span class="row-title">${esc(t.name)}</span>
      <span class="row-sub">${esc((t.artist_names || []).join(", "))}</span></div>
      <span class="row-end">${fmtTime(t.duration)}</span></div>`).join("");
}

function renderNowPlaying() {
  const view = $("#view");
  const active = S.status?.active && S.status.track;
  if (!active) {
    if (view.dataset.mode !== "idle" || view.dataset.player !== String(S.playerOnline)) {
      renderIdle(view);
      view.dataset.player = String(S.playerOnline);
    }
    if (S.cover) { S.cover = ""; applyAccent(""); }
    return;
  }
  if (view.dataset.mode !== "player") renderPlayer(view);
  updatePlayer();
  renderQueue();
}

// Squiggly progress animation loop.
function frame(now) {
  requestAnimationFrame(frame);
  if (route() !== "/" || !$("#wave-svg")) return;
  const t = S.status?.track;
  const svg = $("#wave-svg");
  const w = svg.clientWidth || 300, mid = 14;
  const dt = Math.min(64, now - (S.wave.last || now)); S.wave.last = now;
  const playing = t && !S.status.paused && !S.status.buffering && !S.dragging;
  S.wave.amp += ((playing ? 3.4 : 0) - S.wave.amp) * Math.min(1, dt / 160);
  S.wave.phase = (S.wave.phase + dt * 0.006) % (Math.PI * 2);
  const dur = t?.duration || 1;
  const pos = S.dragging ? S.dragFrac * dur : position();
  const x = Math.max(0, Math.min(w, (pos / dur) * w));
  let d = `M 0 ${mid}`;
  for (let i = 2; i <= x; i += 2) d += ` L ${i} ${(mid + Math.sin((i / 36) * Math.PI * 2 - S.wave.phase) * S.wave.amp).toFixed(2)}`;
  $("#wave").setAttribute("d", x > 1 ? d : "");
  $("#rest").setAttribute("d", x + 10 < w ? `M ${x + 10} ${mid} L ${w} ${mid}` : "");
  const thumb = $("#thumb");
  thumb.setAttribute("cx", x);
  $("#t-pos").textContent = fmtTime(pos);
  $("#progress").setAttribute("aria-valuenow", Math.round(pos / 1000));
}

/* ------------------------------------------------------------ settings */
const switchHtml = (key, on) => `<span class="switch"><input type="checkbox" data-key="${key}" ${on ? "checked" : ""}><span></span></span>`;
const signalHtml = (pct) => `<span class="signal">${[20, 45, 65, 80].map((t) => `<i class="${pct >= t ? "on" : ""}"></i>`).join("")}</span>`;

async function saveSetting(key, value) {
  try {
    const res = await api("/api/settings", { method: "POST", body: { [key]: value } });
    S.settings = { ...S.settings, ...res.settings };
    if (key === "device_name") { S.info.device_name = value; renderHeader(); }
    if (res.reboot_required) {
      if (await confirmDialog("Restart needed", "The new audio hardware is used after a restart. Restart now?", "Restart")) systemAction("reboot", true);
    } else toast(res.warning ? `Saved, but: ${res.warning}` : "Saved");
  } catch (e) { toast(e.message); }
  if (route() === "/settings") renderSettings();
}

async function systemAction(action, confirmed = false) {
  const copy = {
    reboot: ["Restart speaker?", "Music stops for about a minute while LeafSpeaker restarts.", "Restart", false],
    poweroff: ["Turn off speaker?", "You'll need to unplug and replug the power to turn it back on.", "Turn off", true],
    "restart-player": ["Restart player?", "Playback stops for a few seconds.", "Restart", false],
    "forget-spotify": ["Sign out of Spotify?", "The stored Spotify login is removed. Anyone on your Wi-Fi can pick the speaker again from Spotify.", "Sign out", true],
  }[action];
  if (!confirmed && !(await confirmDialog(...copy))) return;
  try {
    await api(`/api/system/${action}`, { method: "POST" });
    toast(action === "reboot" ? "Restarting… this page reconnects by itself." : action === "poweroff" ? "Shutting down. Bye!" : "Done");
  } catch (e) { toast(e.message); }
}

function updateBlock(u) {
  if (!u.enabled) return `<div class="row">${`<span class="row-icon">${icon("update")}</span>`}
    <div class="row-body"><span class="row-title">Updates not configured</span>
    <span class="row-sub">Set LEAF_UPDATE_REPO in /etc/leafspeaker/leafspeaker.conf</span></div></div>`;
  const busy = ["checking", "downloading", "installing", "restarting"].includes(u.state);
  const title = busy ? ({ checking: "Checking for updates…", downloading: "Downloading update…", installing: "Installing…", restarting: "Restarting…" }[u.state])
    : u.available ? `LeafSpeaker ${esc(u.latest)} is available`
    : u.state === "error" ? "Update failed" : "LeafSpeaker is up to date";
  const sub = u.state === "error" ? esc(u.message || "Unknown error")
    : u.checked_at ? `Version ${esc(u.current)} · checked ${new Date(u.checked_at * 1000).toLocaleString()}` : `Version ${esc(u.current)}`;
  const bar = busy && u.progress != null ? `<div class="bar"><i style="width:${Math.round(u.progress)}%"></i></div>` : "";
  const btn = busy ? `<span class="spinner"></span>` : u.available
    ? `<button class="btn filled" id="upd-apply">Install</button>`
    : `<button class="btn tonal" id="upd-check">Check</button>`;
  return `<div class="row"><span class="row-icon">${icon("update")}</span>
    <div class="row-body"><span class="row-title">${title}</span><span class="row-sub">${sub}</span></div>
    <span class="row-end">${btn}</span></div>${bar}`;
}

async function renderSettings() {
  const view = $("#view");
  if (view.dataset.mode !== "settings") {
    view.dataset.mode = "settings";
    view.innerHTML = `<div class="settings"><div class="center" style="padding:80px 0"><span class="spinner" style="display:inline-block;color:var(--primary)"></span></div></div>`;
  }
  try {
    [S.settings, S.info] = await Promise.all([api("/api/settings"), api("/api/info")]);
  } catch (e) { toast(e.message); return; }
  if (route() !== "/settings") return;
  const s = S.settings, i = S.info, net = i.network || {};
  const scroll = window.scrollY;

  view.innerHTML = `<div class="settings">
    <div class="page-head"><a class="icon-btn" href="#/" aria-label="Back">${icon("back")}</a><h1>Settings</h1></div>

    <div class="hero-card"><span class="row-icon">${icon("leaf")}</span>
      <div><h2>${esc(s.device_name)}</h2><p>${esc(i.model || "Raspberry Pi")} · LeafSpeaker ${esc(i.version)}</p></div></div>
    <div class="stat-grid">
      <div class="stat"><span>Address</span><b>${esc(net.ip || "—")}</b></div>
      <div class="stat"><span>Wi-Fi</span><b>${esc(net.mode === "hotspot" ? "Setup hotspot" : net.ssid || "—")}</b></div>
      <div class="stat"><span>Temperature</span><b>${i.cpu_temp != null ? `${i.cpu_temp.toFixed(0)} °C` : "—"}</b></div>
      <div class="stat"><span>Uptime</span><b>${fmtUptime(i.uptime)}</b></div>
    </div>

    <div class="section-title">Speaker</div>
    <div class="card"><div class="list">
      <button class="row" id="set-name"><span class="row-icon">${icon("speaker")}</span>
        <span class="row-body"><span class="row-title">Speaker name</span><span class="row-sub">${esc(s.device_name)}</span></span>
        <span class="row-end">${icon("chevron")}</span></button>
      <div class="row"><span class="row-icon">${icon("volume")}</span>
        <span class="row-body"><span class="row-title">Audio output</span><span class="row-sub">Where the sound comes out</span></span>
        <select class="select select-inline" data-key="audio_device">${s.audio_devices.map((d) =>
          `<option value="${esc(d.id)}" ${d.id === s.audio_device ? "selected" : ""}>${esc(d.label)}</option>`).join("")}
          ${s.audio_devices.some((d) => d.id === s.audio_device) ? "" : `<option selected value="${esc(s.audio_device)}">${esc(s.audio_device)}</option>`}</select></div>
      <div class="row"><span class="row-icon">${icon("queue")}</span>
        <span class="row-body"><span class="row-title">Streaming quality</span><span class="row-sub">Higher uses more Wi-Fi bandwidth</span></span>
        <select class="select select-inline" data-key="bitrate" data-num>${[[96, "Normal · 96 kbps"], [160, "High · 160 kbps"], [320, "Very high · 320 kbps"]].map(([v, l]) =>
          `<option value="${v}" ${v === s.bitrate ? "selected" : ""}>${l}</option>`).join("")}</select></div>
      <div class="row"><span class="row-icon">${icon("volume")}</span>
        <span class="row-body"><span class="row-title">Startup volume</span><span class="row-sub">Used when a new session starts</span></span>
        <select class="select select-inline" data-key="initial_volume" data-num>${[20, 30, 40, 50, 60, 70, 80, 90, 100].map((v) =>
          `<option value="${v}" ${v === s.initial_volume ? "selected" : ""}>${v}%</option>`).join("")}</select></div>
      <label class="row"><span class="row-icon">${icon("info")}</span>
        <span class="row-body"><span class="row-title">Volume normalisation</span><span class="row-sub">Keep loudness even between songs</span></span>
        ${switchHtml("normalisation", s.normalisation)}</label>
      <label class="row"><span class="row-icon">${icon("leaf")}</span>
        <span class="row-body"><span class="row-title">Autoplay</span><span class="row-sub">Keep playing similar music when the queue ends</span></span>
        ${switchHtml("autoplay", s.autoplay)}</label>
    </div></div>

    <div class="section-title">Network</div>
    <div class="card"><div class="list">
      <button class="row" id="set-wifi"><span class="row-icon">${icon("wifi")}</span>
        <span class="row-body"><span class="row-title">Wi-Fi</span>
        <span class="row-sub">${esc(net.mode === "hotspot" ? "Not connected — setup hotspot is on" : net.ssid ? `Connected to ${net.ssid}` : "Not connected")}</span></span>
        <span class="row-end">${net.signal != null ? signalHtml(net.signal) : ""}${icon("chevron")}</span></button>
    </div></div>

    <div class="section-title">Audio hardware</div>
    <div class="card"><div class="list">
      <div class="row"><span class="row-icon">${icon("chip")}</span>
        <span class="row-body"><span class="row-title">DAC board</span><span class="row-sub">For HATs on the GPIO header · needs restart</span></span>
        <select class="select select-inline" data-key="dac_overlay">${Object.entries(s.dac_overlays).map(([k, l]) =>
          `<option value="${esc(k)}" ${k === s.dac_overlay ? "selected" : ""}>${esc(l)}</option>`).join("")}</select></div>
    </div></div>

    <div class="section-title">Software update</div>
    <div class="card"><div class="list" id="upd">${updateBlock(i.update)}
      <label class="row"><span class="row-icon">${icon("restart")}</span>
        <span class="row-body"><span class="row-title">Automatic updates</span><span class="row-sub">Installed when nothing is playing</span></span>
        ${switchHtml("auto_update", s.auto_update)}</label>
    </div></div>

    <div class="section-title">Security</div>
    <div class="card"><div class="list">
      <button class="row" id="set-pw"><span class="row-icon">${icon("lock")}</span>
        <span class="row-body"><span class="row-title">Settings password</span>
        <span class="row-sub">${s.password_set ? "On · needed to change settings" : "Off · anyone on your Wi-Fi can change settings"}</span></span>
        <span class="row-end">${icon("chevron")}</span></button>
      ${s.password_set ? `<button class="row" id="logout"><span class="row-icon">${icon("logout")}</span>
        <span class="row-body"><span class="row-title">Sign out of this browser</span></span></button>` : ""}
    </div></div>

    <div class="section-title">System</div>
    <div class="card"><div class="list">
      <button class="row" data-sys="restart-player"><span class="row-icon">${icon("restart")}</span>
        <span class="row-body"><span class="row-title">Restart player</span><span class="row-sub">Fixes most playback hiccups</span></span></button>
      <button class="row" data-sys="forget-spotify"><span class="row-icon">${icon("logout")}</span>
        <span class="row-body"><span class="row-title">Sign out of Spotify</span><span class="row-sub">Forget the stored Spotify account</span></span></button>
      <button class="row" data-sys="reboot"><span class="row-icon">${icon("restart")}</span>
        <span class="row-body"><span class="row-title">Restart speaker</span></span></button>
      <button class="row" data-sys="poweroff"><span class="row-icon danger">${icon("power")}</span>
        <span class="row-body"><span class="row-title">Turn off</span></span></button>
    </div></div>

    <p class="center muted" style="margin:32px 0 8px;font-size:13px">LeafSpeaker ${esc(i.version)} · ${esc(i.hostname)}.local<br>
      Spotify playback by go-librespot. Spotify Premium required.</p>
  </div>`;
  window.scrollTo(0, scroll);

  $$("[data-key]", view).forEach((el) => {
    el.onchange = () => {
      const v = el.type === "checkbox" ? el.checked : "num" in el.dataset ? Number(el.value) : el.value;
      saveSetting(el.dataset.key, v);
    };
  });
  $("#set-name").onclick = async () => {
    const v = await promptDialog({ title: "Speaker name", text: "This is the name you'll see in Spotify.", label: "Name", value: s.device_name });
    if (v != null && v.trim() && v.trim() !== s.device_name) saveSetting("device_name", v.trim());
  };
  $("#set-wifi").onclick = () => wifiDialog();
  $("#set-pw").onclick = async () => {
    const v = await promptDialog({ title: s.password_set ? "Change password" : "Set a password",
      text: s.password_set ? "Leave empty to remove the password." : "Protect settings from other people on your network. Playback stays open to everyone.",
      label: "New password", type: "password", ok: "Save" });
    if (v == null) return;
    try { await api("/api/auth/password", { method: "POST", body: { password: v } }); toast(v ? "Password saved" : "Password removed"); renderSettings(); }
    catch (e) { toast(e.message); }
  };
  $("#logout") && ($("#logout").onclick = async () => { await api("/api/auth/logout", { method: "POST" }); toast("Signed out"); renderSettings(); });
  $$("[data-sys]", view).forEach((b) => (b.onclick = () => systemAction(b.dataset.sys)));
  bindUpdateButtons();
}

function bindUpdateButtons() {
  const check = $("#upd-check"), apply = $("#upd-apply");
  if (check) check.onclick = async () => {
    check.disabled = true;
    try { S.info.update = await api("/api/update/check", { method: "POST" }); refreshUpdateBlock(); }
    catch (e) { toast(e.message); check.disabled = false; }
  };
  if (apply) apply.onclick = async () => {
    if (!(await confirmDialog("Install update?", `LeafSpeaker restarts its services after installing ${S.info.update.latest}. Music pauses briefly.`, "Install"))) return;
    try { await api("/api/update/apply", { method: "POST" }); toast("Update started"); }
    catch (e) { toast(e.message); }
  };
}

function refreshUpdateBlock() {
  const box = $("#upd");
  if (!box || !S.info?.update) return;
  const keep = box.lastElementChild; // auto-update switch row
  box.innerHTML = updateBlock(S.info.update);
  box.appendChild(keep);
  bindUpdateButtons();
}

async function wifiDialog({ inWizard = false } = {}) {
  const list = (nets) => nets.length ? nets.map((n) => `<button class="row" data-ssid="${esc(n.ssid)}" data-sec="${esc(n.security)}">
      <span class="row-icon">${icon(n.security ? "lock" : "wifi")}</span>
      <span class="row-body"><span class="row-title">${esc(n.ssid)}</span><span class="row-sub">${n.known ? "Saved" : n.security ? "Secured" : "Open"}</span></span>
      <span class="row-end">${signalHtml(n.signal)}</span></button>`).join("")
    : `<p class="muted center">No networks found.</p>`;

  const pick = await dialog(`<h2>Choose Wi-Fi</h2><p>The speaker works best with a strong 2.4 GHz signal.</p>
    <div class="list" id="nets" style="max-height:50vh;overflow:auto;margin:0 -12px"><div class="center" style="padding:24px"><span class="spinner" style="display:inline-block;color:var(--primary)"></span></div></div>
    <div class="btn-row"><button class="btn text" id="rescan">Scan again</button><button class="btn text" data-v="">Close</button></div>`,
  (dlg, done) => {
    const load = async () => {
      $("#nets", dlg).innerHTML = `<div class="center" style="padding:24px"><span class="spinner" style="display:inline-block;color:var(--primary)"></span></div>`;
      try {
        const { networks } = await api("/api/wifi/networks");
        $("#nets", dlg).innerHTML = list(networks || []);
        $$("[data-ssid]", dlg).forEach((b) => (b.onclick = () => done(JSON.stringify({ ssid: b.dataset.ssid, sec: b.dataset.sec }))));
      } catch (e) { $("#nets", dlg).innerHTML = `<p class="muted center">${esc(e.message)}</p>`; }
    };
    $("#rescan", dlg).onclick = load;
    load();
  });
  if (!pick) return false;
  const { ssid, sec } = JSON.parse(pick);
  let password = "";
  if (sec) {
    password = await promptDialog({ title: ssid, label: "Wi-Fi password", type: "password", ok: "Connect" });
    if (password == null) return false;
  }
  try {
    const res = await api("/api/wifi/connect", { method: "POST", body: { ssid, password } });
    if (res.pending) {
      await dialog(`<h2>Switching to ${esc(ssid)}</h2>
        <p>The setup hotspot turns off now. Connect your phone back to <b>${esc(ssid)}</b>, then open
        <b>http://${esc(S.info?.hostname || "leafspeaker")}.local</b>.<br><br>If the password was wrong, the setup hotspot comes back in about a minute.</p>
        <div class="btn-row"><button class="btn filled" data-v="ok">Got it</button></div>`);
    } else toast(`Connected to ${ssid}`);
    return true;
  } catch (e) { toast(e.message); return false; }
}

/* -------------------------------------------------------- setup wizard */
const W = { step: 0, name: "", password: "" };

function renderSetup() {
  const view = $("#view");
  view.dataset.mode = "setup";
  const hotspot = S.info?.network?.mode === "hotspot";
  const steps = ["welcome", "name", "password", ...(hotspot ? ["wifi"] : []), "done"];
  const step = steps[Math.min(W.step, steps.length - 1)];
  if (!W.name) W.name = S.info?.device_name || "LeafSpeaker";
  const dots = `<div class="dots">${steps.map((_, i) => `<i class="${i === W.step ? "on" : ""}"></i>`).join("")}</div>`;
  const next = () => { W.step++; renderSetup(); };

  const body = {
    welcome: `<div class="idle-art" style="margin:24px 0 0">${icon("leaf")}</div>
      <h1>Hi, I'm your new speaker.</h1>
      <p class="lead">Let's get LeafSpeaker ready in under a minute. You'll pick a name${hotspot ? ", connect it to your Wi-Fi" : ""} and you're done.</p>
      <div class="btn-row" style="justify-content:flex-start;padding:0"><button class="btn filled" id="go">Get started</button>
      ${S.info?.setup_complete ? `<a class="btn text" href="#/">Skip</a>` : ""}</div>`,
    name: `<h1>Name your speaker</h1><p class="lead">You'll see this name in Spotify's device list.</p>
      <div class="field" style="padding:0 0 20px"><label for="nm">Speaker name</label>
      <input id="nm" class="input" maxlength="48" value="${esc(W.name)}" placeholder="Living room"></div>
      <div class="btn-row" style="justify-content:flex-start;padding:0"><button class="btn filled" id="go">Continue</button></div>`,
    password: `<h1>Lock the settings?</h1><p class="lead">Optional. Anyone on your Wi-Fi can still play music, but only people with the password can change settings.</p>
      <div class="field" style="padding:0 0 20px"><label for="pw1">Password (at least 6 characters)</label>
      <input id="pw1" class="input" type="password" autocomplete="new-password" value="${esc(W.password)}"></div>
      <div class="btn-row" style="justify-content:flex-start;padding:0"><button class="btn filled" id="go">Continue</button>
      <button class="btn text" id="skip">Skip</button></div>`,
    wifi: `<h1>Connect to Wi-Fi</h1><p class="lead">Pick your home network. The speaker leaves setup mode and joins it.</p>
      <div class="btn-row" style="justify-content:flex-start;padding:0"><button class="btn filled" id="go">${icon("wifi")} Choose network</button></div>`,
    done: `<div class="idle-art" style="margin:24px 0 0">${icon("check")}</div>
      <h1>All set!</h1><p class="lead">Open Spotify, tap the ${icon("cast")} devices icon and choose <b>${esc(W.name)}</b>.</p>
      <div class="btn-row" style="justify-content:flex-start;padding:0"><a class="btn filled" href="#/">Go to player</a></div>`,
  }[step];

  view.innerHTML = `<section class="wizard">${dots}${body}</section>`;
  const go = $("#go");

  const finish = async () => {
    try {
      await api("/api/setup", { method: "POST", body: { device_name: W.name, password: W.password } });
      S.info.device_name = W.name; S.info.setup_complete = true; renderHeader();
      return true;
    } catch (e) { toast(e.message); return false; }
  };

  if (step === "welcome") go.onclick = next;
  if (step === "name") {
    const inp = $("#nm"); inp.focus(); inp.select();
    go.onclick = () => { const v = inp.value.trim(); if (!v) return toast("Give it a name"); W.name = v; next(); };
    inp.onkeydown = (e) => e.key === "Enter" && go.click();
  }
  if (step === "password") {
    const inp = $("#pw1");
    const cont = async (pw) => {
      if (pw && pw.length < 6) return toast("Use at least 6 characters");
      W.password = pw;
      // Save before any Wi-Fi switch, because the hotspot connection drops.
      if (await finish()) next();
    };
    go.onclick = () => cont(inp.value);
    $("#skip").onclick = () => cont("");
    inp.onkeydown = (e) => e.key === "Enter" && go.click();
  }
  if (step === "wifi") go.onclick = async () => { if (await wifiDialog({ inWizard: true })) next(); };
}

/* -------------------------------------------------------------- router */
const route = () => location.hash.replace(/^#/, "") || "/";

function render() {
  const r = route();
  $("#settings-btn").hidden = r !== "/";
  if (r === "/settings") return renderSettings();
  if (r === "/setup") return renderSetup();
  renderNowPlaying();
}

window.addEventListener("hashchange", () => {
  $("#view").dataset.mode = "";
  window.scrollTo(0, 0);
  render();
});

/* ----------------------------------------------------------- live data */
let refreshTimer;
function scheduleRefresh(delay = 120) {
  clearTimeout(refreshTimer);
  refreshTimer = setTimeout(refreshStatus, delay);
}

async function refreshStatus() {
  try {
    const st = await api("/api/player/status");
    const prevUri = S.trackUri;
    S.status = st;
    S.playerOnline = !!st.online;
    if (st.track) S.pos = { base: st.track.position || 0, at: performance.now() };
    S.trackUri = st.track?.uri || "";
    if (S.trackUri && S.trackUri !== prevUri) refreshQueue();
  } catch { S.status = null; }
  renderHeader();
  if (route() === "/") renderNowPlaying();
}

async function refreshQueue() {
  try { S.queue = await api("/api/player/queue"); } catch { S.queue = null; }
  if (route() === "/") renderQueue();
}

function connectEvents() {
  const ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/api/events`);
  ws.onmessage = (m) => {
    let ev;
    try { ev = JSON.parse(m.data); } catch { return; }
    const d = ev.data || {};
    switch (ev.type) {
      case "leaf_player":
        S.playerOnline = !!d.online; scheduleRefresh(d.online ? 300 : 0); break;
      case "leaf_info":
        if (S.info) {
          S.info.network = d.network; S.info.update = d.update;
          renderHeader();
          if (route() === "/settings") refreshUpdateBlock();
        }
        break;
      case "volume":
        if (S.status) { S.status.volume = d.value; S.status.volume_steps = d.max; if (route() === "/") updatePlayer(); }
        break;
      case "seek":
        if (S.status?.track) { S.pos = { base: d.position, at: performance.now() }; }
        break;
      case "queue":
        refreshQueue(); break;
      default:
        scheduleRefresh();
    }
  };
  ws.onopen = () => scheduleRefresh(0);
  ws.onclose = () => { S.playerOnline = false; renderHeader(); setTimeout(connectEvents, 2000); };
}

/* ---------------------------------------------------------------- boot */
async function boot() {
  try { S.info = await api("/api/info"); } catch { S.info = { device_name: "LeafSpeaker", network: {} }; }
  S.playerOnline = !!S.info.player_online;
  renderHeader();
  if ((S.info.network?.mode === "hotspot" || !S.info.setup_complete) && route() === "/") location.hash = "#/setup";
  await refreshStatus();
  render();
  connectEvents();
  requestAnimationFrame(frame);
  // Keep position honest and info fresh even if an event is missed.
  setInterval(() => { if (!document.hidden) scheduleRefresh(0); }, 15000);
  setInterval(async () => { if (!document.hidden) { try { S.info = { ...S.info, ...(await api("/api/info")) }; renderHeader(); } catch { /* offline */ } } }, 30000);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) scheduleRefresh(0); });
  if ("serviceWorker" in navigator && window.isSecureContext) navigator.serviceWorker.register("/sw.js").catch(() => {});
}

boot();
