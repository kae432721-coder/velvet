/* Velvet UX layer: feedback, dialogs, volume, now-playing, navigation and shortcuts.
   Loaded after app.js and builds on its globals (state, audio, playTrack, switchView, ...). */
(function initVelvetUX() {
  // ---------- Toasts (replace alert(); confirm actions like "Added to queue") ----------
  const toastHost = document.createElement("div");
  toastHost.className = "toast-host";
  toastHost.setAttribute("role", "status");
  toastHost.setAttribute("aria-live", "polite");
  document.body.appendChild(toastHost);

  window.toast = function toast(message, { type = "info", action, duration = 3200 } = {}) {
    const el = document.createElement("div");
    el.className = `toast toast-${type}`;
    const text = document.createElement("span");
    text.textContent = message;
    el.appendChild(text);
    if (action) {
      const btn = document.createElement("button");
      btn.className = "toast-action";
      btn.textContent = action.label;
      btn.addEventListener("click", () => { action.onClick(); dismiss(); });
      el.appendChild(btn);
    }
    toastHost.appendChild(el);
    while (toastHost.children.length > 3) toastHost.firstChild.remove();
    const timer = setTimeout(dismiss, type === "error" ? duration + 2000 : duration);
    function dismiss() {
      clearTimeout(timer);
      el.classList.add("leaving");
      setTimeout(() => el.remove(), 200);
    }
    return dismiss;
  };
  // Any leftover alert() call becomes a non-blocking error toast
  window.alert = (msg) => toast(String(msg), { type: "error" });

  // ---------- In-app dialogs (replace prompt()/confirm(), which block the whole app) ----------
  function openDialog({ title, message, input, okLabel, danger }) {
    return new Promise((resolve) => {
      const back = document.createElement("div");
      back.className = "v-dialog-back";
      back.innerHTML = `
        <div class="v-dialog" role="dialog" aria-modal="true" aria-labelledby="vDialogTitle">
          <h3 id="vDialogTitle"></h3>
          <p class="v-dialog-msg"></p>
          ${input ? `<input class="v-dialog-input" type="text" maxlength="80" />` : ""}
          <div class="v-dialog-actions">
            <button class="v-btn v-btn-ghost" data-act="cancel">Cancel</button>
            <button class="v-btn ${danger ? "v-btn-danger" : "v-btn-primary"}" data-act="ok"></button>
          </div>
        </div>`;
      back.querySelector("h3").textContent = title;
      const msg = back.querySelector(".v-dialog-msg");
      if (message) msg.textContent = message; else msg.remove();
      back.querySelector('[data-act="ok"]').textContent = okLabel;
      const field = back.querySelector(".v-dialog-input");
      if (field) field.placeholder = input;
      const prevFocus = document.activeElement;
      document.body.appendChild(back);
      (field || back.querySelector('[data-act="ok"]')).focus();

      const close = (value) => {
        back.remove();
        document.removeEventListener("keydown", onKey, true);
        prevFocus?.focus?.();
        resolve(value);
      };
      const ok = () => close(field ? field.value.trim() || null : true);
      const onKey = (e) => {
        if (e.key === "Escape") { e.stopPropagation(); e.preventDefault(); close(field ? null : false); }
        else if (e.key === "Enter") { e.stopPropagation(); e.preventDefault(); ok(); }
        else e.stopPropagation(); // keep Space/F/M etc. from controlling the player while typing
      };
      document.addEventListener("keydown", onKey, true);
      back.addEventListener("click", (e) => {
        if (e.target === back) close(field ? null : false);
        const act = e.target.closest("[data-act]")?.dataset.act;
        if (act === "ok") ok();
        if (act === "cancel") close(field ? null : false);
      });
    });
  }
  window.askText = (title, placeholder, okLabel = "OK") => openDialog({ title, input: placeholder, okLabel });
  window.confirmDialog = (title, message, okLabel = "Delete") => openDialog({ title, message, okLabel, danger: true });

  // ---------- Feedback for player actions ----------
  const origPlayNext = window.playNext, origAddToQueue = window.addToQueue;
  window.playNext = function (track) {
    const startsNow = !state.queue.length || state.currentIndex < 0;
    origPlayNext(track);
    if (!startsNow) toast(`Playing next: ${track.title}`);
  };
  window.addToQueue = function (track) {
    const startsNow = !state.queue.length;
    origAddToQueue(track);
    if (!startsNow) toast(`Added to queue: ${track.title}`);
  };
  document.addEventListener("velvet:favorite", (e) => {
    const { track, favorited } = e.detail;
    toast(favorited ? `Added to Liked Songs: ${track.title}` : `Removed from Liked Songs`, favorited ? {} : {
      action: { label: "Undo", onClick: () => toggleFavoriteFor(track) },
    });
  });

  // ---------- Loading state: a song can take ~5 s to start on first play ----------
  const playBtn = document.getElementById("playPauseBtn");
  const meta = document.querySelector(".stage-meta > div");
  const status = document.createElement("div");
  status.id = "playerStatus";
  status.className = "player-status";
  meta?.appendChild(status);
  let slowTimer = null, errorStreak = 0, sheenTimer = null;

  function setBuffering(on) {
    document.body.classList.toggle("is-buffering", on);
    playBtn?.setAttribute("aria-busy", on ? "true" : "false");
    clearTimeout(slowTimer);
    status.textContent = "";
    if (on) {
      slowTimer = setTimeout(() => {
        if (document.body.classList.contains("is-buffering")) {
          status.textContent = "Getting this song from YouTube… the first play takes a few seconds";
        }
      }, 2500);
    }
  }
  audio.addEventListener("loadstart", () => {
    if (!audio.getAttribute("src")) return;
    setBuffering(true);
    document.getElementById("timeDisplay").textContent = "Loading…";
    markNowPlaying();
    // a single sheen passes across the velvet when the song changes
    document.body.classList.remove("track-changed");
    void document.body.offsetWidth;
    document.body.classList.add("track-changed");
    clearTimeout(sheenTimer);
    sheenTimer = setTimeout(() => document.body.classList.remove("track-changed"), 1700);
  });
  audio.addEventListener("waiting", () => setBuffering(true));
  ["playing", "pause", "canplaythrough"].forEach(ev => audio.addEventListener(ev, () => {
    if (ev === "playing") errorStreak = 0;
    if (ev !== "canplaythrough" || audio.paused) setBuffering(false);
  }));
  audio.addEventListener("play", () => document.body.classList.remove("is-paused"));
  audio.addEventListener("pause", () => document.body.classList.add("is-paused"));
  document.body.classList.add("is-paused");

  // A track that can't be played no longer leaves the player silently stuck
  audio.addEventListener("error", () => {
    setBuffering(false);
    const t = state.currentTrack;
    if (!t || !audio.getAttribute("src")) return;
    errorStreak++;
    const hasNext = state.currentIndex + 1 < state.queue.length;
    if (hasNext && errorStreak < 3) {
      toast(`Couldn't play "${t.title}". Skipping to the next song.`, { type: "error" });
      setTimeout(nextTrack, 1200);
    } else {
      toast(`Couldn't play "${t.title}". Try another song or check that the server is running.`, { type: "error" });
    }
  });

  // ---------- Now-playing highlight on cards and rows ----------
  let markQueued = false;
  function markNowPlaying() {
    markQueued = false;
    const id = state.currentTrack?.id;
    document.querySelectorAll(".is-playing[data-track-id]").forEach(el => {
      if (el.dataset.trackId !== id) el.classList.remove("is-playing");
    });
    if (!id) return;
    document.querySelectorAll(`[data-track-id="${CSS.escape(id)}"]`).forEach(el => el.classList.add("is-playing"));
  }
  const scheduleMark = () => { if (!markQueued) { markQueued = true; requestAnimationFrame(markNowPlaying); } };
  ["dynamicShelves", "recentRow", "searchResults", "cmdResults", "libraryList", "queueList", "downloadsList",
   "statsTopTracks", "activePlaylistTracks"].forEach(id => {
    const el = document.getElementById(id);
    if (el) new MutationObserver(scheduleMark).observe(el, { childList: true, subtree: true });
  });

  // ---------- Volume control in the main player (was only in fullscreen) ----------
  const transport = document.querySelector(".transport .times");
  const fsVolume = document.getElementById("fsVolume");
  if (transport) {
    const vol = document.createElement("div");
    vol.className = "vol";
    vol.innerHTML = `
      <button class="i-btn vol-btn" id="muteBtn" data-tip="Mute (M)" aria-label="Mute (M)"></button>
      <input type="range" id="playerVolume" min="0" max="1" step="0.01" aria-label="Volume" />`;
    transport.prepend(vol);
    transport.classList.add("times-with-vol");
  }
  const volSlider = document.getElementById("playerVolume");
  const muteBtn = document.getElementById("muteBtn");
  const VOL_ICONS = {
    off: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><line x1="22" y1="9" x2="16" y2="15"/><line x1="16" y1="9" x2="22" y2="15"/></svg>',
    low: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><path d="M15.5 8.5a5 5 0 0 1 0 7"/></svg>',
    high: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><path d="M15.5 8.5a5 5 0 0 1 0 7"/><path d="M19 5a10 10 0 0 1 0 14"/></svg>',
  };
  function setVolume(v, { persist = true } = {}) {
    v = Math.round(Math.min(1, Math.max(0, v)) * 100) / 100;
    state.userVolume = v;
    // the crossfade ramp controls audio.volume during the first/last seconds; elsewhere apply directly
    if (!(state.crossfade > 0 && audio.currentTime < state.crossfade)) audio.volume = v;
    if (v > 0 && audio.muted) audio.muted = false;
    if (persist) { try { localStorage.setItem("velvet_volume", String(v)); } catch {} }
    syncVolumeUI();
  }
  function syncVolumeUI() {
    const v = audio.muted ? 0 : state.userVolume;
    if (volSlider) { volSlider.value = String(v); volSlider.style.setProperty("--vol", `${v * 100}%`); }
    if (fsVolume) fsVolume.value = String(state.userVolume);
    if (muteBtn) {
      muteBtn.innerHTML = v === 0 ? VOL_ICONS.off : v < 0.5 ? VOL_ICONS.low : VOL_ICONS.high;
      const label = audio.muted ? "Unmute (M)" : "Mute (M)";
      muteBtn.dataset.tip = label; muteBtn.setAttribute("aria-label", label);
    }
  }
  let saved = 1;
  try { saved = parseFloat(localStorage.getItem("velvet_volume") ?? "1"); } catch {}
  setVolume(isFinite(saved) ? saved : 1, { persist: false });
  volSlider?.addEventListener("input", () => setVolume(parseFloat(volSlider.value)));
  fsVolume?.addEventListener("input", () => setVolume(parseFloat(fsVolume.value)));
  muteBtn?.addEventListener("click", () => { audio.muted = !audio.muted; });
  audio.addEventListener("volumechange", syncVolumeUI);

  // ---------- Back/forward buttons and refresh keep the current page ----------
  const VIEWS = ["home", "search", "library", "downloads", "settings"];
  const origSwitchView = window.switchView;
  let fromHash = false;
  window.switchView = function (name) {
    origSwitchView(name);
    if (!fromHash && VIEWS.includes(name)) {
      const target = name === "home" ? "" : `#${name}`;
      if (location.hash !== target) history.pushState(null, "", target || location.pathname);
    }
    document.querySelector(".main-content")?.scrollTo({ top: 0 });
  };
  function syncFromHash() {
    const name = location.hash.slice(1) || "home";
    if (!VIEWS.includes(name)) return;
    fromHash = true;
    try { window.switchView(name); } finally { fromHash = false; }
  }
  window.addEventListener("popstate", syncFromHash);
  // nav buttons were bound to the original function; route them through the new one
  document.querySelectorAll(".nav-item").forEach(btn => {
    const clone = btn.cloneNode(true);
    btn.replaceWith(clone);
    clone.addEventListener("click", () => {
      window.switchView(clone.dataset.view);
      document.getElementById("navDrawer")?.classList.remove("open");
      document.getElementById("drawerBackdrop")?.classList.add("hidden");
    });
  });
  if (location.hash) syncFromHash();

  // ---------- Queue: clear button ----------
  const qHeader = document.querySelector(".queue-header");
  if (qHeader) {
    const clear = document.createElement("button");
    clear.className = "v-btn v-btn-ghost q-clear";
    clear.textContent = "Clear";
    clear.dataset.tip = "Remove everything except the current song";
    clear.addEventListener("click", () => {
      const cur = state.queue[state.currentIndex];
      const removed = state.queue.length - (cur ? 1 : 0);
      if (!removed) return;
      const before = [...state.queue], beforeIdx = state.currentIndex;
      state.queue = cur ? [cur] : [];
      state.currentIndex = cur ? 0 : -1;
      renderQueue();
      toast(`Cleared ${removed} song${removed === 1 ? "" : "s"} from the queue`, {
        action: { label: "Undo", onClick: () => { state.queue = before; state.currentIndex = beforeIdx; renderQueue(); } },
      });
    });
    qHeader.insertBefore(clear, qHeader.lastElementChild);
  }

  // ---------- Keyboard: volume keys and a shortcuts panel (press ?) ----------
  const SHORTCUTS = [
    ["Space", "Play / pause"], ["← / →", "Seek 5 seconds"], ["↑ / ↓", "Volume"], ["M", "Mute"],
    ["F", "Fullscreen player"], ["L", "Lyrics / focus view"], ["P", "Mini player"], ["S", "Shuffle"],
    ["R", "Repeat"], ["Ctrl + K", "Search"], ["?", "Show this list"], ["Esc", "Close"],
  ];
  let helpEl = null;
  function toggleHelp(force) {
    const show = force ?? !helpEl;
    if (!show) { helpEl?.remove(); helpEl = null; return; }
    helpEl = document.createElement("div");
    helpEl.className = "v-dialog-back";
    helpEl.innerHTML = `<div class="v-dialog shortcuts" role="dialog" aria-modal="true" aria-label="Keyboard shortcuts">
      <h3>Keyboard shortcuts</h3><dl>${SHORTCUTS.map(([k, d]) => `<dt><kbd>${esc(k)}</kbd></dt><dd>${esc(d)}</dd>`).join("")}</dl>
      <div class="v-dialog-actions"><button class="v-btn v-btn-primary" data-act="close">Got it</button></div></div>`;
    helpEl.addEventListener("click", (e) => { if (e.target === helpEl || e.target.dataset.act === "close") toggleHelp(false); });
    document.body.appendChild(helpEl);
    helpEl.querySelector("button").focus();
  }
  window.addEventListener("keydown", (e) => {
    if (["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement?.tagName)) return;
    if (e.key === "?") { e.preventDefault(); toggleHelp(); }
    else if (e.key === "Escape" && helpEl) toggleHelp(false);
    else if (e.key === "ArrowUp" && !e.ctrlKey) { e.preventDefault(); setVolume(state.userVolume + 0.05); }
    else if (e.key === "ArrowDown" && !e.ctrlKey) { e.preventDefault(); setVolume(state.userVolume - 0.05); }
  });

  // ---------- Small copy fixes ----------
  const title = document.getElementById("playerTitle");
  if (title && title.textContent.trim() === "Select a track") title.textContent = "Nothing playing";
  const artist = document.getElementById("playerArtist");
  if (artist && artist.textContent.trim() === "Velvet") artist.textContent = "Pick a song to start";

  // ---------- Radio button + remembered "keep playing" setting ----------
  document.getElementById("radioBtn")?.addEventListener("click", () => startRadio());
  document.querySelectorAll(".autoplay-btn").forEach(b => b.classList.toggle("active", state.autoplay));

  // ---------- Download liked songs automatically ----------
  const autoToggle = document.getElementById("autoDlToggle");
  const autoStatus = document.getElementById("autoDlStatus");
  const AUTO_HELP = "Songs you like are saved here in the background, so they start instantly and play offline.";
  let autoTimer = null, lastDone = null;
  function describeAuto(s) {
    if (!s.enabled) {
      return s.liked_not_downloaded
        ? `${AUTO_HELP} ${s.liked_not_downloaded} liked song${s.liked_not_downloaded === 1 ? " isn't" : "s aren't"} downloaded yet.`
        : AUTO_HELP;
    }
    if (s.current) return `Downloading "${s.current}"… ${s.queued} more waiting.`;
    if (s.queued) return `${s.queued} liked song${s.queued === 1 ? "" : "s"} waiting to download (one at a time, to stay gentle with YouTube).`;
    return s.liked_not_downloaded ? "On. Some liked songs couldn't be downloaded yet; Velvet will try again later." : "On. All your liked songs are downloaded.";
  }
  async function refreshAuto() {
    try {
      const st = await fetch("/api/auto-download").then(r => r.json());
      if (autoToggle) autoToggle.checked = st.enabled;
      if (autoStatus) autoStatus.textContent = describeAuto(st);
      if (lastDone !== null && st.done > lastDone && document.getElementById("view-downloads")?.classList.contains("active")) loadDownloads();
      lastDone = st.done;
      clearTimeout(autoTimer);
      if (st.enabled && (st.queued || st.current)) autoTimer = setTimeout(refreshAuto, 5000);
    } catch {}
  }
  autoToggle?.addEventListener("change", async () => {
    const res = await fetch("/api/auto-download", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ enabled: autoToggle.checked }) });
    const st = await res.json();
    toast(st.enabled ? (st.queued ? `Downloading ${st.queued} liked song${st.queued === 1 ? "" : "s"} in the background` : "Liked songs will now download automatically")
                     : "Automatic downloads are off");
    refreshAuto();
  });
  document.addEventListener("velvet:favorite", () => setTimeout(refreshAuto, 500));
  const origSwitch = window.switchView;
  window.switchView = function (name) { origSwitch(name); if (name === "downloads") refreshAuto(); };
  refreshAuto();

  markNowPlaying();
})();
