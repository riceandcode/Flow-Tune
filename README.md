# 🌊 FlowTune

> **Floating desktop music widget for Windows.**

**Flow Tune** is a lightweight, frameless, Always-On-Top desktop music player widget for Windows. It floats neatly above your taskbar so you can search, play, and control music from YouTube Music without ever switching browser tabs or breaking your coding flow.

---

## ⚡ Quick Start (Plug & Play)

No complex setup needed:

1. **Clone or Download the Repository:**
   ```bash
   git clone https://github.com/riceandcode/Flow-Tune.git
   ```
   *(Or click **Code -> Download ZIP** and extract the folder).*

2. **Run:**
   * Double-click **`run.bat`**!
   * It will automatically configure the local Python virtual environment and install dependencies on your first launch, then silently start FlowTune.

*(Want to inspect terminal logs while playing? Double-click **`run_debug.bat`** instead).*

---

## ✨ Features

* **📻 Endless Continuous Autoplay ("Radio Queue")**: Automatically queries YouTube Music's Watch Playlist algorithm to pull 20+ related recommended tracks. When one song ends, the next starts seamlessly.
* **📌 Taskbar Mini-Pill**: Sleek, compact pill (~46px) docked above your taskbar. Floats **Always-On-Top** of VS Code, browsers, and full-screen windows.
* **🔍 Expand On Click**: Click to glide open the Search bar, interactive Seek Scrubber, Volume slider, and Up Next Radio Queue.
* **🔗 Link & Search Support**: Search any song or artist name, or paste direct YouTube links into the search bar.
* **🎛 System Tray Integration**: Minimizes cleanly to the Windows notification tray with quick media controls.

---

## 🛠 Tech Stack

* **Language**: Python 3.10+
* **GUI Framework**: PyQt6 (Custom frameless glassmorphism design)
* **API**: `ytmusicapi` (YouTube Music search & smart radio recommendation engine)
* **Audio Streamer**: `yt-dlp` (Direct stream resolution without downloading files to disk)
* **Audio Output**: Windows Media Foundation via `QMediaPlayer`

---

## 📂 Project Structure

```
FlowTune/
├── audio_engine.py    # YouTube search, streaming engine & Radio queue logic
├── ui_widget.py       # Frameless Always-On-Top UI (Mini-Pill & Expanded Card)
├── main.py            # App lifecycle, system tray & window positioning
├── requirements.txt   # Python dependencies
├── run.bat            # 1-click launcher (auto-installs venv on first run)
├── run_debug.bat      # 1-click debug launcher with terminal logs
├── .gitignore         # Excludes local virtual environments & caches
└── README.md          # Project documentation
```

---

## Troubleshooting and limitations

Use `run_debug.bat` to inspect startup and playback errors. Check that the virtual environment is installed and that network access is available. Third-party media services can change without notice; playback is not guaranteed. Use only content you are authorized to access and comply with applicable service terms.
