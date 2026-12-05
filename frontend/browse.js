/* Velvet browsing: playlists you can edit and import, search by artist/album, artist & album pages.
   Loaded after app.js and ux.js. */
(function initVelvetBrowse() {
  const json = async (res) => {
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || `Request failed (${res.status})`);
    return data;
  };
  const post = (url, body) => fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) }).then(json);

  // =========================================================
  // Playlists: cover collage, rename, remove, reorder, import
  // =========================================================
  function collage(tracks) {
    const arts = tracks.map(t => artFor(t)).filter(a => a !== FALLBACK_ART).slice(0, 4);
    if (!arts.length) return `<div class="pl-cover pl-cover-empty"></div>`;
    if (arts.length < 4) return `<div class="pl-cover"><img src="${esc(arts[0])}" alt="" /></div>`;
    return `<div class="pl-cover pl-cover-4">${arts.map(a => `<img src="${esc(a)}" alt="" />`).join("")}</div>`;
  }

  window.loadPlaylists = async function () {
    const data = await fetch("/api/playlists").then(r => r.json());
    const grid = document.getElementById("playlistsGrid");
    grid.innerHTML = "";
    grid.className = "pl-grid";
    if (!data.playlists.length) {
      grid.innerHTML = `<p class="muted">No playlists yet. Create one, or import a playlist from YouTube or YouTube Music with its link.</p>`;
      document.getElementById("activePlaylistView").classList.add("hidden");
      return;
    }
    data.playlists.forEach(pl => {
      const card = document.createElement("button");
      card.className = `pl-card ${activePlaylistId === pl.id ? "is-open" : ""}`;
      card.innerHTML = `${collage(pl.tracks)}<span class="pl-name">${esc(pl.name)}</span><span class="pl-count">${pl.count} song${pl.count === 1 ? "" : "s"}</span>`;
      card.addEventListener("click", () => openPlaylistView(pl));
      grid.appendChild(card);
    });
    if (activePlaylistId) {
      const open = data.playlists.find(p => p.id === activePlaylistId);
      if (open) renderPlaylistTracks(open);
    }
  };

  function renderPlaylistTracks(pl) {
    const box = document.getElementById("activePlaylistTracks");
    box.innerHTML = "";
    if (!pl.tracks.length) {
      box.innerHTML = `<p class="muted">This playlist is empty. Use the + button on any song to add it here.</p>`;
      return;
    }
    pl.tracks.forEach((t, idx) => {
      const row = document.createElement("div");
      row.className = "track-row";
      row.dataset.trackId = t.id;
      row.innerHTML = `
        <img src="${esc(artFor(t))}" alt="" />
        <div class="row-meta"><div class="row-title">${esc(t.title)}</div><div class="row-artist">${esc(t.artist)}</div></div>
        <div class="row-actions">
          <button class="icon-btn pl-up" data-tip="Move up" ${idx === 0 ? "disabled" : ""}><i data-lucide="chevron-up"></i></button>
          <button class="icon-btn pl-down" data-tip="Move down" ${idx === pl.tracks.length - 1 ? "disabled" : ""}><i data-lucide="chevron-down"></i></button>
          <button class="icon-btn pl-remove" data-tip="Remove from playlist"><i data-lucide="x"></i></button>
        </div>`;
      row.addEventListener("click", (e) => { if (!e.target.closest(".row-actions")) playFromList(pl.tracks, idx); });
      makeKeyboardPlayable(row, `${t.title} by ${t.artist}`);
      const move = async (delta) => {
        const order = pl.tracks.map(x => x.id);
        [order[idx], order[idx + delta]] = [order[idx + delta], order[idx]];
        try {
          await post(`/api/playlists/${pl.id}/order`, { track_ids: order });
          [pl.tracks[idx], pl.tracks[idx + delta]] = [pl.tracks[idx + delta], pl.tracks[idx]];
          renderPlaylistTracks(pl);
        } catch (err) { toast(err.message, { type: "error" }); }
      };
      row.querySelector(".pl-up").addEventListener("click", (e) => { e.stopPropagation(); if (idx > 0) move(-1); });
      row.querySelector(".pl-down").addEventListener("click", (e) => { e.stopPropagation(); if (idx < pl.tracks.length - 1) move(1); });
      row.querySelector(".pl-remove").addEventListener("click", async (e) => {
        e.stopPropagation();
        await fetch(`/api/playlists/${pl.id}/tracks/${encodeURIComponent(t.id)}`, { method: "DELETE" });
        const removed = pl.tracks.splice(idx, 1)[0];
        renderPlaylistTracks(pl);
        loadPlaylists();
        toast(`Removed "${removed.title}"`, { action: { label: "Undo", onClick: async () => {
          await post(`/api/playlists/${pl.id}/tracks`, removed);
          // put it back where it was
          const order = pl.tracks.map(x => x.id); order.splice(idx, 0, removed.id);
          await post(`/api/playlists/${pl.id}/order`, { track_ids: order }).catch(() => {});
          pl.tracks.splice(idx, 0, removed);
          renderPlaylistTracks(pl); loadPlaylists();
        } } });
      });
      box.appendChild(row);
    });
    lucide.createIcons();
  }

  window.openPlaylistView = function (pl) {
    activePlaylistId = pl.id;
    document.querySelectorAll(".pl-card").forEach(c => c.classList.remove("is-open"));
    document.getElementById("activePlaylistView").classList.remove("hidden");
    document.getElementById("activePlaylistTitle").textContent = pl.name;
    renderPlaylistTracks(pl);
    document.getElementById("playPlaylistBtn").onclick = () => { if (pl.tracks.length) playFromList(pl.tracks, 0); };
    document.getElementById("renamePlaylistBtn").onclick = async () => {
      const name = await askText("Rename playlist", pl.name, "Rename");
      if (!name) return;
      try {
        await post(`/api/playlists/${pl.id}/rename`, { name });
        pl.name = name;
        document.getElementById("activePlaylistTitle").textContent = name;
        loadPlaylists();
        toast(`Renamed to "${name}"`);
      } catch (err) { toast(err.message, { type: "error" }); }
    };
    document.getElementById("deletePlaylistBtn").onclick = async () => {
      if (!(await confirmDialog(`Delete the playlist "${pl.name}"?`, "The songs stay in your library.", "Delete playlist"))) return;
      await fetch(`/api/playlists/${pl.id}`, { method: "DELETE" });
      activePlaylistId = null;
      document.getElementById("activePlaylistView").classList.add("hidden");
      loadPlaylists();
      toast(`Deleted "${pl.name}"`);
    };
    document.getElementById("activePlaylistView").scrollIntoView({ behavior: "smooth", block: "start" });
  };

  document.getElementById("importPlaylistBtn")?.addEventListener("click", async () => {
    const link = await askText("Import a playlist", "Paste a YouTube or YouTube Music playlist link", "Import");
    if (!link) return;
    const dismiss = toast("Importing playlist…", { duration: 60000 });
    try {
      const res = await post("/api/playlists/import", { url: link });
      dismiss();
      toast(`Imported "${res.name}" with ${res.added} song${res.added === 1 ? "" : "s"}`);
      activePlaylistId = res.id;
      await loadPlaylists();
      const data = await fetch("/api/playlists").then(r => r.json());
      const pl = data.playlists.find(p => p.id === res.id);
      if (pl) openPlaylistView(pl);
    } catch (err) {
      dismiss();
      toast(err.message, { type: "error" });
    }
  });

  // =========================================================
  // Search by songs / artists / albums
  // =========================================================
  let searchKind = "songs";
  const origDoSearch = window.doSearch;
  window.doSearch = async function (q, container, source = "ytm") {
    if (container?.id !== "cmdResults" || searchKind === "songs") return origDoSearch(q, container, source);
    if (!q.trim()) { container.innerHTML = ""; return; }
    container.innerHTML = `<p class="muted" style="padding:12px">Searching ${searchKind} for "${esc(q)}"…</p>`;
    try {
      const data = await fetch(`/api/search/${searchKind}?q=${encodeURIComponent(q)}`).then(json);
      renderBrowseResults(container, data.results || [], searchKind);
    } catch (err) {
      container.innerHTML = `<p class="muted" style="padding:12px">Search failed: ${esc(err.message)}</p>`;
    }
  };
  document.querySelectorAll("#searchKinds .pill").forEach(btn => btn.addEventListener("click", () => {
    searchKind = btn.dataset.kind;
    document.querySelectorAll("#searchKinds .pill").forEach(b => {
      b.classList.toggle("active", b === btn);
      b.setAttribute("aria-selected", b === btn ? "true" : "false");
    });
    const input = document.getElementById("cmdInput");
    input.placeholder = { songs: "Find a song…", artists: "Find an artist…", albums: "Find an album…" }[searchKind];
    input.focus();
    if (input.value.trim()) doSearch(input.value, document.getElementById("cmdResults"));
  }));

  function renderBrowseResults(container, items, kind) {
    container.innerHTML = "";
    if (!items.length) { container.innerHTML = `<p class="muted" style="padding:12px">No ${kind} found. Try a different spelling.</p>`; return; }
    items.forEach(it => {
      const row = document.createElement("button");
      row.className = `browse-row browse-${kind}`;
      const sub = kind === "artists" ? "Artist" : [it.artist, it.year].filter(Boolean).join(", ");
      row.innerHTML = `<img src="${esc(it.thumbnail || FALLBACK_ART)}" alt="" /><span class="browse-meta"><span class="browse-name">${esc(it.name || it.title)}</span><span class="browse-sub">${esc(sub)}</span></span>`;
      row.addEventListener("click", () => {
        document.getElementById("cmdModal").classList.add("hidden");
        kind === "artists" ? openArtist(it.id) : openAlbum(it.id);
      });
      container.appendChild(row);
    });
  }

  // =========================================================
  // Artist & album pages
  // =========================================================
  const col = {
    art: document.getElementById("colArt"), kind: document.getElementById("colKind"),
    title: document.getElementById("colTitle"), sub: document.getElementById("colSub"),
    tracks: document.getElementById("colTracks"), albums: document.getElementById("colAlbums"),
    albumsTitle: document.getElementById("colAlbumsTitle"),
    play: document.getElementById("colPlay"), radio: document.getElementById("colRadio"),
  };

  function showCollection(route) {
    document.querySelectorAll(".view").forEach(v => v.classList.toggle("active", v.id === "view-collection"));
    document.querySelectorAll(".nav-item").forEach(b => b.classList.remove("active"));
    if (location.hash !== route) history.pushState(null, "", route);
    document.querySelector(".main-content")?.scrollTo({ top: 0 });
    col.title.textContent = "Loading…"; col.sub.textContent = ""; col.kind.textContent = "";
    col.tracks.innerHTML = ""; col.albums.innerHTML = ""; col.albumsTitle.classList.add("hidden");
    col.art.src = FALLBACK_ART;
  }

  async function openArtist(id) {
    showCollection(`#artist/${id}`);
    try {
      const a = await fetch(`/api/artist/${encodeURIComponent(id)}`).then(json);
      col.kind.textContent = "Artist";
      col.title.textContent = a.name;
      col.sub.textContent = a.description ? a.description.split(/(?<=\.)\s/)[0] : "";
      col.art.src = a.thumbnail || FALLBACK_ART;
      col.art.classList.add("is-round");
      renderTrackList(col.tracks, a.songs);
      col.play.onclick = () => a.songs.length && playFromList(a.songs, 0);
      col.radio.onclick = () => a.songs[0] && startRadio(a.songs[0]);
      col.albumsTitle.classList.toggle("hidden", !a.albums.length);
      a.albums.forEach(al => {
        const card = document.createElement("button");
        card.className = "col-album";
        card.innerHTML = `<img src="${esc(al.thumbnail || FALLBACK_ART)}" alt="" /><span class="col-album-title">${esc(al.title)}</span><span class="col-album-year">${esc(al.year)}</span>`;
        card.addEventListener("click", () => openAlbum(al.id));
        col.albums.appendChild(card);
      });
    } catch (err) {
      col.title.textContent = "Couldn't load this artist";
      col.sub.textContent = err.message;
    }
  }

  async function openAlbum(id) {
    showCollection(`#album/${id}`);
    col.art.classList.remove("is-round");
    try {
      const al = await fetch(`/api/album/${encodeURIComponent(id)}`).then(json);
      col.kind.textContent = "Album";
      col.title.textContent = al.title;
      col.sub.textContent = [al.artist, al.year, `${al.tracks.length} songs`].filter(Boolean).join(", ");
      col.art.src = al.thumbnail || FALLBACK_ART;
      renderTrackList(col.tracks, al.tracks);
      col.play.onclick = () => al.tracks.length && playFromList(al.tracks, 0);
      col.radio.onclick = () => al.tracks[0] && startRadio(al.tracks[0]);
    } catch (err) {
      col.title.textContent = "Couldn't load this album";
      col.sub.textContent = err.message;
    }
  }
  window.openArtist = openArtist;
  window.openAlbum = openAlbum;

  // Click the artist's name in the player to open their page
  const playerArtist = document.getElementById("playerArtist");
  if (playerArtist) {
    playerArtist.classList.add("is-link");
    playerArtist.setAttribute("role", "link");
    playerArtist.tabIndex = 0;
    playerArtist.title = "Open artist page";
    const go = async () => {
      const name = state.currentTrack?.artist;
      if (!name || name === "Local File") return;
      try { openArtist((await fetch(`/api/artist-by-name?name=${encodeURIComponent(name)}`).then(json)).id); }
      catch (err) { toast(err.message, { type: "error" }); }
    };
    playerArtist.addEventListener("click", go);
    playerArtist.addEventListener("keydown", (e) => { if (e.key === "Enter") go(); });
  }

  // Back/forward and refresh for artist & album pages
  function routeFromHash() {
    const m = location.hash.match(/^#(artist|album)\/(.+)$/);
    if (!m) return false;
    m[1] === "artist" ? openArtist(decodeURIComponent(m[2])) : openAlbum(decodeURIComponent(m[2]));
    return true;
  }
  window.addEventListener("popstate", routeFromHash);
  routeFromHash();

  // =========================================================
  // Settings: use Velvet on your phone (opt-in, password protected)
  // =========================================================
  const phoneBody = document.getElementById("phoneBody");
  async function renderPhoneCard() {
    if (!phoneBody) return;
    let st;
    try { st = await fetch("/api/lan").then(json); } catch { phoneBody.innerHTML = `<p class="muted">Couldn't check phone access.</p>`; return; }
    if (!st.on_this_computer) {
      phoneBody.innerHTML = `<p class="phone-text">You're using Velvet from another device. Music plays on this device.</p>
        <div class="phone-actions"><button class="v-btn v-btn-ghost" id="phoneLogout">Log out on this device</button></div>`;
      document.getElementById("phoneLogout").onclick = async () => { await fetch("/api/logout", { method: "POST" }); location.href = "/login.html"; };
      return;
    }
    const pwForm = `
      <form class="phone-pw" id="phonePwForm">
        <input type="password" id="phonePw" minlength="8" required placeholder="${st.has_password ? "New password" : "Choose a password (8+ characters)"}" autocomplete="new-password" aria-label="Phone password" />
        <button class="v-btn v-btn-primary" type="submit">${st.has_password ? "Change password" : "Set password"}</button>
      </form>`;
    if (!st.enabled) {
      phoneBody.innerHTML = `
        <p class="phone-text">Right now only this computer can use Velvet. To listen from your phone on the same Wi-Fi,
          close Velvet and start it with <strong>Start-Velvet-Phone.bat</strong> instead. Phones then log in with a password.</p>
        <p class="phone-text">${st.has_password ? "A phone password is set." : "Set the password first:"}</p>${pwForm}`;
    } else {
      const addr = st.addresses.length
        ? st.addresses.map(a => `<code class="phone-addr">${esc(a)}</code>`).join(" ")
        : `<span>Couldn't find this computer's Wi-Fi address. Check that it's connected to Wi-Fi.</span>`;
      phoneBody.innerHTML = `
        <p class="phone-text">Phone mode is on. On your phone, connect to the same Wi-Fi and open:</p>
        <p class="phone-text">${addr}</p>
        <p class="phone-text">${st.has_password ? `Phones log in with your password. ${st.signed_in_devices} device${st.signed_in_devices === 1 ? " is" : "s are"} signed in.`
                                                 : "<strong>Set a password</strong> so your phone can log in. Until then nobody else can get in."}</p>
        ${pwForm}
        ${st.signed_in_devices ? `<div class="phone-actions"><button class="v-btn v-btn-ghost" id="phoneSignOutAll">Sign out all phones</button></div>` : ""}`;
    }
    document.getElementById("phonePwForm")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        await post("/api/lan/password", { password: document.getElementById("phonePw").value });
        toast(st.has_password ? "Password changed. Phones need to log in again." : "Password set");
        renderPhoneCard();
      } catch (err) { toast(err.message, { type: "error" }); }
    });
    document.getElementById("phoneSignOutAll")?.addEventListener("click", async () => {
      const r = await fetch("/api/lan/sessions", { method: "DELETE" }).then(json);
      toast(`Signed out ${r.signed_out} device${r.signed_out === 1 ? "" : "s"}`);
      renderPhoneCard();
    });
  }
  const prevSwitch = window.switchView;
  window.switchView = function (name) { prevSwitch(name); if (name === "settings") renderPhoneCard(); };
  if (location.hash === "#settings") renderPhoneCard();

  // A phone whose session expired gets sent back to the login page
  const origFetch = window.fetch;
  window.fetch = async (...args) => {
    const res = await origFetch(...args);
    if (res.status === 401 && String(args[0]).startsWith("/api/") && !String(args[0]).startsWith("/api/login")) {
      location.href = "/login.html";
    }
    return res;
  };
})();
