# Video Duplicate Finder

Desktop app that finds **visually similar** video duplicates (resolution/codec may differ) and marks the best keep candidate with **★ KEEP**. Report-only by default; deletion requires an explicit GUI confirmation.

**日本語版:** [README.ja.md](./README.ja.md)

## Download (releases)

Installers / archives are published on the [GitHub Releases](https://github.com/a25136sh/video-duplicate-finder/releases) page for:

| OS | Typical assets |
|----|----------------|
| Linux | `.AppImage`, `.deb` |
| Windows | NSIS installer (`.exe`), portable `.exe` |
| macOS | `.dmg`, `.zip` |

The Electron shell is packaged; **Python 3.9+ and ffmpeg/ffprobe are still required on the system** (not bundled). See [Dependencies](#dependencies).

## Dependencies

| Dependency | Required? | Notes |
|------------|-----------|-------|
| **Node.js 18+** | For building / running from source | Not needed if you only use a Release binary |
| **Python 3.9+** | **Yes** (runtime) | Used to run `video-duplicate-finder.py` |
| **Pillow, ImageHash, tabulate** | **Yes** | `pip install -r requirements.txt` |
| **ffmpeg / ffprobe** | **Yes** (system PATH) | Frame extraction & media metadata |

Honest packaging note: release binaries ship the Electron UI **and** the Python script as an extra resource. They do **not** embed a Python interpreter or ffmpeg. Install those yourself.

### Install system tools

- Arch Linux: `sudo pacman -S ffmpeg python`
- Ubuntu/Debian: `sudo apt install ffmpeg python3 python3-venv python3-pip`
- macOS: `brew install ffmpeg python`
- Windows: install [Python](https://www.python.org/downloads/) and [ffmpeg](https://ffmpeg.org/download.html), and ensure both are on `PATH`

## Install from source

```bash
git clone https://github.com/a25136sh/video-duplicate-finder.git
cd video-duplicate-finder

# Python deps (recommended: venv)
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# Electron / Node deps
npm install
```

If `.venv` exists next to the project, the app prefers that Python interpreter.

## Run from source

```bash
npm start
```

## Package locally

```bash
npm run dist          # current OS targets
npm run dist:linux    # AppImage + deb
npm run dist:win      # NSIS + portable
npm run dist:mac      # dmg + zip
```

Artifacts land in `dist/`. CI builds all three platforms via GitHub Actions on version tags (`v*`).

## GUI usage

1. **Browse…** and pick a folder
2. Adjust options if needed (recursive search, sample interval, Hamming threshold, match ratio, jobs, coarse pre-filter)
3. **Start scan** — progress phases: metadata → coarse filter → dense check → compare
4. Review groups: **★ KEEP** vs delete candidates
5. To delete: select candidates → **Delete selected…** → confirm

Click a path to reveal it in the OS file manager.

### Language (EN / JA)

The UI ships with **English** and **Japanese**.

- On first launch the app follows the OS locale (`ja*` → Japanese, otherwise English)
- Use the **Language / 言語** toggle in the header anytime; the choice is stored in `localStorage`

## CLI

Same detector as the GUI:

```bash
source .venv/bin/activate
python video-duplicate-finder.py /path/to/folder -r --json
python video-duplicate-finder.py /path/to/folder -j 8
python video-duplicate-finder.py /path/to/folder --no-coarse
python video-duplicate-finder.py /path/to/folder --no-duration-gate
```

### Defaults that reduce false positives

| Option | Previous | Current |
|--------|----------|---------|
| `--threshold` (dense) | `10` | `6` |
| `--match-ratio` | `0.5` | `0.7` |
| Low-info frames | compared | near-black / flat skipped |
| Matching frames | ratio only | also ≥2 timestamp matches when samples allow |
| Duration gate | none | pairs with >20% relative duration gap skipped (`--no-duration-gate` to disable) |

The Python script itself never deletes files. GUI deletion only runs after confirmation.

## Project layout

| Path | Role |
|------|------|
| `electron/` | Main process + preload |
| `renderer/` | UI |
| `i18n/strings.js` | Shared EN/JA strings |
| `video-duplicate-finder.py` | Detector (`--json` progress on stderr, result on stdout) |
| `requirements.txt` | Python deps |
| `.github/workflows/release.yml` | Multi-OS electron-builder release |

## Troubleshooting

- **Python failed to start** → create `.venv` and `pip install -r requirements.txt`
- **ffmpeg not found** → verify `ffmpeg -version` / `ffprobe -version`
- **Too many false matches** → lower threshold (e.g. `4`), raise match ratio (e.g. `0.85`)
- **Missed duplicates** → raise threshold, lower match ratio, shorten interval, or use `--no-duration-gate` / `--no-coarse`

## License

MIT
