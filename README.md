# MarkItDown Dashboard

A local web application that converts documents, audio, and video into clean Markdown. Runs entirely on your machine — no cloud required for core features.

See [ARCHITECTURE.md](ARCHITECTURE.md) for the CPU-first design rules, backend routing notes, and MinerU-inspired hardening decisions.

![Status](https://img.shields.io/badge/status-active-brightgreen) ![Python](https://img.shields.io/badge/python-3.10%2B-blue) ![License](https://img.shields.io/badge/license-MIT-lightgrey)

---

## What it does

| Input | Output | Engine |
|---|---|---|
| PDF, DOCX, PPTX, XLSX, HTML, CSV, JSON, EPUB, ZIP | Markdown text | markitdown |
| JPG, PNG, WebP, GIF (images) | Markdown + OCR text | markitdown |
| MP3, WAV, M4A, FLAC, OGG, AAC (audio) | Timestamped transcript | faster-whisper |
| MP4, MKV, MOV, AVI, WebM (video) | Transcript | ffmpeg + faster-whisper |
| MP4/video + Deep Analysis | Timeline + OCR + Vision + Transcript | ffmpeg + Whisper + Claude Vision (optional) |
| YouTube URL | Full analysis report | yt-dlp + full pipeline |

---

## Features

- **Browser-based UI** — drag and drop files, no command line needed
- **All processing is local** — documents, audio, video all run on your CPU
- **No size limits** — handles files of any size
- **Async processing** — file, audio, and video jobs run in background threads with reconnectable progress streaming via SSE; the browser never times out
- **Deep video analysis** — frame extraction, SSIM deduplication, parallel OCR, SRT-guided semantic frame selection, optional Claude Vision
- **YouTube support** — paste any YouTube URL, get a full analysis report
- **Claude Vision** — optional frame descriptions via Anthropic API (works without it too)
- **Settings panel** — set/save API key from the UI, persisted to `.env`

---

## Quick start

### 1. Prerequisites

```powershell
# Python 3.10 or higher
python --version
```

### 2. Clone and install

```powershell
git clone https://github.com/YOUR_USERNAME/markitdown-dashboard.git
cd markitdown-dashboard
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### 3. Install system tools

**ffmpeg** (required for audio and video):

```powershell
winget install ffmpeg
# Then open a new terminal so PATH updates take effect
```

**Tesseract OCR** (optional, improves video frame analysis):

```powershell
# Download installer from: https://github.com/UB-Mannheim/tesseract/wiki
# Check "Add to PATH" during installation
pip install pytesseract
```

**MinerU** (optional, adds the "MinerU + Gemini + Claude Vision" PDF engine):

```powershell
.\.venv\Scripts\python.exe -m pip install "mineru[all]"
```

MinerU PDF conversion uses the same streamed background job flow as the other file engines because CPU-only parsing can take several minutes on larger PDFs.

**OpenDataLoader PDF** is installed by `requirements.txt` as the benchmark PDF
engine. It is local/CPU-only, but the upstream package expects Java 11+ on PATH.

### 4. Run

```powershell
.\.venv\Scripts\python.exe app.py
```

Then open **http://localhost:5000** in your browser.

Or double-click `launch.bat` — it starts Flask and opens the browser automatically.

---

## Installation reference

### Required (always)

```powershell
pip install "markitdown[all]" flask
```

### For audio and video transcription

```powershell
pip install faster-whisper
winget install ffmpeg
```

### For video frame analysis (OCR)

```powershell
pip install pytesseract pillow scikit-image
# Also install Tesseract binary: https://github.com/UB-Mannheim/tesseract/wiki
```

### For YouTube support

```powershell
pip install yt-dlp
```

### For GPU-accelerated transcription (optional)

```powershell
pip install torch torchvision --index-url https://download.pytorch.org/whl/cu121
# Whisper auto-detects GPU and uses large-v3 model when available
```

Or run `install_deps.bat` to install everything at once (except Tesseract binary and ffmpeg, which need separate installers).

---

## Claude Vision API key (optional)

Claude Vision adds semantic frame descriptions to video analysis reports. Without it, everything else still works.

**To enable:**

1. Get a free API key at [console.anthropic.com](https://console.anthropic.com)
2. Click the **⚙ gear icon** in the dashboard top-right
3. Paste your key and click **Save** — it writes to `.env` and persists across restarts

Or add it manually to `.env`:

```
ANTHROPIC_API_KEY=sk-ant-your-key-here
```

The gear icon turns green when a key is detected.

---

## Usage

### Converting documents

Drop any supported file onto the left panel. Supported formats: PDF, DOCX, DOC, PPTX, PPT, XLSX, XLS, ODT, RTF, HTML, CSV, JSON, XML, YAML, JPG, PNG, GIF, WebP, BMP, TIFF, ZIP, EPUB, TXT, MD.

Click **Convert to Markdown**. The left panel streams live progress; output appears in the right panel with Raw Markdown and Preview tabs.

For DOCX, PPTX, XLSX, HTML, CSV, JSON, XML, TXT, and Markdown files, the
**Document Engine** selector lets you choose:
- **Auto**: MarkItDown first, then text-only fallback if needed.
- **MarkItDown**: best default for structure and formatting.
- **Text-only**: fast/basic extraction when you only need raw text.

You can select multiple PDFs at once. Multi-PDF jobs run as one batch and return
one combined Markdown file with headings for each source PDF.

PDF jobs persist their uploaded input files under `.markitdown_jobs/<job_id>` while
they are unfinished. If Flask or the laptop restarts, the dashboard can relaunch
the same PDF job from the saved upload instead of requiring a new upload.

For difficult PDFs, the **Local Consensus** engine runs PyMuPDF4LLM,
OpenDataLoader, and MinerU locally first, then sends only unresolved pages to
Gemini/Claude Vision.

If the browser connection drops or you refresh the page while Flask is still
running, the dashboard reconnects to the existing job instead of starting the
conversion again. YouTube jobs also persist under `.markitdown_jobs/<job_id>` so
after an app or laptop restart the dashboard can resume the same YouTube job
from the saved stage. If the video was already downloaded, it is reused; after
final Markdown is written, the downloaded media folder is deleted.

On Windows, the backend requests "system required" power state while any
conversion job is active. The screen can lock or turn off, but Windows should
not idle-sleep and suspend the running conversion.

### Transcribing audio

Drop an audio file (MP3, WAV, M4A, FLAC, OGG, AAC, WMA, OPUS). The app uploads instantly and streams transcription progress in a live log. Output is a timestamped Markdown transcript.

Use **Output Language → English translation** to have Whisper translate spoken
audio into English Markdown. This works for many Whisper-supported languages,
including Hindi, Tamil, Spanish, and French.

Requires: `faster-whisper`

### Formatting an existing transcript

Click **Transcript**, upload or paste `.txt`, `.srt`, `.vtt`, or Markdown
transcript text, then format it into clean Markdown. This is the fastest path
when you already have a transcript and do not need the app to process media.

### Transcribing video (audio only)

Drop a video file (MP4, MKV, MOV, AVI, WebM, FLV, WMV, M4V). Extracts the audio track and transcribes it.

The same Output Language selector can translate the spoken track into English.

Requires: `ffmpeg`, `faster-whisper`

### Deep video analysis

1. Drop a video file
2. The **Deep Video Analysis** toggle appears — enable it
3. Optionally adjust frame interval and Vision mode
4. Click **Deep Analyze**

The pipeline runs:
1. Frame extraction (scene changes + fixed intervals) — concurrent with transcription
2. Whisper transcription — produces SRT timestamps
3. SRT-guided semantic frame extraction — frames at sentence boundaries
4. SSIM deduplication — removes near-identical frames
5. Parallel OCR — extracts on-screen text from every frame
6. Parallel Claude Vision — semantic frame descriptions (if API key set)
7. Report assembly — unified timeline + full transcript

Advanced controls allow a focused start/end window, frame budget, frame size,
Vision mode, and an optional focus question.

Requires: `ffmpeg`, `faster-whisper`. Optional: `pytesseract`, Anthropic API key.

### YouTube analysis

1. Click the **▶ YouTube** tab
2. Paste any YouTube URL
3. Choose **Deep analysis** or **Fast transcript**
4. Click **Analyse YouTube Video**

Downloads the video via yt-dlp, then runs the full deep analysis pipeline.
When captions are available, the app uses them first and falls back to local
Whisper only when needed.

For non-English videos, choose **English translation** before starting. If usable
English captions are not available, local Whisper translates the spoken audio
into English transcript Markdown.

**Fast transcript** skips frames, OCR, and Vision. It tries YouTube captions
first, then falls back to audio-only Whisper if captions are unavailable.

Requires: `yt-dlp`, `ffmpeg`, `faster-whisper`

---

## Status indicators

The header shows live status pills for all components:

| Pill | Green means | Install if missing |
|---|---|---|
| markitdown | Library installed | `pip install "markitdown[all]"` |
| faster-whisper | Whisper available | `pip install faster-whisper` |
| ffmpeg | ffmpeg on PATH | `winget install ffmpeg` |
| yt-dlp | yt-dlp available | `pip install yt-dlp` |
| mineru | Optional MinerU PDF engine installed | `.\.venv\Scripts\python.exe -m pip install "mineru[all]"` |

The ⚙ gear icon turns green when an Anthropic API key is configured.

---

## Project structure

```
markitdown-dashboard/
├── app.py                # Flask backend — routes, job system, dep checks
├── video_analyzer.py     # Video analysis engine — parallel pipeline
├── index.html            # Single-file frontend — UI + JS
├── requirements.txt      # Python dependencies
├── .env.example          # API key template
├── .env                  # Your API key (git-ignored, created by UI or manually)
├── launch.bat            # Windows one-click launcher
└── install_deps.bat      # Windows dependency installer
```

---

## API reference

All endpoints are served on `http://localhost:5000`.

### `GET /api/status`

Returns installed dependency status.

```json
{
  "installed": true,
  "whisper": { "available": true, "backend": "faster-whisper" },
  "ffmpeg": true,
  "ocr": { "available": false }
}
```

### `POST /api/convert`

Upload any supported file. Standard files, audio, and video return a `job_id` for async progress streaming. For PDF batches, send multiple `files` fields; mixed multi-file batches are rejected. Audio/video requests may include `output_language=translate_to_english`.

**Request:** `multipart/form-data` with `file` field.

**Response (document):**
```json
{
  "success": true,
  "markdown": "...",
  "stats": { "words": 1234, "lines": 56, "chars": 7890, "size_kb": 12.3 }
}
```

**Response (audio/video — async):**
```json
{ "success": true, "job_id": "job_1234567890_audio", "async": true }
```

Then stream progress via `GET /api/convert/stream/<job_id>`.

### `POST /api/transcript`

Format uploaded or pasted transcript text into Markdown.

**Request:** `multipart/form-data` with `file` or `text`.

**Response:** `{ "success": true, "job_id": "job_..." }`

Stream progress via `GET /api/convert/stream/<job_id>`.

### `GET /api/convert/stream/<job_id>`

Server-Sent Events stream for standard file, audio, video, and MinerU PDF jobs.
Streams replay prior events, so clients can reconnect with `?since=<last_event_id>`.

Events:
- `{ "type": "progress", "msg": "...", "pct": 42 }` — progress update
- `{ "type": "done", "markdown": "...", "stats": {...} }` — completed
- `{ "type": "error", "error": "..." }` — failed
- `{ "type": "ping" }` — keepalive

### `GET /api/job/<job_id>`

Returns current job status and replayable event history. The frontend uses this
to restore an active conversion after refresh or connection loss. For unfinished
persisted YouTube jobs, this endpoint also starts the resume thread after an app
restart.

### `POST /api/analyze-video`

Start a deep video analysis job.

**Request:** `multipart/form-data` with `file` field (video only).

**Response:** `{ "success": true, "job_id": "job_..." }`

Stream progress via `GET /api/analyze-video/stream/<job_id>`.

### `GET /api/analyze-video/stream/<job_id>`

Same SSE format as `/api/convert/stream`. Done payload includes extra stats:

```json
{
  "type": "done",
  "markdown": "...",
  "stats": {
    "words": 2345, "lines": 120, "size_kb": 18.4,
    "frames": 24, "dedup_removed": 6,
    "vision_calls": 18, "duration": 312.5, "language": "en"
  }
}
```

### `POST /api/youtube`

Start a YouTube download + analysis job.

**Request:** `application/json` — `{ "url": "https://youtube.com/watch?v=...", "youtube_mode": "transcript", "output_language": "translate_to_english" }`

**Response:** `{ "success": true, "job_id": "yt_..." }`

Stream progress via `GET /api/analyze-video/stream/<job_id>`.

### `GET /api/settings`

Returns current API key status (never returns the key itself).

```json
{ "has_api_key": true, "api_key_preview": "sk-ant-A..." }
```

### `POST /api/settings`

Save or clear the Anthropic API key. Persists to `.env`.

**Request:** `{ "api_key": "sk-ant-..." }` or `{ "api_key": "" }` to clear.

---

## Configuration

All tunable constants are at the top of `video_analyzer.py`:

| Constant | Default | Description |
|---|---|---|
| `FRAME_INTERVAL_SEC` | 30 | Fallback frame interval (seconds) when no SRT available |
| `SCENE_THRESHOLD` | 0.35 | ffmpeg scene change sensitivity (0–1, lower = more sensitive) |
| `SSIM_THRESHOLD` | 0.92 | Duplicate frame similarity threshold (0–1) |
| `OCR_MIN_WORDS` | 20 | Minimum OCR word count to consider a frame text-heavy |
| `VISION_WORKERS` | 6 | Parallel Claude Vision API calls |
| `OCR_WORKERS` | 4 | Parallel Tesseract processes |
| `MIN_SRT_GAP_SEC` | 4.0 | Minimum gap between SRT-guided frames |
| `CLAUDE_MAX_TOKENS` | 400 | Max tokens per Vision response |

Whisper model is auto-selected:

| Condition | Model | Speed |
|---|---|---|
| CUDA GPU available | `large-v3` | ~5× realtime |
| CPU, video < 10 min | `base` | ~1× realtime |
| CPU, video > 10 min | `tiny` | ~3× realtime |

---

## How video analysis works

```
Video file
    │
    ├─── Thread A: ffmpeg ──► audio.wav ──► Whisper ──► transcript segments
    │                                                         │
    └─── Thread B: ffmpeg ──► raw frames (scene + interval)  │
                                    │                         │
                              (join threads)                  │
                                    │                         │
                         SRT-guided frame extraction ◄────────┘
                         (frames at sentence boundaries)
                                    │
                         Merge SRT + scene + interval frames
                                    │
                         SSIM deduplication (80×45px thumbnails)
                                    │
                    ┌───────────────┴───────────────┐
                    │                               │
             Parallel OCR (4 workers)    Parallel Vision (6 workers)
             (pytesseract)               (Claude API, if key set)
                    │                               │
                    └───────────────┬───────────────┘
                                    │
                         Markdown report assembly
                         (timeline + transcript + stats)
```

Frame sources in the output:
- `📝 srt` — extracted at a Whisper sentence boundary (most meaningful)
- `🎬 scene` — extracted at a visual scene change detected by ffmpeg
- `⏱ interval` — extracted at a fixed time interval (fallback)

---

## Troubleshooting

**"Could not reach the backend"**
Flask is not running. Make sure `python app.py` is running in a terminal and you're opening `http://localhost:5000` (not the HTML file directly).

**"ffmpeg not found"**
Install ffmpeg and open a **new** terminal after installation so PATH updates take effect:
```powershell
winget install ffmpeg
```

**"Whisper not installed"**
```powershell
pip install faster-whisper
```

**"Conversion produced no text output"**
The file may be image-only (scanned PDF with no text layer), password-protected, or corrupt. For scanned PDFs, install Tesseract OCR.

**Video transcription is slow**
On CPU, Whisper processes audio at roughly 1× realtime. A 10-minute video takes ~10 minutes. Install CUDA and PyTorch for GPU acceleration (~5× faster):
```powershell
pip install torch --index-url https://download.pytorch.org/whl/cu121
```

**Conversion stops when the laptop locks**
The app prevents Windows idle sleep while jobs are active. If conversion still
stops, check Windows power settings for lid-close sleep, hibernate, battery
saver, or corporate policies; those can still suspend the whole machine.

**YouTube download fails**
Update yt-dlp (YouTube frequently changes their API):
```powershell
pip install --upgrade yt-dlp
```

---

## Dependencies

| Package | Purpose | Required |
|---|---|---|
| `flask` | Web server | Yes |
| `markitdown[all]` | Document conversion | Yes |
| `faster-whisper` | Audio/video transcription | For audio/video |
| `yt-dlp` | YouTube download | For YouTube |
| `ffmpeg` (binary) | Audio extraction, frame extraction | For audio/video |
| `pytesseract` | OCR text from frames | Optional |
| `pillow` | Image processing for SSIM | Optional |
| `scikit-image` | High-quality SSIM dedup | Optional |
| `torch` | GPU acceleration for Whisper | Optional |

---

## License

MIT — do whatever you want with it.

---

## Acknowledgements

- [microsoft/markitdown](https://github.com/microsoft/markitdown) — document conversion engine
- [SYSTRAN/faster-whisper](https://github.com/SYSTRAN/faster-whisper) — fast Whisper implementation
- [yt-dlp/yt-dlp](https://github.com/yt-dlp/yt-dlp) — YouTube downloader
- [specstoryai/keyframe-blogger](https://github.com/specstoryai/keyframe-blogger) — SRT-guided frame extraction approach
- [kryadov/video2docs](https://github.com/kryadov/video2docs) — video-to-document inspiration
