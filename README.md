# Velvet

**Your own private music player.** Velvet runs on your computer and keeps your library on your computer. There's no account, no sign-up and no cloud. Each person installs their own copy, and what they listen to stays with them.

- Stream and search millions of songs in English, Hindi, Punjabi and Haryanvi.
- A personal "Made for you" mix that learns from what you play and like.
- Download songs as normal music files you keep forever.
- Lyrics, playlists, artist pages, an equalizer and a crushed-velvet look.

---

## Install

### Windows (easiest)

1. **Download Velvet:** on this page click **Code → Download ZIP**, then unzip it somewhere permanent, for example `Documents\Velvet`. Or use the latest zip from **Releases**.
2. **Double-click `Install-Velvet.bat`.** It checks for Python and ffmpeg (and offers to install them for you), sets Velvet up, and adds a **Velvet** shortcut to your desktop and Start menu.
3. **Open Velvet** from the shortcut. It opens in its own window.

Prefer git? `git clone https://github.com/kae432721-coder/velvet.git`, then double-click `Install-Velvet.bat` in that folder.

### macOS and Linux

```bash
git clone https://github.com/kae432721-coder/velvet.git
cd velvet
./install.sh
velvet
```

The installer tells you if Python 3.10+ or ffmpeg is missing and how to install them (`brew install python ffmpeg` on macOS, `sudo apt install python3 python3-venv ffmpeg` on Debian/Ubuntu).

### What you need

- Windows 10/11, macOS or Linux
- Python 3.10 or newer (the Windows installer can install it)
- ffmpeg, only for downloading songs (the Windows installer can install it)
- An internet connection while you listen

---

## What Velvet does

- **Home:** the most played songs in English, Hindi, Punjabi and Haryanvi, or **All** for a mix of the four.
- **Made for you:** a mix built from the songs you play most and like, refreshed as you listen.
- **Never runs out:** when Up next is nearly finished, similar songs are added. The ∞ button in the player turns this off. The radio button lines up songs like the one playing.
- **Search** songs, artists or albums (Ctrl+K), and open artist and album pages. Click an artist's name in the player to see more of their music.
- **Downloads:** save songs as `.m4a` files with title, artist and cover art inside, in your `Music\Velvet` folder. Downloaded songs start instantly and play offline. Turn on **Download liked songs automatically** to save everything you like. The Downloads page shows where the files are and can open the folder for you.
- **Playlists:** create, rename, reorder, remove songs (with undo), or import an existing playlist by pasting its link.
- **Lyrics** that follow the song, plus a fullscreen lyrics view and a focus mode with a visualizer.
- **Look and sound:** a velvet or live ocean-waves background (a moonlit sea that swells with the bass), 10 background colours (or colours from the album art), a 5-band equalizer, slowed + reverb, crossfade and a sleep timer.
- **Keyboard:** press `?` in Velvet to see every shortcut. `Space` plays or pauses, `←`/`→` seek, `↑`/`↓` change volume.

The first time you play a song it can take a few seconds to start. After that it's fast, and Velvet prepares the songs you're likely to play next in the background.

---

## The `velvet` command

The installers add a `velvet` command you can type in any new terminal window.

| Command | What it does |
|---|---|
| `velvet` | Starts Velvet in this terminal (with its live log) and opens the app. Ctrl+C stops it. |
| `velvet phone` | The same, but phones on your Wi-Fi can use it too (see below). |
| `velvet status` | Is it running, and in which mode. |
| `velvet update` | Gets the latest version (for copies downloaded with git). |
| `velvet help` | Lists every command. |

Windows also has `velvet start` (run in the background), `velvet stop`, `velvet restart` and `velvet logs`.

On Windows, `Start-Velvet.bat` (what the desktop shortcut runs) does the same as `velvet start`.

---

## Use it on your phone, at home

Velvet normally accepts connections only from the computer it runs on. To listen from your phone on the same Wi-Fi:

1. In Velvet, open **Settings → Use Velvet on your phone** and set a password.
2. Start Velvet with `velvet phone` (or `Start-Velvet-Phone.bat` on Windows). If Windows asks whether Python may use private networks, choose **Allow**.
3. On your phone, open the address shown in that Settings section and log in.

Phone mode works on your home network only. Velvet isn't designed to be put on the internet, and doesn't need to be.

---

## Your data stays on your computer

| What | Where |
|---|---|
| Your library: likes, playlists, history, settings | `velvet.db` in your user folder: `%APPDATA%\Velvet` on Windows, `~/Library/Application Support/Velvet` on macOS, `~/.local/share/Velvet` on Linux. Copies set up before this change keep `velvet.db` in the Velvet folder. |
| Downloaded songs | `Music\Velvet` in your home folder |
| Theme, volume and equalizer | Your browser's storage for Velvet |

**Back up your library** by copying `velvet.db` somewhere safe. To move to a new computer, install Velvet there and copy `velvet.db` into the same place.

Velvet has no accounts, no analytics and no tracking. To find and play music it contacts public music catalogues, a lyrics service and album-art servers, the same way a browser would.

### Security

- Velvet listens only on your computer (`127.0.0.1`) unless you start phone mode.
- Websites you visit can't control Velvet or read your library: requests from other sites and other host names are refused.
- Requests relayed through tunnel tools (such as ngrok) are recognised and not treated as coming from your computer.
- In phone mode, the password is stored scrambled (PBKDF2), sessions use secure cookies, and repeated wrong passwords are blocked for 10 minutes. Opening folders and scanning only work on the computer itself.

---

## Updating

- **Downloaded with git:** run `velvet update`, then restart Velvet.
- **Downloaded as a zip:** download the new zip, unpack it over your Velvet folder, and run `Install-Velvet.bat` (or `./install.sh`) again. Your library is stored separately, so nothing is lost.

---

## Troubleshooting

| Problem | Fix |
|---|---|
| Velvet doesn't open | Run `velvet` in a terminal to see the error, or `velvet logs` / open `velvet.log` in the Velvet folder. |
| "Port 8000 is in use" | Velvet is probably already running somewhere. Run `velvet stop`, then start it again. |
| Downloads fail | ffmpeg is missing. Windows: `winget install Gyan.FFmpeg`. Then restart Velvet. |
| A song takes a while to start | Normal for the first play of a song. Downloaded songs and the next song in the queue start instantly. |
| "Python wasn't found" | Install Python 3.10+ from python.org (on Windows tick **Add python.exe to PATH**) and run the installer again. |
| My phone can't connect | Start with `velvet phone`, make sure both devices are on the same Wi-Fi, allow Python through the Windows firewall, and use the address from Settings. |

---

## For developers

```bash
pip install -r requirements.txt -r requirements-dev.txt
python -m pytest -q        # backend tests; the music service, lyrics and downloads are faked, nothing is sent online
python tools/bench.py      # timings against a running copy
```

Tests run automatically on GitHub for every push (`.github/workflows/tests.yml`).

| Folder | What's in it |
|---|---|
| `backend/main.py` | The server (FastAPI) |
| `frontend/` | The app: `app.js` (player and library), `ux.js` (feedback, volume, shortcuts), `browse.js` (playlists, artists, phone settings), `ocean.js` (the ocean background), `theme.css` |
| `tools/` | Installers, the `velvet` command and the benchmark |
| `tests/` | Backend tests |
| `cli.py` | A small terminal client: `python cli.py` |

---

## Personal use

Velvet is for listening to music on your own devices. Please support the artists you love, respect the terms of the services you use, and don't host Velvet publicly or share downloaded music.

## Credits

Built with [FastAPI](https://fastapi.tiangolo.com/), [yt-dlp](https://github.com/yt-dlp/yt-dlp), [ytmusicapi](https://github.com/sigma67/ytmusicapi), [mutagen](https://github.com/quodlibet/mutagen), lyrics from [LRCLIB](https://lrclib.net/), icons by [Lucide](https://lucide.dev/), and the [Bricolage Grotesque](https://fonts.google.com/specimen/Bricolage+Grotesque) typeface.

## License

MIT, see [LICENSE](LICENSE).
