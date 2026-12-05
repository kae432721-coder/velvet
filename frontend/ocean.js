// Live ocean background: a moonlit swell drawn on a canvas behind the app.
// The sea takes its colour from the current background colour (preset, album colours or your own),
// swells gently with the bass of the song playing, and pauses when the tab is hidden.
(() => {
  const STORE_KEY = "velvet_bg";
  const root = document.documentElement;
  const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)");

  // ---------- colour helpers (OKLab <-> sRGB) ----------
  const toLin = (c) => (c <= 0.04045 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4));
  const fromLin = (c) => (c <= 0.0031308 ? 12.92 * c : 1.055 * Math.pow(c, 1 / 2.4) - 0.055);
  function rgbToOklch(r, g, b) {
    r = toLin(r / 255); g = toLin(g / 255); b = toLin(b / 255);
    const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
    const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
    const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
    const L = 0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s;
    const A = 1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s;
    const B = 0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s;
    return { L, C: Math.hypot(A, B), h: (Math.atan2(B, A) * 180 / Math.PI + 360) % 360 };
  }
  function oklch(L, C, h, a = 1) {
    const hr = h * Math.PI / 180, A = C * Math.cos(hr), B = C * Math.sin(hr);
    const l = Math.pow(L + 0.3963377774 * A + 0.2158037573 * B, 3);
    const m = Math.pow(L - 0.1055613458 * A - 0.0638541728 * B, 3);
    const s = Math.pow(L - 0.0894841775 * A - 1.291485548 * B, 3);
    const ch = (v) => Math.round(Math.min(1, Math.max(0, fromLin(v))) * 255);
    const r = ch(4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s);
    const g = ch(-1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s);
    const b = ch(-0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s);
    return `rgba(${r},${g},${b},${a})`;
  }

  // The first colour in the background gradient decides the sea's hue and how colourful it is
  function themeColour() {
    const css = root.style.getPropertyValue("--fs-bg") || "";
    const m = css.match(/oklch\(\s*([\d.]+)(%?)\s+([\d.]+)\s+([\d.]+)|rgba?\(\s*(\d+)[,\s]+(\d+)[,\s]+(\d+)|#([0-9a-f]{6})\b/i);
    if (!m) return { h: 240, C: 0.09 };
    if (m[4] !== undefined) return { h: +m[4], C: +m[3] };
    if (m[5] !== undefined) return rgbToOklch(+m[5], +m[6], +m[7]);
    const n = parseInt(m[8], 16);
    return rgbToOklch((n >> 16) & 255, (n >> 8) & 255, n & 255);
  }

  // By default the sea is a deep night blue; optionally it takes the background colour instead
  const NIGHT_SEA = { h: 248, C: 0.085 };
  const TINT_KEY = "velvet_sea_tint";
  const matchTheme = () => { try { return localStorage.getItem(TINT_KEY) === "1"; } catch { return false; } };
  const seaColour = () => (matchTheme() ? themeColour() : NIGHT_SEA);

  // Small deterministic random numbers, so stars and glints stay put between frames
  const rand = (n) => { const x = Math.sin(n * 127.1 + 311.7) * 43758.5453; return x - Math.floor(x); };

  const LAYERS = 14;
  // Each layer is a sum of a few waves: a long swell, the main wave, and two smaller chops
  const COMPONENTS = [
    { lf: 1.9, af: 0.32, dir: -1, q: 0.08 },
    { lf: 1.0, af: 1.0, dir: 1, q: 0.26 },
    { lf: 0.61, af: 0.4, dir: -1, q: 0.14 },
    { lf: 0.37, af: 0.18, dir: 1, q: 0.08 },
  ];

  let stars = [], starsFor = "";
  function makeStars(w, horizon) {
    const key = `${w}x${horizon}`;
    if (key === starsFor) return;
    starsFor = key;
    const count = Math.round(Math.min(110, (w * horizon) / 9000));
    stars = Array.from({ length: count }, (_, i) => ({
      x: rand(i + 1) * w, y: Math.pow(rand(i + 101), 1.4) * horizon * 0.92,
      s: rand(i + 201) < 0.12 ? 1.6 : 1, ph: rand(i + 301) * 6.28, sp: 0.4 + rand(i + 401) * 0.9,
    }));
  }

  // Draws one frame. Exposed so the Settings preview shows exactly what you get.
  // hue/chroma colour the sea and sky; swell (0..1) is how strongly the music is lifting the waves.
  function drawOcean(ctx, w, h, t, hue, chroma, swell = 0, withStars = true) {
    const narrow = w < 700;
    const horizon = h * (narrow ? 0.6 : 0.54);
    const moonX = w * (narrow ? 0.72 : 0.6);
    const moonY = horizon - h * (narrow ? 0.3 : 0.27);
    const moonR = Math.max(7, Math.min(w, h) * 0.026);
    const tint = Math.min(1, Math.max(0.12, chroma / 0.08)); // grey themes get a grey sea
    const moonLight = "246,236,218";
    const sea = h - horizon;

    // Sky: deep at the top, lifting towards a hazy horizon
    let g = ctx.createLinearGradient(0, 0, 0, horizon);
    g.addColorStop(0, oklch(0.12, 0.035 * tint, hue + 18));
    g.addColorStop(0.6, oklch(0.17, 0.05 * tint, hue + 8));
    g.addColorStop(1, oklch(0.29, 0.055 * tint, hue - 4));
    ctx.fillStyle = g; ctx.fillRect(0, 0, w, horizon + 1);

    if (withStars) {
      makeStars(w, horizon);
      for (const s of stars) {
        const fade = 1 - s.y / horizon;
        const a = (0.1 + 0.4 * (0.5 + 0.5 * Math.sin(t * s.sp + s.ph))) * fade * fade;
        ctx.fillStyle = `rgba(${moonLight},${a.toFixed(3)})`;
        ctx.fillRect(s.x, s.y, s.s, s.s);
      }
    }
    // Moon halo, then the moon itself with a slightly brighter upper limb
    g = ctx.createRadialGradient(moonX, moonY, moonR, moonX, moonY, h * 0.55);
    g.addColorStop(0, `rgba(${moonLight},${(0.17 + swell * 0.05).toFixed(3)})`);
    g.addColorStop(0.2, `rgba(${moonLight},0.05)`);
    g.addColorStop(1, `rgba(${moonLight},0)`);
    ctx.fillStyle = g; ctx.fillRect(0, 0, w, horizon);
    g = ctx.createRadialGradient(moonX - moonR * 0.3, moonY - moonR * 0.35, moonR * 0.1, moonX, moonY, moonR);
    g.addColorStop(0, "rgba(253,248,238,1)");
    g.addColorStop(0.8, "rgba(240,228,204,0.97)");
    g.addColorStop(1, "rgba(232,216,188,0.6)");
    ctx.fillStyle = g; ctx.beginPath(); ctx.arc(moonX, moonY, moonR, 0, Math.PI * 2); ctx.fill();

    // Water behind every wave layer, so no sky ever shows between them
    g = ctx.createLinearGradient(0, horizon, 0, h);
    g.addColorStop(0, oklch(0.27, 0.05 * tint, hue - 6));
    g.addColorStop(1, oklch(0.1, 0.045 * tint, hue + 4));
    ctx.fillStyle = g; ctx.fillRect(0, horizon, w, sea);

    // Waves: many thin layers from the horizon (small, flattened by distance) to the foreground
    const step = Math.max(3, w / 300);
    const pts = [];
    for (let i = 0; i < LAYERS; i++) {
      const d = i / (LAYERS - 1);
      const base = horizon + sea * (0.012 + 0.988 * Math.pow((i + 0.7) / LAYERS, 1.85));
      const len = Math.max(30, Math.min(w, h * 1.6) * (0.035 + 0.3 * Math.pow(d, 1.5)));
      const flatten = 0.22 + 0.78 * Math.pow(d, 1.2);          // distant waves are seen edge-on
      const amp = len * (0.085 - 0.025 * d) * flatten * (1 + swell * 0.5 * d);
      const period = 2.4 + 6.5 * d;

      const waves = COMPONENTS.map((c, j) => {
        const k = (2 * Math.PI) / (len * c.lf);
        return { k, a: amp * c.af, dir: c.dir, q: c.q * (0.6 + 0.4 * d), w: (2 * Math.PI) / (period * Math.sqrt(c.lf)), ph: i * (1.7 + j * 1.3) + j * 2.1 };
      });
      // Gerstner waves: points slide towards each crest, so crests come out sharp and troughs broad
      pts.length = 0;
      let top = Infinity;
      for (let u = -len * 2; u <= w + len * 2; u += step) {
        let x = u, y = base;
        for (const v of waves) {
          const th = v.k * v.dir * u - v.w * t + v.ph;
          x -= v.dir * (v.q / v.k) * Math.sin(th);
          y -= v.a * Math.cos(th);
        }
        pts.push(x, y);
        if (y < top) top = y;
      }

      // Colour changes smoothly with distance: water near the horizon mirrors the bright sky
      const L0 = 0.27 - 0.17 * Math.pow(d, 0.75);
      const C0 = (0.05 + 0.02 * d) * tint;
      g = ctx.createLinearGradient(0, top, 0, base + amp * 2 + sea * 0.06);
      g.addColorStop(0, oklch(L0 + 0.035, C0 * 0.85, hue - 10));
      g.addColorStop(1, oklch(Math.max(0.06, L0 - 0.03), C0, hue + 4));
      ctx.beginPath();
      ctx.moveTo(pts[0], pts[1]);
      for (let p = 2; p < pts.length; p += 2) ctx.lineTo(pts[p], pts[p + 1]);
      ctx.lineTo(w + len * 2, h); ctx.lineTo(-len * 2, h); ctx.closePath();
      ctx.fillStyle = g; ctx.fill();

      // Crest light: barely there in the dark, bright where the moon's path crosses the wave
      const mx = moonX / w, sf = 0.025 + 0.1 * d;
      const baseA = 0.015 + 0.025 * d, peakA = (0.22 + 0.28 * d) * (1 + swell * 0.5);
      const sg = ctx.createLinearGradient(0, 0, w, 0);
      const stops = [[0, baseA], [mx - 2.4 * sf, baseA], [mx - 0.7 * sf, peakA * 0.4], [mx, peakA], [mx + 0.7 * sf, peakA * 0.4], [mx + 2.4 * sf, baseA], [1, baseA]];
      for (const [o, a] of stops) sg.addColorStop(Math.min(1, Math.max(0, o)), `rgba(${moonLight},${Math.min(1, a).toFixed(3)})`);
      ctx.beginPath();
      ctx.moveTo(pts[0], pts[1]);
      for (let p = 2; p < pts.length; p += 2) ctx.lineTo(pts[p], pts[p + 1]);
      ctx.strokeStyle = sg; ctx.lineWidth = 0.6 + 1.1 * d; ctx.stroke();

      // Glints on the moon's path, twinkling as facets of water catch the light
      ctx.globalCompositeOperation = "lighter";
      const glints = Math.round(6 + 30 * d), spread = w * (0.008 + 0.04 * d) + moonR;
      for (let s = 0; s < glints; s++) {
        const r1 = rand(i * 131 + s), r2 = rand(i * 173 + s + 7), r3 = rand(i * 197 + s + 13);
        const gx = moonX + Math.sqrt(-2 * Math.log(r1 + 1e-6)) * Math.cos(6.283 * r2) * spread;
        let gy = base;
        for (const v of waves) gy -= v.a * Math.cos(v.k * v.dir * gx - v.w * t + v.ph);
        gy += r3 * amp * 1.4 + 1;
        const tw = Math.pow(Math.max(0, Math.sin(t * (1.2 + r3 * 2.4) + r2 * 6.283)), 10);
        const a = tw * (0.35 + 0.45 * d) * (1 + swell * 0.6);
        if (a < 0.02) continue;
        const gl = (1.5 + 6 * d) * (0.5 + r1);
        ctx.fillStyle = `rgba(${moonLight},${Math.min(1, a).toFixed(3)})`;
        ctx.fillRect(gx - gl / 2, gy, gl, 0.6 + 0.6 * d);
      }
      ctx.globalCompositeOperation = "source-over";
    }

    // Haze sitting on the horizon, and a soft column of moonlight on the water
    g = ctx.createLinearGradient(0, horizon - h * 0.05, 0, horizon + sea * 0.12);
    g.addColorStop(0, oklch(0.5, 0.04 * tint, hue, 0));
    g.addColorStop(0.35, oklch(0.5, 0.04 * tint, hue, 0.16));
    g.addColorStop(1, oklch(0.5, 0.04 * tint, hue, 0));
    ctx.fillStyle = g; ctx.fillRect(0, horizon - h * 0.05, w, h * 0.05 + sea * 0.12);
    ctx.save();
    ctx.globalCompositeOperation = "lighter";
    ctx.translate(moonX, horizon + sea * 0.32);
    ctx.scale(1, 5);
    const cr = Math.max(w * 0.06, moonR * 3);
    g = ctx.createRadialGradient(0, 0, 0, 0, 0, cr);
    g.addColorStop(0, `rgba(${moonLight},0.06)`);
    g.addColorStop(1, `rgba(${moonLight},0)`);
    ctx.fillStyle = g; ctx.fillRect(-cr, -cr, cr * 2, cr * 2);
    ctx.restore();
  }

  // ---------- the live background ----------
  let canvas = null, ctx = null, raf = 0, lastFrame = 0, active = false;
  let hue = 240, chroma = 0.09, target = { h: 240, C: 0.09 }, swell = 0;
  let fft = null;
  const clock0 = performance.now();

  function size() {
    if (!canvas) return;
    const w = innerWidth, h = innerHeight;
    // Drawn at CSS-pixel resolution: it's a soft background, and this keeps it light on high-DPI screens
    if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
  }

  function readSwell() {
    let level = 0;
    try {
      if (typeof analyser !== "undefined" && analyser && typeof audio !== "undefined" && !audio.paused) {
        if (!fft || fft.length !== analyser.frequencyBinCount) fft = new Uint8Array(analyser.frequencyBinCount);
        analyser.getByteFrequencyData(fft);
        level = (fft[0] + fft[1] + fft[2] + fft[3]) / (4 * 255);
      }
    } catch {}
    // Rise quickly with a beat, settle slowly, so the sea breathes rather than twitches
    swell += (level - swell) * (level > swell ? 0.06 : 0.015);
  }

  function render(now, animate) {
    if (animate) {
      const diff = ((target.h - hue + 540) % 360) - 180;
      hue = (hue + diff * 0.04 + 360) % 360;
      chroma += (target.C - chroma) * 0.04;
      readSwell();
    } else {
      hue = target.h; chroma = target.C;
    }
    const t = animate ? (now - clock0) / 1000 : 14;
    drawOcean(ctx, canvas.width, canvas.height, t, hue, chroma, swell);
  }

  function loop(now) {
    raf = requestAnimationFrame(loop);
    const fps = innerWidth < 700 ? 30 : 45;
    if (now - lastFrame < 1000 / fps - 1) return;
    lastFrame = now;
    render(now, true);
  }

  function shouldAnimate() { return active && !document.hidden && !reduceMotion.matches; }
  function refresh() {
    cancelAnimationFrame(raf); raf = 0;
    if (!active) return;
    size();
    if (shouldAnimate()) raf = requestAnimationFrame(loop);
    else render(performance.now(), false); // still image when motion is reduced or the tab is hidden
  }

  function enable() {
    if (!canvas) {
      canvas = document.createElement("canvas");
      canvas.className = "ocean-canvas";
      canvas.setAttribute("aria-hidden", "true");
      const amb = document.querySelector(".ambient");
      if (!amb) return;
      amb.prepend(canvas);
      ctx = canvas.getContext("2d");
    }
    target = seaColour(); hue = target.h; chroma = target.C;
    active = true;
    document.body.classList.add("bg-ocean");
    refresh();
  }
  function disable() {
    active = false;
    cancelAnimationFrame(raf); raf = 0;
    document.body.classList.remove("bg-ocean");
    if (ctx) ctx.clearRect(0, 0, canvas.width, canvas.height);
  }

  function current() { try { return localStorage.getItem(STORE_KEY) === "ocean" ? "ocean" : "velvet"; } catch { return "velvet"; } }
  function setBackground(mode) {
    try { localStorage.setItem(STORE_KEY, mode); } catch {}
    mode === "ocean" ? enable() : disable();
    renderChoice();
  }
  function setSeaTint(on) {
    try { localStorage.setItem(TINT_KEY, on ? "1" : "0"); } catch {}
    target = seaColour();
    document.body.classList.toggle("sea-tinted", on);
    if (active && !shouldAnimate()) refresh();
    drawPreview();
  }

  // Follow the background colour as presets / album colours change
  new MutationObserver(() => {
    target = seaColour();
    if (active && !shouldAnimate()) refresh();
    drawPreview();
  }).observe(root, { attributes: true, attributeFilter: ["style"] });

  addEventListener("resize", () => { if (active) refresh(); });
  document.addEventListener("visibilitychange", refresh);
  reduceMotion.addEventListener?.("change", refresh);

  // ---------- Settings: Background choice ----------
  function drawPreview() {
    const pv = document.getElementById("oceanPreview");
    if (!pv) return;
    const c = seaColour();
    const pctx = pv.getContext("2d");
    pctx.save();
    pctx.scale(pv.width / 320, pv.height / 180);
    drawOcean(pctx, 320, 180, 9, c.h, c.C, 0, false);
    pctx.restore();
  }
  function renderChoice() {
    const mode = current();
    document.querySelectorAll("#bgChoice .bg-option").forEach((b) => {
      const on = b.dataset.bg === mode;
      b.classList.toggle("active", on);
      b.setAttribute("aria-checked", on ? "true" : "false");
      b.tabIndex = on ? 0 : -1;
    });
    const tintRow = document.getElementById("seaTintRow");
    if (tintRow) tintRow.hidden = mode !== "ocean";
  }
  const choice = document.getElementById("bgChoice");
  if (choice) {
    choice.addEventListener("click", (e) => {
      const b = e.target.closest(".bg-option");
      if (b) setBackground(b.dataset.bg);
    });
    choice.addEventListener("keydown", (e) => {
      if (!["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(e.key)) return;
      e.preventDefault();
      const next = current() === "ocean" ? "velvet" : "ocean";
      setBackground(next);
      choice.querySelector(`[data-bg="${next}"]`)?.focus();
    });
    const tintBox = document.getElementById("seaTint");
    if (tintBox) {
      tintBox.checked = matchTheme();
      tintBox.addEventListener("change", () => setSeaTint(tintBox.checked));
    }
    drawPreview();
    renderChoice();
  }
  document.body.classList.toggle("sea-tinted", matchTheme());

  window.VelvetBackground = { set: setBackground, get: current, draw: drawOcean };
  if (current() === "ocean") enable();
})();
