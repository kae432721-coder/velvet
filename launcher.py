import multiprocessing
import os
import sys
import threading
import webbrowser
import uvicorn
from backend.main import app


def get_app_dir() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def open_browser():
    webbrowser.open("http://127.0.0.1:8000")


if __name__ == "__main__":
    multiprocessing.freeze_support()

    app_dir = get_app_dir()
    os.chdir(app_dir)
    # Put Velvet's own folder first in PATH so yt-dlp finds bundled ffmpeg.exe
    os.environ["PATH"] = app_dir + os.pathsep + os.environ.get("PATH", "")

    print("Starting Velvet on http://127.0.0.1:8000 ...")
    print("Keep this window open while listening. Close it to stop Velvet.\n")

    threading.Timer(2.0, open_browser).start()
    uvicorn.run(app, host="127.0.0.1", port=8000, log_level="info")
