<p align="center">
  <img src="assets/readme/hero.svg" width="100%" alt="Velvet: the word velvet over a moonlit sea at night, with rolling waves">
</p>

<p align="center">
  <b>Stream, download and sing along, on a player that lives on your own computer.</b><br>
  No account. No sign-up. No cloud. Your library never leaves your device.
</p>

<p align="center">
  <img alt="Windows, macOS and Linux" src="https://img.shields.io/badge/runs_on-Windows%20%7C%20macOS%20%7C%20Linux-d6ae6b?style=flat-square&labelColor=0d1730">
  <img alt="Python 3.10 or newer" src="https://img.shields.io/badge/python-3.10+-d6ae6b?style=flat-square&labelColor=0d1730">
  <img alt="Private by design" src="https://img.shields.io/badge/data-stays_on_your_device-d6ae6b?style=flat-square&labelColor=0d1730">
  <img alt="MIT licence" src="https://img.shields.io/badge/license-MIT-d6ae6b?style=flat-square&labelColor=0d1730">
</p>

<p align="center">
  <a href="#install"><b>Install</b></a>&nbsp;&nbsp;&nbsp;
  <a href="#what-velvet-does"><b>Features</b></a>&nbsp;&nbsp;&nbsp;
  <a href="#the-velvet-command"><b>Command</b></a>&nbsp;&nbsp;&nbsp;
  <a href="#listen-on-your-phone"><b>Phone</b></a>&nbsp;&nbsp;&nbsp;
  <a href="#your-data-stays-on-your-computer"><b>Privacy</b></a>&nbsp;&nbsp;&nbsp;
  <a href="#troubleshooting"><b>Help</b></a>
</p>

<br>

<table>
  <tr>
    <td width="33%" valign="top">
      <h3>Millions of songs</h3>
      Search and stream in English, Hindi, Punjabi and Haryanvi, with artist and album pages and lyrics that follow the song.
    </td>
    <td width="33%" valign="top">
      <h3>Made for you</h3>
      A mix that learns from what you play and like, and an Up next that never runs dry.
    </td>
    <td width="33%" valign="top">
      <h3>Yours to keep</h3>
      Download songs as ordinary music files with covers and titles inside. They start instantly and play offline.
    </td>
  </tr>
  <tr>
    <td width="33%" valign="top">
      <h3>A sea that listens</h3>
      Choose crushed velvet or a live, moonlit ocean whose waves swell with the bass of the song playing.
    </td>
    <td width="33%" valign="top">
      <h3>On your phone, anywhere</h3>
      Use it on your phone at home, or anywhere through your own private Tailscale network, behind your password.
    </td>
    <td width="33%" valign="top">
      <h3>Private by design</h3>
      No accounts, no analytics, no tracking. Each person runs their own copy.
    </td>
  </tr>
</table>

<br>

## Install

> [!TIP]
> Velvet takes about five minutes to set up, and the installers do the fiddly parts for you.

### Windows

1. **Download Velvet.** Click **Code → Download ZIP** at the top of this page, then unzip it somewhere permanent, such as `Documents\Velvet`. Or use the latest zip from **Releases**.
2. **Double-click `Install-Velvet.bat`.** It checks for Python and ffmpeg, offers to install them for you, sets Velvet up, and adds a **Velvet** shortcut to your desktop and Start menu.
3. **Open Velvet** from the shortcut. It opens in its own window.

Prefer git? Run `git clone https://github.com/kae432721-coder/velvet.git`, then double-click `Install-Velvet.bat` in that folder. Copies made with git can update themselves with `velvet update`.

### macOS and Linux

```bash
git clone https://github.com/kae432721-coder/velvet.git
cd velvet
./install.sh
velvet
```

The installer tells you if Python 3.10+ or ffmpeg is missing and how to install them: `brew install python ffmpeg` on macOS, or `sudo apt install python3 python3-venv ffmpeg` on Debian and Ubuntu.

### What you need

| | |
|---|---|
| **System** | Windows 10 or 11, macOS, or Linux |
| **Python** | 3.10 or newer (the Windows installer can install it) |
| **ffmpeg** | Only for downloading songs (the Windows installer can install it) |
| **Internet** | While you stream. Downloaded songs play offline. |

<br>

## What Velvet does

- **Home** shows the most played songs in English, Hindi, Punjabi and Haryanvi, or **All** for a mix of the four.
- **Made for you** is built from the songs you play most and like, and refreshes as you listen.
- **Up next never runs out.** When it's nearly finished, similar songs are added. The ∞ button in the player turns this off, and the radio button lines up songs like the one playing.
- **Search** songs, artists or albums with Ctrl+K. Click an artist's name in the player to see more of their music.
- **Downloads** are saved as `.m4a` files in your `Music\Velvet` folder, with title, artist and cover art inside. Turn on **Download liked songs automatically** to keep everything you like. The Downloads page shows where the files are and can open the folder for you.
- **Playlists** can be created, renamed and reordered, with undo when you remove a song. You can also import an existing playlist by pasting its link.
- **Lyrics** follow the song, with a fullscreen lyrics view and a focus mode with a visualizer.
- **Look and sound:** a velvet or live ocean-waves background, 10 background colours (or colours from the album art), a 5-band equalizer, slowed + reverb, crossfade and a sleep timer.
- **Keyboard:** press `?` in Velvet to see every shortcut. `Space` plays or pauses, `←` and `→` seek, `↑` and `↓` change the volume.

> [!NOTE]
> The first time you play a song it can take a few seconds to start. After that it's fast, and Velvet prepares the songs you're likely to play next in the background.

### The ocean background

Turn it on in **Settings → Background → Ocean waves**. The sea is night blue, or tick **Colour the sea with the background colour** to tint it with your chosen colour or the album's colours. It pauses when Velvet is in a hidden tab, and shows a still picture if your device is set to reduce motion.

<br>

## The `velvet` command

The installers add a `velvet` command you can type in any new terminal window.

| Command | What it does |
|---|---|
| `velvet` | Starts Velvet in this terminal, with its live log, and opens the app. Ctrl+C stops it. |
| `velvet phone` | The same, but your phone can use it too (see below). |
| `velvet status` | Shows whether it's running, and in which mode. |
| `velvet update` | Gets the latest version, for copies downloaded with git. |
| `velvet help` | Lists every command. |

Windows also has `velvet start` (run in the background), `velvet stop`, `velvet restart` and `velvet logs`. The desktop shortcut, `Start-Velvet.bat`, does the same as `velvet start`.

<br>

## Listen on your phone

Velvet normally accepts connections only from the computer it runs on.

### At home, on your Wi-Fi

1. In Velvet, open **Settings → Use Velvet on your phone** and set a password.
2. Start Velvet with `velvet phone`, or `Start-Velvet-Phone.bat` on Windows. If Windows asks whether Python may use private networks, choose **Allow**.
3. On your phone, open the **At home** address shown in Settings and log in.

### Away from home, with Tailscale

[Tailscale](https://tailscale.com/) connects your own devices in a private network, so your phone can reach Velvet on your home computer from anywhere, while nobody else on the internet can see it. There are no router settings to change and nothing is put online.

1. Install Tailscale on your computer and your phone, and sign in to both with the same account. The free personal plan is enough.
2. Start Velvet with `velvet phone`. It finds your Tailscale address by itself.
3. In **Settings → Use Velvet on your phone**, open the **Away from home** address (like `http://my-pc.tail1234.ts.net:8000`) on your phone, with Tailscale switched on, and log in.

> [!IMPORTANT]
> Songs play through your home computer's internet connection, so it needs to be on, awake and running Velvet while you listen.

<details>
<summary><b>Phone can't connect over Tailscale?</b></summary>
<br>

Windows Firewall is probably blocking it. Allow Velvet for your Tailscale devices only by running this once in PowerShell as administrator:

```powershell
New-NetFirewallRule -DisplayName "Velvet over Tailscale" -Direction Inbound -Protocol TCP -LocalPort 8000 -RemoteAddress 100.64.0.0/10 -Action Allow
```

This only lets in connections from Tailscale addresses, so it doesn't open Velvet on other networks, such as café Wi-Fi.
</details>

Velvet isn't designed to be put on the public internet, and with Tailscale it doesn't need to be.

<br>

## Your data stays on your computer

| What | Where |
|---|---|
| **Your library:** likes, playlists, history, settings | `velvet.db` in your user folder: `%APPDATA%\Velvet` on Windows, `~/Library/Application Support/Velvet` on macOS, `~/.local/share/Velvet` on Linux. Older copies keep it in the Velvet folder. |
| **Downloaded songs** | `Music\Velvet` in your home folder |
| **Theme, volume and equalizer** | Your browser's storage for Velvet |

**Back up your library** by copying `velvet.db` somewhere safe. To move to a new computer, install Velvet there and copy `velvet.db` into the same place.

Velvet has no accounts, no analytics and no tracking. To find and play music it contacts public music catalogues, a lyrics service and album-art servers, the same way a browser would.

<details>
<summary><b>How Velvet keeps your copy safe</b></summary>
<br>

- Velvet listens only on your computer (`127.0.0.1`) unless you start phone mode, which allows your home Wi-Fi and your own Tailscale devices, always behind your password.
- Websites you visit can't control Velvet or read your library: requests from other sites and other host names are refused.
- Requests relayed through tunnel tools such as ngrok are recognised and not treated as coming from your computer.
- In phone mode, the password is stored scrambled (PBKDF2), sessions use secure cookies, and repeated wrong passwords are blocked for 10 minutes. Opening folders and scanning only work on the computer itself.
</details>

<br>

## Updating

- **Downloaded with git:** run `velvet update`, then restart Velvet.
- **Downloaded as a zip:** download the new zip, unpack it over your Velvet folder, and run `Install-Velvet.bat` (or `./install.sh`) again. Your library is stored separately, so nothing is lost.

<br>

## Troubleshooting

| Problem | Fix |
|---|---|
| Velvet doesn't open | Run `velvet` in a terminal to see the error, or run `velvet logs`, or open `velvet.log` in the Velvet folder. |
| "Port 8000 is in use" | Velvet is probably already running. Run `velvet stop`, then start it again. |
| Downloads fail | ffmpeg is missing. On Windows run `winget install Gyan.FFmpeg`, then restart Velvet. |
| A song takes a while to start | Normal for the first play of a song. Downloaded songs and the next song in the queue start instantly. |
| "Python wasn't found" | Install Python 3.10+ from python.org (on Windows tick **Add python.exe to PATH**) and run the installer again. |
| My phone can't connect | Start with `velvet phone`, make sure both devices are on the same Wi-Fi, allow Python through the Windows firewall, and use the address from Settings. |
| It works at home but not away | Check that Tailscale is on on your phone and connected on your computer, then restart Velvet with `velvet phone` so it picks up the Tailscale address. |

<br>

<details>
<summary><b>For developers</b></summary>
<br>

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
| `assets/readme/` | The animated artwork on this page |
| `cli.py` | A small terminal client: `python cli.py` |
</details>

<br>

## Personal use

Velvet is for listening to music on your own devices. Please support the artists you love, respect the terms of the services you use, and don't host Velvet publicly or share downloaded music.

## Credits

Built with [FastAPI](https://fastapi.tiangolo.com/), [yt-dlp](https://github.com/yt-dlp/yt-dlp), [ytmusicapi](https://github.com/sigma67/ytmusicapi) and [mutagen](https://github.com/quodlibet/mutagen), with lyrics from [LRCLIB](https://lrclib.net/), icons by [Lucide](https://lucide.dev/) and the [Bricolage Grotesque](https://fonts.google.com/specimen/Bricolage+Grotesque) typeface.

## License

MIT, see [LICENSE](LICENSE).

<p align="center">
  <img src="assets/readme/waves.svg" width="100%" alt="">
</p>
