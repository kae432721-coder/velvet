# Velvet

A self-hosted, local-first music streaming, downloading, and library web app with a pitch-black UI, dual-engine audio backend, Web Audio studio, and terminal CLI (`vcli`).

## Features
- **Streaming:** YouTube Music (`ytmusicapi` + `yt-dlp`) with JioSaavn as an extra source. Stream links are cached, the next song in the queue is prepared while the current one plays, and likely songs (top of Home and search, hovered tracks) are prepared in the background.
- **Made for you & endless listening:** a personal mix built from YouTube Music's recommendations for the songs you play most and like. When Up next is about to run out, similar songs are added automatically (the ∞ button turns this off). Start a radio from any song with the radio button.
- **Home in four languages:** English, Hindi, Punjabi and Haryanvi charts, or **All** for a mix of all four.
- **Artists, albums and search filters:** search songs, artists or albums; open artist and album pages; click an artist's name in the player.
- **Downloads:** save songs as `.m4a` files with title, artist and cover art embedded, in `~/Music/Velvet`. Open the folder or show a song in File Explorer from the Downloads page. Optionally download liked songs automatically in the background. Scan folders to add music already on your computer.
- **Playlists:** create, rename, reorder, remove songs (with undo), or import a YouTube / YouTube Music playlist from its link.
- **Lyrics:** synced lyrics from lrclib, with YouTube Music as a second source (good for Indian songs). Fullscreen lyrics and a focus mode with a visualizer.
- **Look & sound:** crushed-velvet theme with 10 background colours (or colours from the album art), a custom gradient builder, 5-band equalizer, slowed + reverb, crossfade and sleep timer.
- **Phone mode (optional):** start with `Start-Velvet-Phone.bat` (or `./start.sh phone`) to use Velvet from devices on your Wi-Fi. Phones log in with a password you set in Settings; computer-only actions stay on the computer.
- **Terminal client (`vcli`):** search, stream via `ffplay`, and download from the command line.

## Prerequisites
- Python 3.10+
- `ffmpeg`

## Quick Start

### Linux / macOS
```bash
git clone https://github.com/kae432721-coder/velvet.git
cd velvet
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
./start.sh
```
Open `http://127.0.0.1:8000` in your browser.

### Windows (PowerShell)
```powershell
winget install Gyan.FFmpeg
git clone https://github.com/kae432721-coder/velvet.git
cd velvet
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
```
Double-click `Start-Velvet.bat` to start the server (in a minimised window) and open Velvet in an Edge app window. If the server can't start, the window shows why; details are also written to `velvet.log`. Use `Start-Velvet-Phone.bat` instead to allow phones on your Wi-Fi.

## The `velvet` command (Windows)

Set it up once, from the Velvet folder:

```powershell
powershell -ExecutionPolicy Bypass -File tools\install-velvet-command.ps1
```

Then, in any new PowerShell or Command Prompt window:

| Command | What it does |
|---|---|
| `velvet` | Runs Velvet in this terminal with its live log and opens the app. Ctrl+C stops it. |
| `velvet phone` | The same, in phone mode (phones on your Wi-Fi log in with your password). |
| `velvet start` | Runs Velvet in the background instead (minimised window, log in `velvet.log`). |
| `velvet stop` / `velvet restart` | Stops, or stops and starts again (`velvet restart phone` for phone mode). |
| `velvet status` | Running? Which mode? How fast are song lookups? Auto-download progress. |
| `velvet logs` | The end of `velvet.log` (`velvet logs -f` keeps watching). |
| `velvet update` | Pulls the latest code, updates packages and restarts Velvet if it was running. |
| `velvet test` | Runs the test suite. |

If your PowerShell profile already has its own `velvet` function, the installer shows it and offers to rename it to `velvet-old` (after backing up the profile). Remove the command again with `... install-velvet-command.ps1 -Uninstall`.

## Terminal CLI (`vcli`)
```bash
source venv/bin/activate
python cli.py
```

## Keyboard Shortcuts
- `Space` — Play / Pause
- `Ctrl + K` — Quick Search Modal
- `Left / Right` — Seek -5s / +5s
- `M` — Mute / Unmute

## Testing & performance

```bash
pip install -r requirements.txt -r requirements-dev.txt
python -m pytest -q          # offline backend tests (fake YouTube/lyrics, temporary database)
python tools/bench.py        # timings against your running server (start Velvet first)
```

Tests also run automatically on GitHub for every push (see `.github/workflows/tests.yml`).

## Privacy & security
- Velvet listens only on `127.0.0.1` unless you start it in phone mode, and refuses requests addressed to other host names (protects against DNS-rebinding attacks from websites).
- Other websites can't call Velvet's API or change your library (origin checks), and the image proxy only loads album art from music services.
- In phone mode, passwords are stored hashed (PBKDF2), sessions use HttpOnly cookies, and repeated wrong passwords are blocked for 10 minutes.
