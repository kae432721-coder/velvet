const state = {
  lang: "All", // matches the "All" pill that starts selected
  queue: [],
  currentIndex: -1,
  currentTrack: null,
  favorites: new Set(),
  heroTracks: [],
  lyrics: [],
  plainLyrics: [],
  lyricsStatus: "idle", // idle | loading | done | error
  stageTab: "lyrics",
  activeLyricIdx: -1,
  fsMode: "lyrics",
  activePreset: localStorage.getItem("velvet_preset") || "dynamic",
  shuffle: false,
  repeat: "off", // off | all | one
  autoplay: localStorage.getItem("velvet_autoplay") !== "0",
  crossfade: parseInt(localStorage.getItem("velvet_crossfade") || "2", 10),
  userVolume: 1,
};

// Background colours. Each one is a velvet "light": a glow from the top-left, a second colour
// pooling bottom-right, and a deep base. Lightness stays low so ivory text keeps strong contrast.
const PRESETS = [
  { id: "dynamic", name: "Album colours", desc: "Follows the cover of the song playing", css: "radial-gradient(70% 60% at 20% 15%, oklch(30% 0.1 12) 0%, transparent 70%), linear-gradient(160deg, oklch(17% 0.05 8), oklch(9% 0.02 355))" },
  { id: "velvet-noir", name: "Claret", desc: "Deep wine red, the house colour", css: "radial-gradient(70% 60% at 20% 15%, oklch(33% 0.12 10) 0%, transparent 70%), radial-gradient(60% 50% at 85% 85%, oklch(24% 0.09 350) 0%, transparent 70%), linear-gradient(160deg, oklch(18% 0.06 5), oklch(10% 0.03 355))" },
  { id: "rani", name: "Rani pink", desc: "Magenta silk fading to plum", css: "radial-gradient(70% 60% at 20% 15%, oklch(34% 0.14 345) 0%, transparent 70%), radial-gradient(60% 50% at 85% 85%, oklch(24% 0.1 315) 0%, transparent 70%), linear-gradient(160deg, oklch(17% 0.06 335), oklch(9% 0.03 320))" },
  { id: "marigold", name: "Marigold", desc: "A saffron glow over dark maroon", css: "radial-gradient(65% 55% at 20% 15%, oklch(37% 0.11 62) 0%, transparent 70%), radial-gradient(60% 50% at 85% 85%, oklch(24% 0.09 22) 0%, transparent 70%), linear-gradient(160deg, oklch(17% 0.06 35), oklch(9% 0.03 20))" },
  { id: "emerald", name: "Emerald", desc: "Rich green velvet", css: "radial-gradient(70% 60% at 20% 15%, oklch(33% 0.09 162) 0%, transparent 70%), radial-gradient(60% 50% at 85% 85%, oklch(23% 0.07 185) 0%, transparent 70%), linear-gradient(160deg, oklch(16% 0.04 165), oklch(9% 0.02 175))" },
  { id: "peacock", name: "Peacock", desc: "Teal and blue, like a peacock feather", css: "radial-gradient(70% 60% at 20% 15%, oklch(34% 0.09 200) 0%, transparent 70%), radial-gradient(60% 50% at 85% 85%, oklch(26% 0.1 255) 0%, transparent 70%), linear-gradient(160deg, oklch(17% 0.05 215), oklch(9% 0.03 235))" },
  { id: "oceanic", name: "Sapphire", desc: "Deep sea blue", css: "radial-gradient(70% 60% at 20% 15%, oklch(31% 0.1 248) 0%, transparent 70%), radial-gradient(60% 50% at 85% 85%, oklch(22% 0.07 230) 0%, transparent 70%), linear-gradient(160deg, oklch(16% 0.05 245), oklch(8% 0.02 250))" },
  { id: "midnight", name: "Midnight", desc: "Ink blue with a violet edge", css: "radial-gradient(70% 60% at 20% 15%, oklch(30% 0.1 270) 0%, transparent 70%), radial-gradient(60% 50% at 85% 85%, oklch(25% 0.1 302) 0%, transparent 70%), linear-gradient(160deg, oklch(16% 0.05 265), oklch(9% 0.03 282))" },
  { id: "aurora", name: "Aurora", desc: "Teal and indigo lights", css: "radial-gradient(60% 55% at 15% 15%, oklch(33% 0.08 190) 0%, transparent 70%), radial-gradient(60% 55% at 85% 80%, oklch(27% 0.11 285) 0%, transparent 70%), linear-gradient(160deg, oklch(15% 0.04 220), oklch(9% 0.03 270))" },
  { id: "kohl", name: "Kohl", desc: "Soft charcoal, almost no colour", css: "radial-gradient(70% 60% at 20% 15%, oklch(27% 0.012 20) 0%, transparent 70%), linear-gradient(160deg, oklch(16% 0.008 20), oklch(8% 0.005 20))" },
];
// Presets that were removed map to their closest replacement, so a saved choice keeps working
const RETIRED_PRESETS = { crimson: "velvet-noir", rosewood: "velvet-noir", cyberplum: "rani", amber: "marigold" };
if (RETIRED_PRESETS[state.activePreset]) {
  state.activePreset = RETIRED_PRESETS[state.activePreset];
  try { localStorage.setItem("velvet_preset", state.activePreset); } catch {}
}

// --- Safety & artwork helpers ---
// Escape any text before putting it into innerHTML (search queries, track titles, lyrics, playlist names...).
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const FALLBACK_ART = "data:image/svg+xml;utf8," + encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" rx="6" fill="#1c1c22"/><path d="M27 43a6 6 0 1 1-2-4.5V21l15-4v19.5a6 6 0 1 1-2-4.5V22.4l-11 2.9z" fill="#55555f"/></svg>');
// Never return "" — an empty src makes the browser re-request the page and show a broken icon.
function artFor(t) {
  if (!t) return FALLBACK_ART;
  if (t.thumbnail) return t.thumbnail;
  if (String(t.id || "").startsWith("local_")) return `/api/local_cover/${encodeURIComponent(t.id)}`;
  return FALLBACK_ART;
}
// Any cover that fails to load falls back to the placeholder.
document.addEventListener("error", (e) => {
  const img = e.target;
  // Elements like the player cover get new src values over time, so check the src itself rather than a one-time flag
  if (img && img.tagName === "IMG" && img.src !== FALLBACK_ART) img.src = FALLBACK_ART;
}, true);

const audio = document.getElementById("audioEl");
let audioCtx, analyser, sourceNode, dataArray;

// Navigation
document.querySelectorAll(".nav-item").forEach(btn => btn.addEventListener("click", () => switchView(btn.dataset.view)));
function switchView(name) {
  document.querySelectorAll(".nav-item").forEach(b => b.classList.toggle("active", b.dataset.view === name));
  document.querySelectorAll(".view").forEach(v => v.classList.toggle("active", v.id === `view-${name}`));
  if (name === "library") loadLibrary();
  if (name === "downloads") loadDownloads();
}

// Gradient Engine
function renderPresets() {
  const grid = document.getElementById("presetGrid");
  grid.innerHTML = "";
  PRESETS.forEach(p => {
    const card = document.createElement("div");
    card.className = `preset-card ${state.activePreset === p.id ? "active" : ""}`;
    card.style.background = p.css;
    card.innerHTML = `<div class="preset-name">${p.name}</div><div class="preset-desc">${p.desc}</div>`;
    card.addEventListener("click", () => {
      state.activePreset = p.id;
      localStorage.setItem("velvet_preset", p.id);
      if (p.id === "dynamic" && state.currentTrack) applyDynamicHue(state.currentTrack.title, state.currentTrack.thumbnail);
      else applyGradientCSS(p.css);
      renderPresets();
    });
    grid.appendChild(card);
  });
}
function applyGradientCSS(css) { document.documentElement.style.setProperty("--fs-bg", css); if (typeof syncPipTheme === "function") syncPipTheme(css); }
function applyDynamicHue(seedText, thumbUrl = "") {
  const fallback = () => {
    let hash = 0;
    for (let i = 0; i < seedText.length; i++) hash = seedText.charCodeAt(i) + ((hash << 5) - hash);
    const hue = Math.abs(hash) % 360;
    applyGradientCSS(`radial-gradient(70% 60% at 20% 15%, oklch(31% 0.1 ${hue}) 0%, transparent 70%), radial-gradient(60% 50% at 85% 85%, oklch(23% 0.08 ${(hue + 30) % 360}) 0%, transparent 70%), linear-gradient(160deg, oklch(16% 0.05 ${hue}), oklch(9% 0.02 ${(hue + 20) % 360}))`);
  };

  if (!thumbUrl) { fallback(); return; }

  const img = new Image();
  img.crossOrigin = "anonymous";
  img.onload = () => {
    try {
      const c = document.createElement("canvas");
      c.width = 16; c.height = 16;
      const ctx = c.getContext("2d");
      ctx.drawImage(img, 0, 0, 16, 16);
      const data = ctx.getImageData(0, 0, 16, 16).data;
      let r = 0, g = 0, b = 0, count = 0;
      for (let i = 0; i < data.length; i += 4) {
        const lum = 0.299 * data[i] + 0.587 * data[i + 1] + 0.114 * data[i + 2];
        if (lum > 25 && lum < 230) {
          r += data[i]; g += data[i + 1]; b += data[i + 2]; count++;
        }
      }
      if (!count) { fallback(); return; }
      // Scale down brightness so white lyrics & UI always keep high contrast
      const r1 = Math.round((r / count) * 0.42);
      const g1 = Math.round((g / count) * 0.42);
      const b1 = Math.round((b / count) * 0.42);
      const r2 = Math.round(r1 * 0.35), g2 = Math.round(g1 * 0.35), b2 = Math.round(b1 * 0.35);
      applyGradientCSS(`radial-gradient(70% 60% at 20% 15%, rgb(${r1}, ${g1}, ${b1}) 0%, transparent 70%), radial-gradient(60% 50% at 85% 85%, rgb(${Math.round(r1 * 0.7)}, ${Math.round(g1 * 0.7)}, ${Math.round(b1 * 0.7)}) 0%, transparent 70%), linear-gradient(160deg, rgb(${r2}, ${g2}, ${b2}), #070507)`);
    } catch { fallback(); }
  };
  img.onerror = fallback;
  img.src = `/api/image-proxy?url=${encodeURIComponent(thumbUrl)}`;
}

document.getElementById("customAngle").addEventListener("input", (e) => document.getElementById("angleVal").textContent = e.target.value);
document.getElementById("applyCustomBtn").addEventListener("click", () => {
  const c1 = document.getElementById("customColor1").value;
  const c2 = document.getElementById("customColor2").value;
  const style = document.getElementById("customStyle").value;
  const angle = document.getElementById("customAngle").value;
  let css = `linear-gradient(in oklch ${angle}deg, ${c1} 0%, ${c2} 100%)`;
  if (style === "radial") css = `radial-gradient(in oklch circle at 25% 25%, ${c1} 0%, ${c2} 75%, #050505 100%)`;
  if (style === "mesh") css = `radial-gradient(in oklch at 20% 20%, ${c1} 0%, transparent 55%), radial-gradient(in oklch at 80% 80%, ${c1} 0%, ${c2} 65%, #050505 100%)`;
  state.activePreset = "custom";
  localStorage.setItem("velvet_preset", "custom");
  localStorage.setItem("velvet_custom_css", css);
  applyGradientCSS(css);
  renderPresets();
});
document.getElementById("grainToggle").addEventListener("change", (e) => document.getElementById("fsGrain").classList.toggle("hidden", !e.target.checked));

const cfSlider = document.getElementById("crossfadeSlider");
cfSlider.value = state.crossfade;
document.getElementById("crossfadeVal").textContent = state.crossfade;
cfSlider.addEventListener("input", (e) => {
  state.crossfade = parseInt(e.target.value, 10);
  document.getElementById("crossfadeVal").textContent = state.crossfade;
  localStorage.setItem("velvet_crossfade", state.crossfade);
});

function initTheme() {
  if (state.activePreset === "custom" && localStorage.getItem("velvet_custom_css")) {
    applyGradientCSS(localStorage.getItem("velvet_custom_css"));
  } else {
    applyGradientCSS((PRESETS.find(p => p.id === state.activePreset) || PRESETS[0]).css);
  }
  renderPresets();
}

// Home & Lists
document.querySelectorAll("#langPills .pill").forEach(pill => {
  pill.addEventListener("click", () => {
    document.querySelectorAll("#langPills .pill").forEach(p => p.classList.remove("active"));
    pill.classList.add("active");
    state.lang = pill.dataset.lang;
    loadHome(state.lang);
  });
});

let homeRequestId = 0;
async function loadHome(lang) {
  const reqId = ++homeRequestId;
  const res = await fetch(`/api/home?lang=${encodeURIComponent(lang)}`);
  const data = await res.json();
  if (reqId !== homeRequestId) return; // a newer language was picked meanwhile
  document.getElementById("heroTitle").textContent = data.hero.title;
  document.getElementById("heroSubtitle").textContent = data.hero.subtitle;
  state.heroTracks = data.hero.tracks;
  document.getElementById("heroArtCluster").innerHTML = data.hero.tracks.slice(0, 3).map(t => `<img src="${esc(artFor(t))}" alt="" />`).join("");

  const recentWrap = document.getElementById("recentShelfWrap");
  if (data.recent && data.recent.length) {
    recentWrap.classList.remove("hidden");
    renderCardRow(document.getElementById("recentRow"), data.recent);
  } else recentWrap.classList.add("hidden");

  const shelvesEl = document.getElementById("dynamicShelves");
  shelvesEl.innerHTML = "";
  data.shelves.forEach(shelf => {
    const div = document.createElement("div");
    div.className = "shelf";
    div.innerHTML = `<div class="shelf-header"><h2>${esc(shelf.title)}</h2></div><div class="card-row"></div>`;
    renderCardRow(div.querySelector(".card-row"), shelf.tracks);
    shelvesEl.appendChild(div);
  });
  if (typeof loadMadeForYou === "function") loadMadeForYou();
  lucide.createIcons();
}

// Let keyboard users Tab to a track and press Enter/Space to play it
function makeKeyboardPlayable(el, label) {
  el.tabIndex = 0;
  el.setAttribute("role", "button");
  el.setAttribute("aria-label", `Play ${label}`);
  el.addEventListener("keydown", (e) => {
    if (e.target !== el || (e.key !== "Enter" && e.key !== " ")) return;
    e.preventDefault(); e.stopPropagation(); el.click();
  });
}

function renderCardRow(container, tracks) {
  container.innerHTML = "";
  tracks.forEach((t, idx) => {
    const card = document.createElement("div");
    card.className = "track-card";
    card.dataset.trackId = t.id;
    card.innerHTML = `
      <div class="card-img-wrap">
        <img src="${esc(artFor(t))}" alt="" loading="lazy" />
        <div class="card-actions-overlay">
          <button class="card-dl-btn card-next-btn" data-tip="Play Next">
            <i data-lucide="list-start" style="width:14px;height:14px"></i>
          </button>
          <button class="card-dl-btn card-pl-btn" data-tip="Add to Playlist">
            <i data-lucide="plus" style="width:14px;height:14px"></i>
          </button>
          <button class="card-dl-btn ${t.downloaded ? "done" : ""}" data-tip="Download">
            <i data-lucide="${t.downloaded ? "check" : "download"}" style="width:14px;height:14px"></i>
          </button>
        </div>
      </div>
      <div class="card-title">${esc(t.title)}</div>
      <div class="card-artist">${esc(t.artist)}</div>
    `;
    card.addEventListener("click", (e) => { if (!e.target.closest(".card-dl-btn")) playFromList(tracks, idx); });
    makeKeyboardPlayable(card, `${t.title} by ${t.artist}`);
    attachHoverPrefetch(card, t);
    card.querySelector(".card-next-btn").addEventListener("click", (e) => { e.stopPropagation(); playNext(t); });
    card.querySelector(".card-pl-btn").addEventListener("click", (e) => { e.stopPropagation(); openPlaylistModal(t); });
    card.querySelector(".card-actions-overlay .card-dl-btn:last-child").addEventListener("click", (e) => { e.stopPropagation(); downloadTrack(t, e.currentTarget); });
    container.appendChild(card);
  });
}

function renderTrackList(container, tracks) {
  container.innerHTML = "";
  if (!tracks.length) { container.innerHTML = `<p class="muted">No tracks found.</p>`; return; }
  tracks.forEach((t, idx) => {
    const row = document.createElement("div");
    row.className = "track-row";
    row.dataset.trackId = t.id;
    row.innerHTML = `
      <img src="${esc(artFor(t))}" alt="" />
      <div class="row-meta"><div class="row-title">${esc(t.title)}</div><div class="row-artist">${esc(t.artist)}</div></div>
      <div class="row-actions">
        <button class="icon-btn like-row-btn ${state.favorites.has(t.id) ? "liked" : ""}" data-tip="${state.favorites.has(t.id) ? "Remove from Liked Songs" : "Add to Liked Songs"}"><i data-lucide="heart"></i></button>
        <button class="icon-btn next-row-btn" data-tip="Play Next"><i data-lucide="list-start"></i></button>
        <button class="icon-btn queue-row-btn" data-tip="Add to Queue"><i data-lucide="list-plus"></i></button>
        <button class="icon-btn pl-row-btn" data-tip="Add to Playlist"><i data-lucide="plus"></i></button>
        <button class="icon-btn dl-row-btn" data-tip="Download"><i data-lucide="${t.downloaded ? "check" : "download"}"></i></button>
      </div>
    `;
    row.addEventListener("click", (e) => { if (!e.target.closest(".row-actions")) playFromList(tracks, idx); });
    makeKeyboardPlayable(row, `${t.title} by ${t.artist}`);
    attachHoverPrefetch(row, t);
    row.querySelector(".like-row-btn").addEventListener("click", (e) => { e.stopPropagation(); toggleFavoriteFor(t); });
    row.querySelector(".next-row-btn").addEventListener("click", (e) => { e.stopPropagation(); playNext(t); });
    row.querySelector(".queue-row-btn").addEventListener("click", (e) => { e.stopPropagation(); addToQueue(t); });
    row.querySelector(".pl-row-btn").addEventListener("click", (e) => { e.stopPropagation(); openPlaylistModal(t); });
    row.querySelector(".dl-row-btn").addEventListener("click", (e) => { e.stopPropagation(); downloadTrack(t, e.currentTarget); });
    container.appendChild(row);
  });
  lucide.createIcons();
}

// Visualizer
let eqFilters = [], dryGain, wetGain, convolver;
const EQ_FREQS = [60, 230, 910, 3600, 14000];
const EQ_PRESETS = {
  flat: [0, 0, 0, 0, 0],
  bass: [7, 4, 0, 0, 1],
  vocal: [-2, 1, 4, 3, 1],
  latenight: [3, 1, -1, -2, -3],
  punchy: [5, 2, -1, 3, 5],
};

function createReverbImpulse(ctx, seconds = 2.4, decay = 2.5) {
  const rate = ctx.sampleRate, len = rate * seconds;
  const impulse = ctx.createBuffer(2, len, rate);
  for (let ch = 0; ch < 2; ch++) {
    const data = impulse.getChannelData(ch);
    for (let i = 0; i < len; i++) {
      data[i] = (Math.random() * 2 - 1) * Math.pow(1 - i / len, decay);
    }
  }
  return impulse;
}

function initVisualizer() {
  if (audioCtx) return;
  try {
    audioCtx = new (window.AudioContext || window.webkitAudioContext)();
    analyser = audioCtx.createAnalyser();
    analyser.fftSize = 64;
    sourceNode = audioCtx.createMediaElementSource(audio);

    // Build 5-band EQ chain
    eqFilters = EQ_FREQS.map((freq, i) => {
      const f = audioCtx.createBiquadFilter();
      f.type = i === 0 ? "lowshelf" : i === EQ_FREQS.length - 1 ? "highshelf" : "peaking";
      f.frequency.value = freq;
      f.Q.value = 1.0;
      f.gain.value = 0;
      return f;
    });

    let node = sourceNode;
    eqFilters.forEach(f => { node.connect(f); node = f; });

    // Dry + Wet Reverb split
    dryGain = audioCtx.createGain();
    wetGain = audioCtx.createGain();
    dryGain.gain.value = 1.0;
    wetGain.gain.value = 0.0;

    convolver = audioCtx.createConvolver();
    convolver.buffer = createReverbImpulse(audioCtx);

    node.connect(dryGain);
    node.connect(convolver);
    convolver.connect(wetGain);

    dryGain.connect(analyser);
    wetGain.connect(analyser);
    analyser.connect(audioCtx.destination);

    dataArray = new Uint8Array(analyser.frequencyBinCount);
    applyEQValues(getSavedEQ());
    if (document.getElementById("slowedReverbToggle")?.checked) setSlowedReverb(true);
    drawVisualizer();
  } catch (e) { console.warn("Audio engine init error:", e); }
}

function getSavedEQ() {
  try { return JSON.parse(localStorage.getItem("velvet_eq") || "[0,0,0,0,0]"); }
  catch { return [0, 0, 0, 0, 0]; }
}

function applyEQValues(vals) {
  localStorage.setItem("velvet_eq", JSON.stringify(vals));
  document.querySelectorAll(".eq-slider").forEach((s, i) => { s.value = vals[i] ?? 0; });
  eqFilters.forEach((f, i) => { f.gain.value = vals[i] ?? 0; });
}

function setSlowedReverb(enabled) {
  audio.preservesPitch = !enabled;
  audio.mozPreservesPitch = !enabled;
  audio.webkitPreservesPitch = !enabled;
  audio.playbackRate = enabled ? 0.85 : 1.0;
  if (wetGain && dryGain) {
    wetGain.gain.value = enabled ? 0.42 : 0.0;
    dryGain.gain.value = enabled ? 0.82 : 1.0;
  }
}
function drawVisualizer() {
  requestAnimationFrame(drawVisualizer);
  const canvas = document.getElementById("visualizerCanvas");
  if (!analyser || !canvas || document.getElementById("fsFocusMode").classList.contains("hidden")) return;
  const ctx = canvas.getContext("2d");
  analyser.getByteFrequencyData(dataArray);
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  const bars = 28, gap = 5, w = (canvas.width - gap * (bars - 1)) / bars;
  for (let i = 0; i < bars; i++) {
    const val = dataArray[i] / 255;
    const h = Math.max(4, val * canvas.height);
    ctx.fillStyle = `rgba(255, 255, 255, ${0.28 + val * 0.65})`;
    ctx.beginPath();
    ctx.roundRect(i * (w + gap), (canvas.height - h) / 2, w, h, 4);
    ctx.fill();
  }
}

// Media Session API (Hardware Media Keys)
function updateMediaSession(track) {
  if (!("mediaSession" in navigator)) return;
  navigator.mediaSession.metadata = new MediaMetadata({
    title: track.title,
    artist: track.artist,
    album: track.album || "Velvet",
    artwork: track.thumbnail ? [{ src: track.thumbnail, sizes: "512x512", type: "image/jpeg" }] : [],
  });
  navigator.mediaSession.setActionHandler("play", () => audio.play());
  navigator.mediaSession.setActionHandler("pause", () => audio.pause());
  navigator.mediaSession.setActionHandler("previoustrack", prevTrack);
  navigator.mediaSession.setActionHandler("nexttrack", nextTrack);
}

// Playback, Repeat, Shuffle, Autoplay & Crossfade
function playFromList(list, index) {
  state.queue = [...list];
  state.currentIndex = index;
  playTrack(state.queue[state.currentIndex]);
  renderQueue();
}

async function playTrack(track) {
  if (!track) return;
  initVisualizer();
  if (audioCtx && audioCtx.state === "suspended") audioCtx.resume();
  state.currentTrack = track;
  if (typeof playedSessionIds !== "undefined") playedSessionIds.add(track.id);
  audio.src = `/api/stream/${encodeURIComponent(track.id)}?t=${Date.now()}`;
  audio.volume = state.crossfade > 0 ? 0.1 : state.userVolume;
  audio.play().catch(console.error);

  resetProgressUI();
  document.title = `${track.title} · ${track.artist} — Velvet`;
  document.getElementById("playerTitle").textContent = track.title;
  document.getElementById("playerArtist").textContent = track.artist;
  const thumb = document.getElementById("playerThumb");
  const art = artFor(track);
  thumb.src = art;
  thumb.classList.toggle("hidden", art === FALLBACK_ART);

  ["fsLyricsTitle", "fsFocusTitle"].forEach(id => document.getElementById(id).textContent = track.title);
  ["fsLyricsArtist", "fsFocusArtist"].forEach(id => document.getElementById(id).textContent = track.artist);
  ["fsLyricsArt", "fsFocusArt"].forEach(id => document.getElementById(id).src = art);

  if (state.activePreset === "dynamic") applyDynamicHue(track.title, track.thumbnail);
  updateFavIcon();
  updateMediaSession(track);
  loadLyrics(track);
  if (typeof syncPipTrack === "function") syncPipTrack();
  fetch("/api/history", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(track) });
  // Once this track is playing, ask the server to get the next one ready so skipping is instant
  clearTimeout(prefetchTimer);
  prefetchTimer = setTimeout(prefetchNextTrack, 3000);
  maybeExtendQueue();
}

// Song radio: keep the current song playing and line up similar songs after it
async function startRadio(track = state.currentTrack) {
  if (!track) return;
  const notify = typeof toast === "function" ? toast : () => {};
  notify(`Finding songs like "${track.title}"…`);
  const params = new URLSearchParams({ title: track.title || "", artist: track.artist || "", limit: "30" });
  try {
    const res = await fetch(`/api/radio/${encodeURIComponent(track.id)}?${params}`);
    const data = await res.json();
    if (!res.ok || !data.tracks?.length) throw new Error(data.detail || "No similar songs found");
    if (state.currentTrack?.id === track.id) {
      state.queue = [track, ...data.tracks];
      state.currentIndex = 0;
      renderQueue();
    } else {
      playFromList([track, ...data.tracks], 0);
    }
    notify(`Radio: ${data.tracks.length} songs like "${track.title}" are up next`);
  } catch (err) {
    notify(`Couldn't start radio: ${err.message}`, { type: "error" });
  }
}

// Hovering a track for a moment (or focusing it with the keyboard) gets it ready on the server,
// so the click usually starts playback straight away.
const requestedPrefetch = new Set();
function prefetchTrack(t) {
  if (!t || !t.id || t.downloaded || String(t.id).startsWith("local_") || requestedPrefetch.has(t.id)) return;
  requestedPrefetch.add(t.id);
  fetch(`/api/prefetch/${encodeURIComponent(t.id)}`, { method: "POST" }).catch(() => requestedPrefetch.delete(t.id));
}
function attachHoverPrefetch(el, t) {
  let timer;
  const start = () => { clearTimeout(timer); timer = setTimeout(() => prefetchTrack(t), 350); };
  const cancel = () => clearTimeout(timer);
  el.addEventListener("mouseenter", start);
  el.addEventListener("mouseleave", cancel);
  el.addEventListener("focus", start);
  el.addEventListener("blur", cancel);
}

let prefetchTimer;
function prefetchNextTrack() {
  if (state.shuffle || state.repeat === "one") return; // next track isn't predictable
  const next = state.queue[state.currentIndex + 1];
  prefetchTrack(next);
}

// Endless listening: when the queue is about to run out, add songs similar to the one playing
// (YouTube Music's own "radio" recommendations). Runs early, so the next song is already there.
let extendingQueue = null;
function extendQueue({ quiet = false } = {}) {
  if (extendingQueue) return extendingQueue;
  const seed = state.currentTrack;
  if (!seed) return Promise.resolve(0);
  const params = new URLSearchParams({ title: seed.title || "", artist: seed.artist || "", limit: "25" });
  extendingQueue = fetch(`/api/radio/${encodeURIComponent(seed.id)}?${params}`)
    .then(r => (r.ok ? r.json() : { tracks: [] }))
    .then(data => {
      const inQueue = new Set(state.queue.map(t => t.id));
      const fresh = (data.tracks || []).filter(t => !inQueue.has(t.id) && !playedSessionIds.has(t.id)).slice(0, 10);
      if (fresh.length) {
        state.queue.push(...fresh);
        renderQueue();
        if (!quiet && typeof toast === "function") toast(`Added ${fresh.length} songs like "${seed.title}" to Up next`);
      }
      return fresh.length;
    })
    .catch(() => 0)
    .finally(() => { extendingQueue = null; });
  return extendingQueue;
}
function maybeExtendQueue() {
  if (!state.autoplay || state.repeat !== "off") return;
  const remaining = state.queue.length - state.currentIndex - 1;
  if (remaining <= 2) extendQueue();
}

function togglePlay() { if (audio.src) audio.paused ? audio.play() : audio.pause(); }
function nextTrack() {
  if (!state.queue.length) return;
  if (state.repeat === "one") { audio.currentTime = 0; audio.play(); return; }
  if (state.shuffle && state.queue.length > 1) {
    let next;
    do { next = Math.floor(Math.random() * state.queue.length); } while (next === state.currentIndex);
    state.currentIndex = next;
    playTrack(state.queue[state.currentIndex]);
    return;
  }
  if (state.currentIndex + 1 < state.queue.length) {
    state.currentIndex++;
    playTrack(state.queue[state.currentIndex]);
  } else if (state.repeat === "all") {
    state.currentIndex = 0;
    playTrack(state.queue[0]);
  } else if (state.autoplay) {
    // queue finished: keep the music going with similar songs
    extendQueue().then(added => {
      if (added && state.currentIndex + 1 < state.queue.length) { state.currentIndex++; playTrack(state.queue[state.currentIndex]); }
      else if (typeof showPlaylistEndPrompt === "function") showPlaylistEndPrompt();
    });
  } else { if (typeof showPlaylistEndPrompt === "function") showPlaylistEndPrompt(); }
}
function prevTrack() {
  if (audio.currentTime > 3) { audio.currentTime = 0; return; }
  if (state.currentIndex > 0) { state.currentIndex--; playTrack(state.queue[state.currentIndex]); }
}

// Repeat / Shuffle / Autoplay Toggles
function cycleRepeat() {
  state.repeat = state.repeat === "off" ? "all" : state.repeat === "all" ? "one" : "off";
  document.querySelectorAll(".repeat-btn").forEach(btn => {
    btn.classList.toggle("active", state.repeat !== "off");
    btn.innerHTML = `<i data-lucide="${state.repeat === "one" ? "repeat-1" : "repeat"}"></i>`;
  });
  lucide.createIcons();
}
function toggleShuffle() {
  state.shuffle = !state.shuffle;
  document.querySelectorAll(".shuffle-btn").forEach(b => b.classList.toggle("active", state.shuffle));
}
function toggleAutoplay() {
  state.autoplay = !state.autoplay;
  try { localStorage.setItem("velvet_autoplay", state.autoplay ? "1" : "0"); } catch {}
  document.querySelectorAll(".autoplay-btn").forEach(b => b.classList.toggle("active", state.autoplay));
  if (typeof toast === "function") toast(state.autoplay ? "Keep playing is on: similar songs follow when Up next runs out" : "Keep playing is off: music stops at the end of Up next");
  if (state.autoplay) maybeExtendQueue();
}
document.querySelectorAll(".repeat-btn").forEach(b => b.addEventListener("click", cycleRepeat));
document.querySelectorAll(".shuffle-btn").forEach(b => b.addEventListener("click", toggleShuffle));
document.querySelectorAll(".autoplay-btn").forEach(b => b.addEventListener("click", toggleAutoplay));

// Synced Lyrics
function parseLRC(lrc) {
  const lines = [];
  for (const raw of lrc.split("\n")) {
    const m = raw.match(/\[(\d+):(\d+(?:\.\d+)?)\](.*)/);
    if (m && m[3].trim()) lines.push({ time: parseInt(m[1], 10) * 60 + parseFloat(m[2]), text: m[3].trim() });
  }
  return lines;
}
let lyricsRequestId = 0;
async function loadLyrics(track) {
  const container = document.getElementById("lyricsContainer");
  container.innerHTML = `<p class="lyric-line active">Loading lyrics...</p>`;
  state.lyrics = []; state.plainLyrics = []; state.activeLyricIdx = -1; state.lyricsStatus = "loading";
  const reqId = ++lyricsRequestId;
  renderStageLyrics();
  try {
    const res = await fetch(`/api/lyrics?title=${encodeURIComponent(track.title)}&artist=${encodeURIComponent(track.artist)}&track_id=${encodeURIComponent(track.id || "")}`);
    const data = await res.json();
    if (reqId !== lyricsRequestId) return; // user already skipped to another track
    state.lyricsStatus = "done";
    if (data.synced && data.lyrics) {
      state.lyrics = parseLRC(data.lyrics);
      container.innerHTML = "";
      state.lyrics.forEach((line, i) => {
        const p = document.createElement("p");
        p.className = "lyric-line"; p.textContent = line.text;
        p.addEventListener("click", () => { audio.currentTime = line.time; });
        container.appendChild(p);
      });
    } else if (data.plain) {
      state.plainLyrics = data.plain.split("\n").map(l => l.trim()).filter(Boolean);
      container.innerHTML = data.plain.split("\n").map(l => `<p class="lyric-line active" style="opacity:0.85;font-size:1.5rem">${esc(l)}</p>`).join("");
    } else container.innerHTML = `<p class="lyric-line active">No lyrics found for this track.</p>`;
  } catch {
    if (reqId !== lyricsRequestId) return;
    state.lyricsStatus = "error";
    container.innerHTML = `<p class="lyric-line active">Could not load lyrics.</p>`;
  }
  document.dispatchEvent(new Event("velvet:lyrics"));
  renderStageLyrics();
  if (typeof syncPipLyrics === "function") syncPipLyrics();
}
// Small 3-line lyrics view in the right-hand player panel
function renderStageLyrics() {
  const box = document.getElementById("stageLyricsBox");
  if (!box || state.stageTab === "queue") return;
  const lines = (a, b, c, activeIdx = 1) =>
    [a, b, c].map((txt, i) => `<div class="lyr${i === activeIdx ? " active" : ""}">${esc(txt)}</div>`).join("");
  if (!state.currentTrack) {
    box.innerHTML = lines("Play any track to sync lyrics", "Velvet Live Stage", "Press F for fullscreen lyrics");
  } else if (state.lyricsStatus === "loading") {
    box.innerHTML = lines("", "Loading lyrics…", "");
  } else if (state.lyrics.length) {
    const i = Math.max(state.activeLyricIdx, 0);
    // Before the first line starts, show the opening lines without highlighting
    const active = state.activeLyricIdx < 0 ? -1 : 1;
    if (state.activeLyricIdx < 0) box.innerHTML = lines("", state.lyrics[0]?.text || "", state.lyrics[1]?.text || "", active);
    else box.innerHTML = lines(state.lyrics[i - 1]?.text || "", state.lyrics[i]?.text || "", state.lyrics[i + 1]?.text || "");
  } else if (state.plainLyrics.length) {
    box.innerHTML = lines(state.plainLyrics[0] || "", state.plainLyrics[1] || "", state.plainLyrics[2] || "", 0);
  } else {
    box.innerHTML = lines("", state.lyricsStatus === "error" ? "Couldn't load lyrics" : "No lyrics for this track", "Press F for fullscreen view");
  }
}

function updateActiveLyric(t) {
  if (!state.lyrics.length) return;
  let idx = -1;
  for (let i = 0; i < state.lyrics.length; i++) { if (t >= state.lyrics[i].time) idx = i; else break; }
  if (idx !== state.activeLyricIdx) {
    state.activeLyricIdx = idx;
    const nodes = document.querySelectorAll("#lyricsContainer .lyric-line");
    nodes.forEach((n, i) => n.classList.toggle("active", i === idx));
    if (idx >= 0 && nodes[idx]) nodes[idx].scrollIntoView({ behavior: "smooth", block: "center" });
  }
}

// Player Events & Crossfade Ramp
document.getElementById("heroPlayBtn").addEventListener("click", () => { if (state.heroTracks.length) playFromList(state.heroTracks, 0); });
document.getElementById("playPauseBtn").addEventListener("click", togglePlay);
document.getElementById("nextBtn").addEventListener("click", nextTrack);
document.getElementById("prevBtn").addEventListener("click", prevTrack);
document.querySelectorAll(".fs-play").forEach(b => b.addEventListener("click", togglePlay));
document.querySelectorAll(".fs-next").forEach(b => b.addEventListener("click", nextTrack));
document.querySelectorAll(".fs-prev").forEach(b => b.addEventListener("click", prevTrack));

function setPlayIcons(playing) {
  const icon = `<i data-lucide="${playing ? "pause" : "play"}"></i>`;
  document.getElementById("playPauseBtn").innerHTML = icon;
  document.querySelectorAll(".fs-play").forEach(b => b.innerHTML = icon);
  lucide.createIcons();
}
audio.addEventListener("play", () => setPlayIcons(true));
audio.addEventListener("pause", () => setPlayIcons(false));
audio.addEventListener("ended", nextTrack);

audio.addEventListener("timeupdate", () => {
  if (!audio.duration) return;
  const pct = (audio.currentTime / audio.duration) * 100;
  document.getElementById("progressFill").style.width = `${pct}%`;
  document.getElementById("fsFill1").style.width = `${pct}%`;
  document.getElementById("fsFill2").style.width = `${pct}%`;
  document.getElementById("timeDisplay").textContent = `${fmt(audio.currentTime)} / ${fmt(audio.duration)}`;
  ["fsCur1", "fsCur2"].forEach(id => document.getElementById(id).textContent = fmt(audio.currentTime));
  ["fsDur1", "fsDur2"].forEach(id => document.getElementById(id).textContent = fmt(audio.duration));
  updateActiveLyric(audio.currentTime);

  // Smooth Crossfade fade-in / fade-out
  if (state.crossfade > 0 && !audio.muted) {
    const rem = audio.duration - audio.currentTime;
    if (audio.currentTime < state.crossfade) {
      audio.volume = Math.min(state.userVolume, (audio.currentTime / state.crossfade) * state.userVolume);
    } else if (rem < state.crossfade) {
      audio.volume = Math.max(0.05, (rem / state.crossfade) * state.userVolume);
    } else {
      audio.volume = state.userVolume;
    }
  }
});

["progressTrack", "fsProgress1", "fsProgress2"].forEach(id => {
  document.getElementById(id).addEventListener("click", (e) => {
    if (!audio.duration) return;
    const rect = e.currentTarget.getBoundingClientRect();
    audio.currentTime = ((e.clientX - rect.left) / rect.width) * audio.duration;
  });
});
document.getElementById("fsVolume").addEventListener("input", (e) => {
  state.userVolume = parseFloat(e.target.value);
  audio.volume = state.userVolume;
});
function fmt(s) {
  if (!isFinite(s) || s < 0) return "0:00";
  return `${Math.floor(s / 60)}:${Math.floor(s % 60).toString().padStart(2, "0")}`;
}
function resetProgressUI(duration = 0) {
  ["progressFill", "fsFill1", "fsFill2"].forEach(id => { const el = document.getElementById(id); if (el) el.style.width = "0%"; });
  const dur = duration ? fmt(duration) : "--:--";
  document.getElementById("timeDisplay").textContent = `0:00 / ${dur}`;
  ["fsCur1", "fsCur2"].forEach(id => { const el = document.getElementById(id); if (el) el.textContent = "0:00"; });
  ["fsDur1", "fsDur2"].forEach(id => { const el = document.getElementById(id); if (el) el.textContent = dur; });
}
audio.addEventListener("loadedmetadata", () => {
  if (audio.currentTime < 0.5) resetProgressUI(audio.duration);
});

// Fullscreen Toggle & Mode Switch
const fsOverlay = document.getElementById("fullscreenOverlay");
function enterTrueFullscreen() {
  fsOverlay.classList.remove("hidden");
  if (!document.fullscreenElement) {
    document.documentElement.requestFullscreen().catch(() => {});
  }
}
function exitTrueFullscreen() {
  fsOverlay.classList.add("hidden");
  if (document.fullscreenElement) {
    document.exitFullscreen().catch(() => {});
  }
}
function toggleTrueFullscreen() {
  fsOverlay.classList.contains("hidden") ? enterTrueFullscreen() : exitTrueFullscreen();
}
document.getElementById("fullscreenBtn").addEventListener("click", enterTrueFullscreen);
document.getElementById("fsCloseBtn").addEventListener("click", exitTrueFullscreen);
document.addEventListener("fullscreenchange", () => {
  if (!document.fullscreenElement) fsOverlay.classList.add("hidden");
});
function setFsMode(mode) {
  state.fsMode = mode;
  document.querySelectorAll(".fs-mode-btn").forEach(b => b.classList.toggle("active", b.dataset.fsmode === mode));
  document.getElementById("fsLyricsMode").classList.toggle("hidden", mode !== "lyrics");
  document.getElementById("fsFocusMode").classList.toggle("hidden", mode !== "focus");
}
document.querySelectorAll(".fs-mode-btn").forEach(btn => btn.addEventListener("click", () => setFsMode(btn.dataset.fsmode)));

// Downloads, Favorites, Queue, Search
async function downloadTrack(track, btnEl) {
  if (btnEl) btnEl.style.opacity = "0.4";
  const notify = typeof toast === "function" ? toast : () => {};
  notify(`Downloading "${track.title}"…`);
  const params = new URLSearchParams({ title: track.title, artist: track.artist, album: track.album || "", duration: track.duration || 0, thumbnail: track.thumbnail || "" });
  try {
    const res = await fetch(`/api/download/${encodeURIComponent(track.id)}?${params}`, { method: "POST" });
    if (!res.ok) throw new Error(await res.text());
    if (btnEl) {
      btnEl.style.opacity = "1"; btnEl.classList.add("done");
      btnEl.innerHTML = `<i data-lucide="check" style="width:15px;height:15px"></i>`;
      lucide.createIcons();
    }
    notify(`Downloaded "${track.title}" — it now plays instantly, even offline`);
    // Also trigger browser download so it saves to Windows Downloads
    const a = document.createElement("a");
    a.href = `/api/download-file/${encodeURIComponent(track.id)}`;
    a.download = "";
    document.body.appendChild(a);
    a.click();
    a.remove();
  } catch (err) {
    if (btnEl) btnEl.style.opacity = "1";
    notify(`Download failed: ${err.message}`, { type: "error" });
  }
}
document.getElementById("barDownloadBtn").addEventListener("click", () => { if (state.currentTrack) downloadTrack(state.currentTrack, document.getElementById("barDownloadBtn")); });
async function loadDownloads() {
  const res = await fetch("/api/downloads");
  const data = await res.json();
  const container = document.getElementById("downloadsList");
  const tracks = data.downloads.map(d => ({ ...d, downloaded: true }));
  container.innerHTML = "";
  if (!tracks.length) { container.innerHTML = `<p class="muted">No downloaded tracks yet.</p>`; return; }
  tracks.forEach((t, idx) => {
    const row = document.createElement("div");
    row.className = "track-row";
    row.innerHTML = `
      <img src="${esc(artFor(t))}" alt="" />
      <div class="row-meta"><div class="row-title">${esc(t.title)}</div><div class="row-artist">${esc(t.artist)}</div></div>
      <div class="row-actions">
        <button class="icon-btn reveal-dl-btn" data-tip="Show in folder"><i data-lucide="folder-open"></i></button>
        <button class="icon-btn del-dl-btn" data-tip="Delete file" style="color:#f87171"><i data-lucide="trash-2"></i></button>
      </div>
    `;
    row.addEventListener("click", (e) => { if (!e.target.closest(".row-actions")) playFromList(tracks, idx); });
    row.querySelector(".reveal-dl-btn").addEventListener("click", (e) => { e.stopPropagation(); openMusicFolder(t.id); });
    row.querySelector(".del-dl-btn").addEventListener("click", async (e) => {
      e.stopPropagation();
      if (!(await confirmDialog(`Delete "${t.title}" from your computer?`, "This removes the audio file and can't be undone.", "Delete file"))) return;
      await fetch(`/api/downloads/${encodeURIComponent(t.id)}`, { method: "DELETE" });
      loadDownloads();
    });
    container.appendChild(row);
  });
  lucide.createIcons();
}
// Show where downloads are saved and open them in File Explorer
async function openMusicFolder(trackId) {
  const notify = typeof toast === "function" ? toast : () => {};
  try {
    const res = await fetch(`/api/open-folder${trackId ? `?track_id=${encodeURIComponent(trackId)}` : ""}`, { method: "POST" });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Couldn't open the folder");
    notify(trackId ? "Opened the song's folder in File Explorer" : "Opened your downloads folder");
  } catch (err) {
    notify(`${err.message}. You can paste the path into File Explorer instead.`, { type: "error" });
  }
}
fetch("/api/health").then(r => r.json()).then(h => {
  if (h.music_dir) document.getElementById("musicDirPath").textContent = h.music_dir;
}).catch(() => {});
document.getElementById("openMusicDirBtn")?.addEventListener("click", () => openMusicFolder());
document.getElementById("copyMusicDirBtn")?.addEventListener("click", async () => {
  const path = document.getElementById("musicDirPath").textContent;
  try { await navigator.clipboard.writeText(path); toast("Path copied. Paste it into File Explorer's address bar"); }
  catch { toast(`Copy this path: ${path}`); }
});

document.getElementById("shuffleDownloadsBtn").addEventListener("click", async () => {
  const res = await fetch("/api/downloads");
  const data = await res.json();
  if (data.downloads.length) playFromList(data.downloads.sort(() => Math.random() - 0.5), 0);
});
async function loadLibrary() {
  const res = await fetch("/api/favorites");
  const data = await res.json();
  state.favorites = new Set(data.favorites.map(f => f.id));
  renderTrackList(document.getElementById("libraryList"), data.favorites);
  updateFavIcon();
}
function updateFavIcon() {
  const active = state.currentTrack && state.favorites.has(state.currentTrack.id);
  document.querySelectorAll(".fav-btn").forEach(b => b.classList.toggle("active", !!active));
}
async function toggleFavoriteFor(track) {
  if (!track) return;
  const res = await fetch("/api/favorites/toggle", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(track) });
  const data = await res.json();
  data.favorited ? state.favorites.add(track.id) : state.favorites.delete(track.id);
  updateFavIcon();
  document.querySelectorAll(`.track-row[data-track-id="${CSS.escape(track.id)}"] .like-row-btn`).forEach(b => {
    b.classList.toggle("liked", data.favorited);
    b.dataset.tip = data.favorited ? "Remove from Liked Songs" : "Add to Liked Songs";
    b.setAttribute("aria-label", b.dataset.tip);
  });
  // unliking inside Liked Songs removes the row
  if (!data.favorited && document.getElementById("view-library")?.classList.contains("active")) {
    document.querySelector(`#libraryList .track-row[data-track-id="${CSS.escape(track.id)}"]`)?.remove();
  }
  document.dispatchEvent(new CustomEvent("velvet:favorite", { detail: { track, favorited: data.favorited } }));
  return data.favorited;
}

async function toggleFavorite() {
  if (!state.currentTrack) return;
  return toggleFavoriteFor(state.currentTrack);
}
document.querySelectorAll(".fav-btn").forEach(b => b.addEventListener("click", toggleFavorite));

document.getElementById("queueToggleBtn").addEventListener("click", () => document.getElementById("queueDrawer").classList.toggle("hidden"));
document.getElementById("closeQueueBtn").addEventListener("click", () => document.getElementById("queueDrawer").classList.add("hidden"));

let searchTimer;
async function doSearch(q, container, source = "ytm") {
  if (!q.trim()) { container.innerHTML = ""; return; }
  container.innerHTML = `<p class="muted" style="padding:12px">Searching "${esc(q)}"...</p>`;
  try {
    const res = await fetch(`/api/search?q=${encodeURIComponent(q)}&source=${source}&limit=15`);
    const data = await res.json();
    renderTrackList(container, data.results || []);
  } catch (err) { container.innerHTML = `<p class="muted" style="padding:12px">Search failed: ${esc(err.message)}</p>`; }
}
const searchInput = document.getElementById("searchInput");
const sourceSelect = document.getElementById("sourceSelect");
searchInput.addEventListener("input", (e) => { clearTimeout(searchTimer); searchTimer = setTimeout(() => doSearch(e.target.value, document.getElementById("searchResults"), sourceSelect.value), 350); });
searchInput.addEventListener("keydown", (e) => { if (e.key === "Enter") { clearTimeout(searchTimer); doSearch(searchInput.value, document.getElementById("searchResults"), sourceSelect.value); } });
sourceSelect.addEventListener("change", () => { if (searchInput.value.trim()) doSearch(searchInput.value, document.getElementById("searchResults"), sourceSelect.value); });

const cmdModal = document.getElementById("cmdModal");
const cmdInput = document.getElementById("cmdInput");
document.getElementById("openSearchBtn").addEventListener("click", () => { cmdModal.classList.remove("hidden"); cmdInput.focus(); });
cmdModal.addEventListener("click", (e) => { if (e.target === cmdModal) cmdModal.classList.add("hidden"); });
cmdInput.addEventListener("input", (e) => { clearTimeout(searchTimer); searchTimer = setTimeout(() => doSearch(e.target.value, document.getElementById("cmdResults"), "ytm"), 300); });
cmdInput.addEventListener("keydown", (e) => { if (e.key === "Enter") { clearTimeout(searchTimer); doSearch(cmdInput.value, document.getElementById("cmdResults"), "ytm"); } });

// Global Keyboard Shortcuts
window.addEventListener("keydown", (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
    e.preventDefault(); cmdModal.classList.toggle("hidden"); if (!cmdModal.classList.contains("hidden")) cmdInput.focus(); return;
  }
  if (e.key === "Escape") { cmdModal.classList.add("hidden"); exitTrueFullscreen(); return; }
  if (["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement.tagName)) return;

  const k = e.key.toLowerCase();
  if (k === " ") { e.preventDefault(); togglePlay(); }
  else if (e.key === "ArrowRight") { audio.currentTime = Math.min(audio.duration || 0, audio.currentTime + 5); }
  else if (e.key === "ArrowLeft") { audio.currentTime = Math.max(0, audio.currentTime - 5); }
  else if (k === "f") { toggleTrueFullscreen(); }
  else if (k === "l") { fsOverlay.classList.remove("hidden"); setFsMode(state.fsMode === "lyrics" ? "focus" : "lyrics"); }
  else if (k === "m") { audio.muted = !audio.muted; }
  else if (k === "r") { cycleRepeat(); }
  else if (k === "s") { toggleShuffle(); }
  else if (k === "p") { togglePiP(); }
});

// Init
lucide.createIcons();
initTheme();
loadLibrary();
loadHome(state.lang);


// Auto-upgrade all button titles into instant custom tooltips
function initTooltips() {
  const defaultTips = {
    openSearchBtn: "Quick Search (Ctrl+K)",
    queueToggleBtn: "Toggle Up Next Queue",
    closeQueueBtn: "Close Queue",
    fullscreenBtn: "Enter Fullscreen (F)",
    fsCloseBtn: "Exit Fullscreen (Esc)",
    barDownloadBtn: "Download Track",
    favBtn: "Add / Remove Liked Songs",
  };
  Object.entries(defaultTips).forEach(([id, tip]) => {
    const el = document.getElementById(id);
    if (el && !el.dataset.tip) el.setAttribute("data-tip", tip);
  });
  document.querySelectorAll("button[title]").forEach(btn => {
    btn.setAttribute("data-tip", btn.getAttribute("title"));
    btn.removeAttribute("title");
  });
}
initTooltips();

// Screen readers can't read data-tip, so mirror it into aria-label on every icon button (including ones rendered later)
function labelIconButtons(root = document) {
  root.querySelectorAll("button[data-tip]:not([aria-label])").forEach(b => b.setAttribute("aria-label", b.dataset.tip));
}
labelIconButtons();
new MutationObserver(() => labelIconButtons()).observe(document.body, { childList: true, subtree: true });


// --- PART 1: PLAY NEXT, QUEUE REORDER, PLAYLISTS & STATS ---
function playNext(track) {
  if (!state.queue.length || state.currentIndex < 0) {
    playFromList([track], 0);
    return;
  }
  state.queue.splice(state.currentIndex + 1, 0, track);
  renderQueue();
}

function addToQueue(track) {
  if (!state.queue.length) {
    playFromList([track], 0);
    return;
  }
  state.queue.push(track);
  renderQueue();
}

function renderQueue() {
  const container = document.getElementById("queueList");
  container.innerHTML = "";
  if (!state.queue.length) { container.innerHTML = `<p class="muted">Queue is empty.</p>`; return; }
  state.queue.forEach((t, idx) => {
    const row = document.createElement("div");
    row.className = "track-row";
    const isCurrent = idx === state.currentIndex;
    if (isCurrent) row.classList.add("is-current");
    row.dataset.trackId = t.id;
    row.innerHTML = `
      <img src="${esc(artFor(t))}" alt="" />
      <div class="row-meta">${isCurrent ? `<div class="q-now">Now playing</div>` : ""}<div class="row-title">${esc(t.title)}</div><div class="row-artist">${esc(t.artist)}</div></div>
      <div class="row-actions">
        <button class="icon-btn q-up" data-tip="Move Up" ${idx === 0 ? "disabled" : ""}><i data-lucide="chevron-up" style="width:15px;height:15px"></i></button>
        <button class="icon-btn q-down" data-tip="Move Down" ${idx === state.queue.length - 1 ? "disabled" : ""}><i data-lucide="chevron-down" style="width:15px;height:15px"></i></button>
        <button class="icon-btn q-rm" data-tip="Remove"><i data-lucide="x" style="width:15px;height:15px"></i></button>
      </div>
    `;
    row.addEventListener("click", (e) => {
      if (e.target.closest(".row-actions")) return;
      state.currentIndex = idx;
      playTrack(state.queue[idx]);
      renderQueue();
    });
    row.querySelector(".q-up").addEventListener("click", (e) => {
      e.stopPropagation();
      if (idx <= 0) return;
      [state.queue[idx - 1], state.queue[idx]] = [state.queue[idx], state.queue[idx - 1]];
      if (state.currentIndex === idx) state.currentIndex--;
      else if (state.currentIndex === idx - 1) state.currentIndex++;
      renderQueue();
    });
    row.querySelector(".q-down").addEventListener("click", (e) => {
      e.stopPropagation();
      if (idx >= state.queue.length - 1) return;
      [state.queue[idx + 1], state.queue[idx]] = [state.queue[idx], state.queue[idx + 1]];
      if (state.currentIndex === idx) state.currentIndex++;
      else if (state.currentIndex === idx + 1) state.currentIndex--;
      renderQueue();
    });
    row.querySelector(".q-rm").addEventListener("click", (e) => {
      e.stopPropagation();
      state.queue.splice(idx, 1);
      if (idx < state.currentIndex) state.currentIndex--;
      renderQueue();
    });
    container.appendChild(row);
  });
  lucide.createIcons();
}

// Library Sub-tabs
let activePlaylistId = null;
let pendingTrackForPl = null;

document.querySelectorAll("#libSubTabs .pill").forEach(btn => {
  btn.addEventListener("click", () => {
    const tab = btn.dataset.libtab;
    document.querySelectorAll("#libSubTabs .pill").forEach(b => b.classList.toggle("active", b === btn));
    document.querySelectorAll(".lib-pane").forEach(pane => pane.classList.toggle("hidden", pane.id !== `lib-${tab}`));
    document.getElementById("playlistActions").classList.toggle("hidden", tab !== "playlists");
    if (tab === "playlists") loadPlaylists();
    if (tab === "stats") loadStats();
  });
});

document.getElementById("newPlaylistBtn").addEventListener("click", async () => {
  const name = await askText("New playlist", "Playlist name", "Create");
  if (!name || !name.trim()) return;
  await fetch("/api/playlists", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name: name.trim() }) });
  loadPlaylists();
});

async function loadPlaylists() {
  const res = await fetch("/api/playlists");
  const data = await res.json();
  const grid = document.getElementById("playlistsGrid");
  grid.innerHTML = "";
  if (!data.playlists.length) {
    grid.innerHTML = `<p class="muted">No playlists yet. Click "+ New Playlist" to create one.</p>`;
    document.getElementById("activePlaylistView").classList.add("hidden");
    return;
  }
  data.playlists.forEach(pl => {
    const card = document.createElement("div");
    card.className = `preset-card ${activePlaylistId === pl.id ? "active" : ""}`;
    card.style.background = "linear-gradient(in oklch 135deg, #24192b 0%, #101014 100%)";
    card.innerHTML = `<div class="preset-name">${esc(pl.name)}</div><div class="preset-desc">${pl.count} tracks</div>`;
    card.addEventListener("click", () => openPlaylistView(pl));
    grid.appendChild(card);
  });
}

function openPlaylistView(pl) {
  activePlaylistId = pl.id;
  document.getElementById("activePlaylistView").classList.remove("hidden");
  document.getElementById("activePlaylistTitle").textContent = pl.name;
  renderTrackList(document.getElementById("activePlaylistTracks"), pl.tracks);
  document.getElementById("playPlaylistBtn").onclick = () => { if (pl.tracks.length) playFromList(pl.tracks, 0); };
  document.getElementById("deletePlaylistBtn").onclick = async () => {
    if (!(await confirmDialog(`Delete the playlist "${pl.name}"?`, "The songs stay in your library.", "Delete playlist"))) return;
    await fetch(`/api/playlists/${pl.id}`, { method: "DELETE" });
    activePlaylistId = null;
    document.getElementById("activePlaylistView").classList.add("hidden");
    loadPlaylists();
  };
}

// Add to Playlist Modal
const plModal = document.getElementById("playlistModal");
document.getElementById("closePlModalBtn").addEventListener("click", () => plModal.classList.add("hidden"));
plModal.addEventListener("click", (e) => { if (e.target === plModal) plModal.classList.add("hidden"); });

async function openPlaylistModal(track) {
  pendingTrackForPl = track;
  plModal.classList.remove("hidden");
  const res = await fetch("/api/playlists");
  const data = await res.json();
  const list = document.getElementById("plModalList");
  list.innerHTML = "";
  (data.playlists || []).forEach(pl => {
    const row = document.createElement("div");
    row.className = "track-row";
    row.innerHTML = `<div class="row-meta"><div class="row-title">${esc(pl.name)}</div><div class="row-artist">${pl.count} tracks</div></div>`;
    row.addEventListener("click", async () => {
      await fetch(`/api/playlists/${pl.id}/tracks`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(pendingTrackForPl) });
      plModal.classList.add("hidden");
      if (typeof toast === "function") toast(`Added to "${pl.name}"`);
    });
    list.appendChild(row);
  });
}

document.getElementById("quickPlCreateBtn").addEventListener("click", async () => {
  const input = document.getElementById("quickPlName");
  if (!input.value.trim()) return;
  const res = await fetch("/api/playlists", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name: input.value.trim() }) });
  const pl = await res.json();
  if (pendingTrackForPl) {
    await fetch(`/api/playlists/${pl.id}/tracks`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(pendingTrackForPl) });
  }
  if (typeof toast === "function") toast(`Created "${input.value.trim()}"${pendingTrackForPl ? " and added the song" : ""}`);
  input.value = "";
  plModal.classList.add("hidden");
});

// Listening Stats
async function loadStats() {
  const res = await fetch("/api/stats");
  const data = await res.json();
  document.getElementById("statsSummary").innerHTML = `
    <div class="stat-box"><div class="stat-num">${data.total_plays}</div><div class="stat-label">Total Plays</div></div>
    <div class="stat-box"><div class="stat-num">${data.unique_tracks}</div><div class="stat-label">Unique Tracks</div></div>
  `;
  renderTrackList(document.getElementById("statsTopTracks"), data.top_tracks);
  document.getElementById("statsTopArtists").innerHTML = (data.top_artists || [])
    .map(a => `<span class="pill active">${esc(a.artist)} (${esc(a.plays)})</span>`).join("");
}


// --- PART 2: EQ, SLOWED+REVERB & SLEEP TIMER ---
document.querySelectorAll("#eqPresets .pill").forEach(btn => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("#eqPresets .pill").forEach(b => b.classList.remove("active"));
    btn.classList.add("active");
    applyEQValues(EQ_PRESETS[btn.dataset.eq] || EQ_PRESETS.flat);
  });
});

document.querySelectorAll(".eq-slider").forEach(slider => {
  slider.addEventListener("input", () => {
    document.querySelectorAll("#eqPresets .pill").forEach(b => b.classList.remove("active"));
    const vals = Array.from(document.querySelectorAll(".eq-slider")).map(s => parseFloat(s.value));
    applyEQValues(vals);
  });
});
applyEQValues(getSavedEQ());

document.getElementById("slowedReverbToggle")?.addEventListener("change", (e) => {
  setSlowedReverb(e.target.checked);
});

// Sleep Timer
let sleepTimerInterval = null;
let sleepAtTrackEnd = false;
const sleepSelect = document.getElementById("sleepTimerSelect");
const sleepCountdown = document.getElementById("sleepCountdown");

sleepSelect?.addEventListener("change", () => {
  clearInterval(sleepTimerInterval);
  sleepAtTrackEnd = false;
  sleepCountdown.textContent = "";
  const val = sleepSelect.value;
  if (val === "0") return;
  if (val === "track") {
    sleepAtTrackEnd = true;
    sleepCountdown.textContent = "(Pauses after track)";
    return;
  }
  let remaining = parseInt(val, 10) * 60;
  sleepTimerInterval = setInterval(() => {
    remaining--;
    const m = Math.floor(remaining / 60);
    const s = (remaining % 60).toString().padStart(2, "0");
    sleepCountdown.textContent = `(${m}:${s})`;
    if (remaining <= 5 && remaining > 0) {
      audio.volume = Math.max(0.05, (remaining / 5) * state.userVolume);
    }
    if (remaining <= 0) {
      clearInterval(sleepTimerInterval);
      audio.pause();
      audio.volume = state.userVolume;
      sleepSelect.value = "0";
      sleepCountdown.textContent = "";
    }
  }, 1000);
});

audio.addEventListener("ended", () => {
  if (sleepAtTrackEnd) {
    sleepAtTrackEnd = false;
    audio.pause();
    if (sleepSelect) sleepSelect.value = "0";
    if (sleepCountdown) sleepCountdown.textContent = "";
  }
});


// --- PART 3: LOCAL FOLDER SCANNER ---
document.getElementById("scanLocalBtn")?.addEventListener("click", async () => {
  const btn = document.getElementById("scanLocalBtn");
  const pathVal = document.getElementById("localScanPath").value.trim() || "~/Music";
  btn.textContent = "Scanning...";
  try {
    const res = await fetch("/api/scan-local", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ path: pathVal }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Scan failed");
    btn.textContent = "Scan folder";
    const added = data.files_indexed, known = data.already_known || 0;
    if (typeof toast === "function") {
      toast(added ? `Added ${added} song${added === 1 ? "" : "s"}${known ? ` (${known} ${known === 1 ? "was" : "were"} already in Velvet)` : ""}`
                  : known ? `No new songs: all ${known} ${known === 1 ? "is" : "are"} already in Velvet` : "No music files found in that folder");
    }
    loadDownloads();
    setTimeout(() => { btn.textContent = "Scan Folder"; }, 2500);
  } catch (err) {
    btn.textContent = "Scan Folder";
    alert("Scan error: " + err.message);
  }
});

// --- PART 4: DOCUMENT PICTURE-IN-PICTURE MINI PLAYER ---
var pipWindow = null;
var pipMode = "art";
var pipLastLyricIdx = -1;

const PIP_ICONS = {
  play: `<svg width="20" height="20" viewBox="0 0 24 24" fill="currentColor"><polygon points="6 4 20 12 6 20 6 4"/></svg>`,
  pause: `<svg width="20" height="20" viewBox="0 0 24 24" fill="currentColor"><rect x="6" y="4" width="4" height="16"/><rect x="14" y="4" width="4" height="16"/></svg>`,
  prev: `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><polygon points="19 20 9 12 19 4 19 20"/><line x1="5" y1="19" x2="5" y2="5"/></svg>`,
  next: `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><polygon points="5 4 15 12 5 20 5 4"/><line x1="19" y1="5" x2="19" y2="19"/></svg>`,
  lyrics: `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><line x1="21" y1="6" x2="3" y2="6"/><line x1="15" y1="12" x2="3" y2="12"/><line x1="17" y1="18" x2="3" y2="18"/></svg>`,
  art: `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="9" cy="9" r="2"/><path d="m21 15-3.086-3.086a2 2 0 0 0-2.828 0L6 21"/></svg>`,
  heart: `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M19 14c1.49-1.46 3-3.21 3-5.5A5.5 5.5 0 0 0 16.5 3c-1.76 0-3 .5-4.5 2-1.5-1.5-2.74-2-4.5-2A5.5 5.5 0 0 0 2 8.5c0 2.3 1.5 4.05 3 5.5l7 7Z"/></svg>`,
};

async function togglePiP() {
  if (!("documentPictureInPicture" in window)) {
    alert("Mini Player (Document PiP) requires Edge, Chrome, or Brave.");
    return;
  }
  if (pipWindow && !pipWindow.closed) { pipWindow.close(); return; }

  pipWindow = await window.documentPictureInPicture.requestWindow({ width: 310, height: 420 });
  document.getElementById("pipBtn")?.classList.add("active");

  const doc = pipWindow.document;
  doc.title = "Velvet Mini";

  const fontLink = doc.createElement("link");
  fontLink.rel = "stylesheet";
  fontLink.href = "https://fonts.googleapis.com/css2?family=Noto+Sans+Devanagari:wght@400;600;700&family=Plus+Jakarta+Sans:wght@400;600;700;800&display=swap";
  doc.head.appendChild(fontLink);

  const style = doc.createElement("style");
  style.textContent = `
    * { box-sizing: border-box; margin: 0; padding: 0; user-select: none; }
    body {
      height: 100vh; overflow: hidden; color: #fff;
      font-family: 'Plus Jakarta Sans', 'Noto Sans Devanagari', sans-serif;
      background: var(--fs-bg, radial-gradient(circle at 25% 25%, #3d161b 0%, #12080a 55%, #050505 100%));
      display: flex; flex-direction: column; padding: 16px; transition: background 0.5s ease;
    }
    .hidden { display: none !important; }
    .pip-art-view { flex: 1; display: flex; flex-direction: column; justify-content: space-between; gap: 12px; min-height: 0; }
    .art-wrap { width: 100%; aspect-ratio: 1; max-height: 225px; margin: 0 auto; border-radius: 14px; overflow: hidden; background: rgba(255,255,255,0.06); box-shadow: 0 16px 36px rgba(0,0,0,0.6); }
    .art-wrap img { width: 100%; height: 100%; object-fit: cover; display: block; }
    .meta { text-align: center; min-width: 0; }
    .title { font-size: 0.98rem; font-weight: 800; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .artist { font-size: 0.78rem; color: rgba(255,255,255,0.68); margin-top: 2px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .pip-lyrics-view { flex: 1; display: flex; flex-direction: column; min-height: 0; gap: 10px; }
    .lyrics-header { display: flex; align-items: center; gap: 10px; padding-bottom: 8px; border-bottom: 1px solid rgba(255,255,255,0.1); }
    .lyrics-header img { width: 34px; height: 34px; border-radius: 6px; object-fit: cover; }
    .lyrics-header .meta { text-align: left; flex: 1; }
    .lyrics-scroll { flex: 1; overflow-y: auto; display: flex; flex-direction: column; gap: 12px; padding: 28% 4px; scrollbar-width: none; }
    .lyrics-scroll::-webkit-scrollbar { display: none; }
    .p-lyric { font-size: 1.05rem; font-weight: 700; line-height: 1.4; color: rgba(255,255,255,0.3); cursor: pointer; transition: color 0.2s, transform 0.2s; transform-origin: left center; }
    .p-lyric:hover { color: rgba(255,255,255,0.65); }
    .p-lyric.active { color: #fff; transform: scale(1.03); }
    .scrubber { display: flex; flex-direction: column; gap: 4px; margin-top: 8px; }
    .bar { height: 4px; background: rgba(255,255,255,0.2); border-radius: 99px; cursor: pointer; overflow: hidden; }
    .fill { height: 100%; width: 0%; background: #fff; border-radius: 99px; }
    .times { display: flex; justify-content: space-between; font-size: 0.68rem; color: rgba(255,255,255,0.6); font-variant-numeric: tabular-nums; }
    .controls { display: flex; align-items: center; justify-content: space-between; padding: 6px 4px 0; }
    .btn { background: transparent; border: none; color: rgba(255,255,255,0.8); cursor: pointer; width: 34px; height: 34px; border-radius: 50%; display: flex; align-items: center; justify-content: center; transition: 0.15s; }
    .btn:hover { color: #fff; background: rgba(255,255,255,0.1); }
    .btn.active { color: #ff5722; }
    .btn.mode-on { color: #4ade80; background: rgba(74,222,128,0.12); }
    .play-btn { width: 42px; height: 42px; border-radius: 50%; background: #fff; color: #000; border: none; display: flex; align-items: center; justify-content: center; cursor: pointer; }
    .play-btn:hover { transform: scale(1.05); }
  `;
  doc.head.appendChild(style);

  doc.body.innerHTML = `
    <div id="pipArtView" class="pip-art-view">
      <div class="art-wrap"><img id="pipArt" src="" alt="" /></div>
      <div class="meta">
        <div id="pipTitle" class="title">No track playing</div>
        <div id="pipArtist" class="artist">Velvet</div>
      </div>
    </div>
    <div id="pipLyricsView" class="pip-lyrics-view hidden">
      <div class="lyrics-header">
        <img id="pipMiniArt" src="" alt="" />
        <div class="meta">
          <div id="pipMiniTitle" class="title">No track playing</div>
          <div id="pipMiniArtist" class="artist">Velvet</div>
        </div>
      </div>
      <div id="pipLyricsBox" class="lyrics-scroll"></div>
    </div>
    <div class="scrubber">
      <div id="pipBar" class="bar"><div id="pipFill" class="fill"></div></div>
      <div class="times"><span id="pipCur">0:00</span><span id="pipDur">0:00</span></div>
    </div>
    <div class="controls">
      <button id="pipFav" class="btn" title="Like">${PIP_ICONS.heart}</button>
      <button id="pipPrev" class="btn" title="Previous">${PIP_ICONS.prev}</button>
      <button id="pipPlay" class="play-btn" title="Play/Pause">${PIP_ICONS.play}</button>
      <button id="pipNext" class="btn" title="Next">${PIP_ICONS.next}</button>
      <button id="pipModeBtn" class="btn" title="Toggle Lyrics">${PIP_ICONS.lyrics}</button>
    </div>
  `;

  doc.getElementById("pipPlay").addEventListener("click", togglePlay);
  doc.getElementById("pipPrev").addEventListener("click", prevTrack);
  doc.getElementById("pipNext").addEventListener("click", nextTrack);
  doc.getElementById("pipFav").addEventListener("click", async () => { await toggleFavorite(); syncPipFav(); });
  doc.getElementById("pipModeBtn").addEventListener("click", () => { pipMode = pipMode === "art" ? "lyrics" : "art"; applyPipMode(); });
  doc.getElementById("pipBar").addEventListener("click", (e) => {
    if (!audio.duration) return;
    const rect = e.currentTarget.getBoundingClientRect();
    audio.currentTime = ((e.clientX - rect.left) / rect.width) * audio.duration;
  });

  pipWindow.addEventListener("pagehide", () => {
    pipWindow = null;
    document.getElementById("pipBtn")?.classList.remove("active");
  });

  syncPipTheme(getComputedStyle(document.documentElement).getPropertyValue("--fs-bg"));
  syncPipTrack(); syncPipLyrics(); syncPipPlay(); syncPipFav(); applyPipMode();
}

function applyPipMode() {
  if (!pipWindow || pipWindow.closed) return;
  const doc = pipWindow.document, isLyrics = pipMode === "lyrics";
  doc.getElementById("pipArtView").classList.toggle("hidden", isLyrics);
  doc.getElementById("pipLyricsView").classList.toggle("hidden", !isLyrics);
  const btn = doc.getElementById("pipModeBtn");
  btn.innerHTML = isLyrics ? PIP_ICONS.art : PIP_ICONS.lyrics;
  btn.classList.toggle("mode-on", isLyrics);
}
function syncPipTheme(css) { if (pipWindow && !pipWindow.closed) pipWindow.document.documentElement.style.setProperty("--fs-bg", css); }
function syncPipTrack() {
  if (!pipWindow || pipWindow.closed || !state.currentTrack) return;
  const doc = pipWindow.document, t = state.currentTrack;
  ["pipArt", "pipMiniArt"].forEach(id => doc.getElementById(id).src = t.thumbnail || "");
  ["pipTitle", "pipMiniTitle"].forEach(id => doc.getElementById(id).textContent = t.title);
  ["pipArtist", "pipMiniArtist"].forEach(id => doc.getElementById(id).textContent = t.artist);
  syncPipFav();
}
function syncPipLyrics() {
  if (!pipWindow || pipWindow.closed) return;
  const box = pipWindow.document.getElementById("pipLyricsBox");
  box.innerHTML = ""; pipLastLyricIdx = -1;
  if (state.lyrics.length) {
    state.lyrics.forEach(line => {
      const p = pipWindow.document.createElement("p");
      p.className = "p-lyric"; p.textContent = line.text;
      p.addEventListener("click", () => { audio.currentTime = line.time; });
      box.appendChild(p);
    });
  } else {
    (document.getElementById("lyricsContainer")?.innerText || "No lyrics found.").split("\n").forEach(l => {
      const p = pipWindow.document.createElement("p");
      p.className = "p-lyric active"; p.style.fontSize = "0.92rem"; p.textContent = l;
      box.appendChild(p);
    });
  }
}
function syncPipPlay() { if (pipWindow && !pipWindow.closed) pipWindow.document.getElementById("pipPlay").innerHTML = audio.paused ? PIP_ICONS.play : PIP_ICONS.pause; }
function syncPipFav() { if (pipWindow && !pipWindow.closed) pipWindow.document.getElementById("pipFav").classList.toggle("active", !!(state.currentTrack && state.favorites.has(state.currentTrack.id))); }

document.getElementById("pipBtn")?.addEventListener("click", togglePiP);
audio.addEventListener("play", syncPipPlay);
audio.addEventListener("pause", syncPipPlay);
audio.addEventListener("timeupdate", () => {
  if (!pipWindow || pipWindow.closed || !audio.duration) return;
  const doc = pipWindow.document;
  doc.getElementById("pipFill").style.width = `${(audio.currentTime / audio.duration) * 100}%`;
  doc.getElementById("pipCur").textContent = fmt(audio.currentTime);
  doc.getElementById("pipDur").textContent = fmt(audio.duration);
  if (state.lyrics.length && state.activeLyricIdx !== pipLastLyricIdx) {
    pipLastLyricIdx = state.activeLyricIdx;
    const nodes = doc.querySelectorAll("#pipLyricsBox .p-lyric");
    nodes.forEach((n, i) => n.classList.toggle("active", i === pipLastLyricIdx));
    if (pipLastLyricIdx >= 0 && nodes[pipLastLyricIdx]) nodes[pipLastLyricIdx].scrollIntoView({ behavior: "smooth", block: "center" });
  }
});
// --- PART 5: MADE FOR YOU & END-OF-PLAYLIST PROMPT ---
const playedSessionIds = new Set();
const usedMixSeeds = new Set();

function ensureEndPromptUI() {
  if (document.getElementById("endPlaylistToast")) return;
  const style = document.createElement("style");
  style.textContent = `
    .end-toast {
      position: fixed; right: 24px; bottom: 92px; z-index: 90;
      width: 320px; padding: 16px 18px; border-radius: 14px;
      background: rgba(18, 18, 22, 0.96); backdrop-filter: blur(16px);
      border: 1px solid rgba(255,255,255,0.14);
      box-shadow: 0 20px 50px rgba(0,0,0,0.65);
      display: flex; flex-direction: column; gap: 12px;
      animation: toastIn 0.22s ease;
    }
    @keyframes toastIn { from { opacity: 0; transform: translateY(12px); } to { opacity: 1; transform: translateY(0); } }
    .end-toast-head { display: flex; justify-content: space-between; align-items: center; }
    .end-toast-title { font-weight: 700; font-size: 0.92rem; }
    .end-toast-sub { font-size: 0.78rem; color: var(--muted); }
    .end-toast-actions { display: flex; gap: 8px; }
    .end-toast-actions button { flex: 1; justify-content: center; padding: 8px 12px; font-size: 0.8rem; }
  `;
  document.head.appendChild(style);

  const toast = document.createElement("div");
  toast.id = "endPlaylistToast";
  toast.className = "end-toast hidden";
  toast.innerHTML = `
    <div class="end-toast-head">
      <div class="end-toast-title">Playlist Finished</div>
      <button id="dismissEndToast" class="icon-btn" style="padding:2px"><i data-lucide="x" style="width:16px;height:16px"></i></button>
    </div>
    <div class="end-toast-sub">Repeat this queue or jump into a fresh unplayed mix?</div>
    <div class="end-toast-actions">
      <button id="toastRepeatBtn" class="pill">Repeat</button>
      <button id="toastNextPlBtn" class="pill active">Another Playlist</button>
    </div>
  `;
  document.body.appendChild(toast);
  lucide.createIcons();

  document.getElementById("dismissEndToast").addEventListener("click", () => toast.classList.add("hidden"));
  document.getElementById("toastRepeatBtn").addEventListener("click", () => {
    toast.classList.add("hidden");
    if (state.queue.length) { state.currentIndex = 0; playTrack(state.queue[0]); }
  });
  document.getElementById("toastNextPlBtn").addEventListener("click", async () => {
    const btn = document.getElementById("toastNextPlBtn");
    btn.textContent = "Loading...";
    await playFreshPlaylist();
    btn.textContent = "Another Playlist";
    toast.classList.add("hidden");
  });
}

function showPlaylistEndPrompt() {
  ensureEndPromptUI();
  document.getElementById("endPlaylistToast").classList.remove("hidden");
}

async function playFreshPlaylist() {
  try {
    const statsRes = await fetch("/api/stats");
    const stats = await statsRes.json();
    const candidates = (stats.top_artists || []).map(a => a.artist).filter(Boolean);
    if (state.currentTrack?.artist) candidates.push(state.currentTrack.artist);
    candidates.push(`${state.lang} top hits`, `${state.lang} chill vibes`, `${state.lang} trending`);

    // Pick a seed we haven't used yet this session
    let seed = candidates.find(c => !usedMixSeeds.has(c.toLowerCase()));
    if (!seed) { usedMixSeeds.clear(); seed = candidates[0]; }
    usedMixSeeds.add(seed.toLowerCase());

    const res = await fetch(`/api/search?q=${encodeURIComponent(seed + " songs")}&source=ytm&limit=15&warm=0`);
    const data = await res.json();
    const fresh = (data.results || []).filter(t => !playedSessionIds.has(t.id));

    if (fresh.length) {
      playFromList(fresh.sort(() => Math.random() - 0.5), 0);
    } else if (data.results?.length) {
      playFromList(data.results, 0);
    }
  } catch (e) { console.warn("Fresh playlist fetch failed:", e); }
}

async function loadMadeForYou() {
  const shelvesEl = document.getElementById("dynamicShelves");
  if (!shelvesEl) return;
  document.getElementById("madeForYouShelf")?.remove();

  try {
    const [statsRes, favRes] = await Promise.all([fetch("/api/stats"), fetch("/api/favorites")]);
    const stats = await statsRes.json();
    const favs = await favRes.json();

    const artists = [...new Set([
      ...(stats.top_artists || []).map(a => a.artist),
      ...(favs.favorites || []).map(f => f.artist)
    ].filter(Boolean))].slice(0, 3);

    if (!artists.length) return;

    const queries = await Promise.all(
      artists.map(a => fetch(`/api/search?q=${encodeURIComponent(a)}&source=ytm&limit=5&warm=0`).then(r => r.json()).catch(() => ({ results: [] })))
    );

    const seen = new Set();
    const mix = queries.flatMap(q => q.results || []).filter(t => {
      if (!t.id || seen.has(t.id)) return false;
      seen.add(t.id);
      return true;
    }).sort(() => Math.random() - 0.5).slice(0, 10);

    if (!mix.length) return;

    const shelf = document.createElement("div");
    shelf.id = "madeForYouShelf";
    shelf.className = "shelf";
    shelf.innerHTML = `
      <div class="shelf-header">
        <h2>Made For You</h2>
        <button id="playMadeForYouBtn" class="pill active" style="padding:5px 14px;font-size:0.78rem;">Play Mix</button>
      </div>
      <div class="card-row"></div>
    `;
    renderCardRow(shelf.querySelector(".card-row"), mix);
    shelvesEl.prepend(shelf);
    document.getElementById("playMadeForYouBtn").addEventListener("click", () => playFromList(mix, 0));
    lucide.createIcons();
  } catch (e) { console.warn("Made For You failed:", e); }
}
/* VELVET_V6_BRIDGE */
(function initVelvetV6Bridge() {
  const drawer = document.getElementById("navDrawer");
  const backdrop = document.getElementById("drawerBackdrop");
  const openDrawer = () => { drawer?.classList.add("open"); backdrop?.classList.remove("hidden"); };
  const closeDrawer = () => { drawer?.classList.remove("open"); backdrop?.classList.add("hidden"); };

  document.getElementById("menuToggleBtn")?.addEventListener("click", openDrawer);
  document.getElementById("closeDrawerBtn")?.addEventListener("click", closeDrawer);
  backdrop?.addEventListener("click", closeDrawer);
  document.querySelectorAll(".nav-item").forEach(b => b.addEventListener("click", closeDrawer));

  // Right stage Lyrics / Up Next switch
  document.querySelectorAll(".seg-btn").forEach(btn => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".seg-btn").forEach(b => b.classList.toggle("active", b === btn));
      if (btn.dataset.stagetab === "queue") document.getElementById("queueDrawer")?.classList.remove("hidden");
    });
  });

  // Sync Queue Count Badge + Artwork Placeholder + Inline Stage Lyrics
  const origRenderQueue = window.renderQueue;
  window.renderQueue = function() {
    if (typeof origRenderQueue === "function") origRenderQueue();
    const countEl = document.getElementById("queueCount");
    const qBtn = document.getElementById("queueToggleBtn");
    if (countEl) countEl.textContent = state.queue.length;
    if (qBtn) qBtn.classList.toggle("has-queue", state.queue.length > 0);
  };

  const origPlayTrack = window.playTrack;
  window.playTrack = async function(track) {
    document.getElementById("playerArtPlaceholder")?.classList.toggle("hidden", !!track && artFor(track) !== FALLBACK_ART);
    return origPlayTrack ? origPlayTrack(track) : null;
  };

  let lastStageIdx = null;
  audio.addEventListener("timeupdate", () => {
    if (state.stageTab === "queue" || !state.lyrics.length) return;
    if (state.activeLyricIdx === lastStageIdx) return; // only redraw when the line changes
    lastStageIdx = state.activeLyricIdx;
    renderStageLyrics();
  });
  document.addEventListener("velvet:lyrics", () => { lastStageIdx = null; });
})();


/* VELVET_V6_LAYOUT_FIX */
(function applyV6LayoutFix() {
  let stageTab = "lyrics";

  function renderStageInlineQueue() {
    const box = document.getElementById("stageLyricsBox");
    if (!box || stageTab !== "queue") return;
    const upcoming = state.queue.slice(state.currentIndex + 1, state.currentIndex + 4);
    if (!upcoming.length) {
      box.innerHTML = `<div class="lyr">Queue is empty — play any mix or track</div>`;
      return;
    }
    box.innerHTML = "";
    upcoming.forEach((t, offset) => {
      const idx = state.currentIndex + 1 + offset;
      const row = document.createElement("div");
      row.className = "stage-upnext-row";
      row.innerHTML = `
        <img src="${esc(artFor(t))}" alt="" />
        <div class="stage-upnext-meta">
          <div class="stage-upnext-t">${esc(t.title)}</div>
          <div class="stage-upnext-a">${esc(t.artist)}</div>
        </div>
      `;
      row.addEventListener("click", () => {
        state.currentIndex = idx;
        playTrack(state.queue[idx]);
        renderQueue();
      });
      box.appendChild(row);
    });
  }

  // Re-bind right stage Lyrics / Up Next segmented toggle cleanly
  document.querySelectorAll(".seg-btn").forEach(btn => {
    const clone = btn.cloneNode(true);
    btn.parentNode.replaceChild(clone, btn);
    clone.addEventListener("click", () => {
      stageTab = clone.dataset.stagetab || "lyrics";
      state.stageTab = stageTab;
      document.querySelectorAll(".seg-btn").forEach(b => b.classList.toggle("active", b === clone));
      if (stageTab === "queue") {
        renderStageInlineQueue();
      } else {
        renderStageLyrics();
      }
    });
  });

  // Only update stageLyricsBox on timeupdate when Lyrics tab is active
  const origRenderQueue = window.renderQueue;
  window.renderQueue = function() {
    if (typeof origRenderQueue === "function") origRenderQueue();
    if (stageTab === "queue") renderStageInlineQueue();
  };

  // Populate 01 For You -> Made For You card instead of duplicating a 10-card shelf
  window.loadMadeForYou = async function() {
    document.getElementById("madeForYouShelf")?.remove();
    const card = document.getElementById("madeForYouCard");
    if (!card) return;
    try {
      const data = await fetch("/api/for-you?limit=30").then(r => r.json());
      const mix = data.tracks || [];
      const sub = card.querySelector(".mix-sub");
      if (sub) sub.textContent = mix.length ? `${data.subtitle} · ${mix.length} songs` : data.subtitle;
      const art = card.querySelector(".mix-art");
      if (art && mix[0]?.thumbnail) art.innerHTML = `<img src="${esc(mix[0].thumbnail)}" alt="" style="width:100%;height:100%;object-fit:cover;" />`;
      card.onclick = mix.length ? () => playFromList(mix, 0) : null;
      card.classList.toggle("is-empty", !mix.length);
    } catch {}
  };

  // Render Recent Plays as 5 borderless rows; cap shelf rows to 4 cards
  const origRenderCardRow = window.renderCardRow;
  window.renderCardRow = function(container, tracks) {
    if (container && container.id === "recentRow") {
      container.innerHTML = "";
      tracks.forEach((t, idx) => {
        const row = document.createElement("div");
        row.className = "v-recent-row";
        row.dataset.trackId = t.id;
        row.innerHTML = `
          <span class="v-r-num">${String(idx + 1).padStart(2, "0")}</span>
          <img class="v-r-art" src="${esc(artFor(t))}" alt="" loading="lazy" />
          <div style="min-width:0;"><div class="v-r-title">${esc(t.title)}</div><div class="v-r-artist">${esc(t.artist)}</div></div>
          <button class="i-btn" title="Play Next"><i data-lucide="list-start" style="width:14px;height:14px"></i></button>
        `;
        row.addEventListener("click", (e) => { if (!e.target.closest("button")) playFromList(tracks, idx); });
        attachHoverPrefetch(row, t);
        row.querySelector("button").addEventListener("click", (e) => { e.stopPropagation(); playNext(t); });
        container.appendChild(row);
      });
      lucide.createIcons();
      return;
    }
    return origRenderCardRow(container, tracks);
  };

})();



/* VELVET_V6_CAROUSEL */
(function initShelfCarousels() {
  function enhanceShelves() {
    document.querySelectorAll("#dynamicShelves .shelf").forEach(shelf => {
      const header = shelf.querySelector(".shelf-header");
      const row = shelf.querySelector(".card-row");
      if (!header || !row || row.dataset.carouselReady) return;
      row.dataset.carouselReady = "1";

      // Add subtle < > scroll buttons to shelf header
      const nav = document.createElement("div");
      nav.className = "shelf-nav";
      nav.innerHTML = `
        <button class="shelf-arrow" data-dir="-1" aria-label="Scroll left">&#8249;</button>
        <button class="shelf-arrow" data-dir="1" aria-label="Scroll right">&#8250;</button>
      `;
      nav.querySelectorAll(".shelf-arrow").forEach(btn => {
        btn.addEventListener("click", () => {
          row.scrollBy({ left: parseInt(btn.dataset.dir, 10) * 460, behavior: "smooth" });
        });
      });
      header.appendChild(nav);

      // Click-and-drag horizontal scroll (preserves normal track clicks)
      let isDown = false, startX = 0, startScroll = 0, dragged = false;
      row.addEventListener("mousedown", (e) => {
        if (e.button !== 0 || e.target.closest("button")) return;
        isDown = true; dragged = false;
        startX = e.pageX; startScroll = row.scrollLeft;
        row.classList.add("dragging");
      });
      window.addEventListener("mouseup", () => {
        if (!isDown) return;
        isDown = false;
        row.classList.remove("dragging");
      });
      row.addEventListener("mousemove", (e) => {
        if (!isDown) return;
        const dx = e.pageX - startX;
        if (Math.abs(dx) > 6) dragged = true;
        if (dragged) row.scrollLeft = startScroll - dx * 1.25;
      });
      row.addEventListener("click", (e) => {
        if (dragged) { e.preventDefault(); e.stopPropagation(); dragged = false; }
      }, true);
    });
  }

  const target = document.getElementById("dynamicShelves");
  if (target) {
    new MutationObserver(enhanceShelves).observe(target, { childList: true });
    enhanceShelves();
  }
})();
