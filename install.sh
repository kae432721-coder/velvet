#!/usr/bin/env bash
# Velvet installer for Linux and macOS:  ./install.sh
# Safe to run again (it only adds what's missing). Everything stays on this computer.
set -euo pipefail
cd "$(dirname "$0")"
ROOT="$(pwd)"

say()  { printf '\n\033[36m== %s\033[0m\n' "$1"; }
ok()   { printf '   \033[32m%s\033[0m\n' "$1"; }
note() { printf '   %s\n' "$1"; }

printf '\n  \033[33mvelvet.\033[0m\n  Your own private music player. Everything stays on this computer.\n'

say "Python"
PY=""
for cand in python3 python; do
  if command -v "$cand" >/dev/null 2>&1 && "$cand" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)'; then
    PY="$cand"; break
  fi
done
if [ -z "$PY" ]; then
  note "Python 3.10 or newer is needed."
  note "  macOS:  brew install python      Debian/Ubuntu:  sudo apt install python3 python3-venv"
  exit 1
fi
ok "$("$PY" --version)"

say "ffmpeg (for downloading songs)"
if command -v ffmpeg >/dev/null 2>&1; then
  ok "ffmpeg found"
else
  note "Not installed. Velvet plays music without it, but needs it to save downloads:"
  note "  macOS:  brew install ffmpeg      Debian/Ubuntu:  sudo apt install ffmpeg"
fi

say "Velvet's packages"
if [ ! -x venv/bin/python ]; then
  "$PY" -m venv venv
fi
venv/bin/python -m pip install --upgrade --quiet pip
venv/bin/python -m pip install --quiet -r requirements.txt
ok "Packages installed"

say "The 'velvet' command"
chmod +x bin/velvet start.sh
TARGET="$HOME/.local/bin"
mkdir -p "$TARGET"
ln -sf "$ROOT/bin/velvet" "$TARGET/velvet"
ok "Linked $TARGET/velvet"
case ":$PATH:" in
  *":$TARGET:"*) ;;
  *) note "Add this line to your ~/.bashrc or ~/.zshrc, then open a new terminal:"
     note "  export PATH=\"\$HOME/.local/bin:\$PATH\"" ;;
esac

say "Done"
ok "Type 'velvet' to start (or ./start.sh). Open http://127.0.0.1:8000 if no window opens."
