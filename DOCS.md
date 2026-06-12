# Technical Documentation

## Architecture overview

MarkItDown Dashboard is a local Flask application with a single-file HTML/JS frontend. All heavy processing runs in background threads — the browser communicates via Server-Sent Events (SSE) so it never blocks or times out regardless of file size or processing duration.

```
Browser (index.html)
    │
    │  HTTP POST /api/convert      ← file upload
    │  ◄── { job_id, async:true }  ← instant response
    │
    │  GET /api/convert/stream/job_id  ← SSE stream
    │  ◄── progress events (text)
    │  ◄── done event (markdown + stats)
    │
Flask (app.py)
    │
    ├── /api/convert          → document: synchronous
    │                         → audio/video: background thread + queue
    ├── /api/analyze-video    → background thread + queue
    ├── /api/youtube          → background thread + queue
    ├── /api/convert/stream   → SSE from queue
    ├── /api/analyze-video/stream → SSE from queue
    └── /api/settings         → read/write .env
```

---

## app.py

### Dependency checking

Four functions check installed tools at startup and on each `/api/status` call:

- `check_markitdown()` — import-only check, instant
- `check_whisper()` — import-only check, instant
- `check_ffmpeg()` — subprocess call, cached after first run
- `check_ocr()` — import-only check, instant
- `_check_ytdlp()` — subprocess call, cached after first run

`check_ffmpeg()` and `_check_ytdlp()` run in a background daemon thread at startup (`_warm_dep_cache`) so Flask is ready to serve requests immediately, even before the subprocess checks finish.

### Job system

All audio/video processing uses an in-memory job store:

```python
_jobs = {
    "job_1234_audio": {
        "queue": Queue(),   # progress events pushed here
        "done": False
    }
}
```

Each background job:
1. Pushes `{"type": "progress", "msg": "...", "pct": 42}` events as work progresses
2. Pushes a final `{"type": "done", ...}` or `{"type": "error", ...}` event
3. The SSE endpoint reads from the queue and streams events to the browser

Jobs clean themselves up from memory 60 seconds after completion.

### File handling

Uploaded files are saved to a system temp directory with a millisecond-timestamp prefix to avoid collisions:

```python
uid = int(time.time() * 1000)
safe_name = re.sub(r'[^\w.\-]', '_', filename)
tmp_path = os.path.join(UPLOAD_FOLDER, f"{uid}_{safe_name}")
```

Files are deleted immediately after conversion or when a job completes.

### Conversion routing

`/api/convert` routes by file type:

| Extension | Route | Mechanism |
|---|---|---|
| Documents/images | Synchronous | `convert_document()` → markitdown |
| Audio | Async job | `_run_audio_job()` → faster-whisper |
| Video | Async job | `_run_video_audio_job()` → ffmpeg + faster-whisper |

`/api/analyze-video` always starts a deep analysis job via `_run_deep_analysis_job()`.

### API key management

The API key is stored in a module-level variable `_api_key`. On startup, `_load_env()` reads from:
1. A `.env` file in the project directory
2. The `ANTHROPIC_API_KEY` environment variable

The `/api/settings` POST endpoint saves a new key to `.env` and updates `_api_key` in memory. The key is never returned in full — only a preview like `sk-ant-A...xyz` is exposed.

---

## video_analyzer.py

### Pipeline overview

```
analyze_video(video_path, filename, api_key)
    │
    ├── Thread A: transcribe_and_get_segments()
    │       ffmpeg → audio.wav → WhisperModel.transcribe()
    │       → list[TranscriptSegment]
    │
    ├── Thread B: extract_keyframes_fast()
    │       ffmpeg combined scene+interval filter → list[frames]
    │
    ├── (join threads)
    │
    ├── get_srt_frame_timestamps()
    │       sentence boundaries from TranscriptSegments
    │       → parallel ffmpeg seeks → SRT frames
    │
    ├── Merge SRT + scene + interval frames
    │
    ├── deduplicate_frames()
    │       SSIM comparison at 80×45px
    │
    ├── ocr_frames_parallel()
    │       ThreadPoolExecutor(4) → pytesseract per frame
    │
    ├── vision_frames_parallel()
    │       ThreadPoolExecutor(6) → Claude API per frame (if api_key)
    │
    └── build_markdown_report()
            timeline + transcript + stats → Markdown string
```

### Whisper model selection

```python
def _choose_whisper_model(has_gpu, duration_sec):
    if has_gpu:
        return "large-v3", "float16"
    if duration_sec < 600:      # under 10 minutes
        return "base", "int8"
    return "tiny", "int8"       # over 10 minutes
```

GPU detection uses `torch.cuda.is_available()`. If torch is not installed, CPU is assumed.

VAD (Voice Activity Detection) filtering is enabled: `vad_filter=True` skips silent sections, which can significantly reduce transcription time for videos with long pauses.

### Frame extraction

A single ffmpeg pass uses a combined select filter:

```
select='gt(scene,0.35)+isnan(prev_selected_t)+gte(t-prev_selected_t,30)'
```

This selects a frame if any of these is true:
- Scene change score > threshold
- First frame (no previous selected time)
- Time since last selected frame ≥ interval

The interval adapts to video length:
- < 5 minutes: every 15 seconds
- 5–30 minutes: every 30 seconds
- > 30 minutes: every 60 seconds

### SRT-guided frame selection

After Whisper produces `TranscriptSegment` objects, `get_srt_frame_timestamps()` selects timestamps at the end of complete thoughts:

```python
is_complete  = text[-1] in ".?!:"    # sentence ends
is_important = len(text) > 60        # long content
gap_ok       = (ts - last_ts) >= 4.0 # minimum 4s gap
```

These timestamps are extracted in parallel using `ThreadPoolExecutor` with individual `ffmpeg -ss` seeks (faster than decoding the full stream).

SRT frames override scene/interval frames at the same timestamp — they're semantically more meaningful.

### SSIM deduplication

Uses 80×45 pixel greyscale thumbnails for speed (16× faster than 320×180). Falls back to mean absolute pixel difference if Pillow/numpy is not available.

When a duplicate is found, SRT-source frames take priority over interval frames.

### Parallel OCR

```python
with ThreadPoolExecutor(max_workers=4) as ex:
    futs = {ex.submit(_ocr_one, frame_path): i for i, frame in enumerate(frames)}
```

Tesseract with `--psm 6` (uniform block of text). Returns empty string silently if pytesseract is not installed.

### Parallel Vision

```python
with ThreadPoolExecutor(max_workers=6) as ex:
    ...
```

Each call sends a JPEG frame as base64 to the Anthropic Messages API with a focused prompt (100-word max response). Returns empty string silently if no API key is set. Rate-limiting is implicit — 6 concurrent calls is within Anthropic's default limits.

The prompt includes any OCR text as a hint to reduce hallucination on text-heavy frames.

---

## index.html

Single-file frontend. All CSS, HTML, and JavaScript in one file.

### State

```javascript
let currentFile     = null    // File object from file input
let currentMarkdown = null    // Last converted markdown string
let currentFilename = null    // Output filename for download
let activeTab       = 'raw'   // 'raw' or 'preview'
let inputMode       = 'file'  // 'file' or 'youtube'
```

### SSE handling

Both audio/video conversion and deep analysis share `streamJob()`:

```javascript
async function streamJob(jobId, filename, basePath) {
    const sse = new EventSource(basePath + jobId);
    sse.onmessage = e => {
        const msg = JSON.parse(e.data);
        if (msg.type === 'progress') { addLogLine(msg.msg); setProgress(msg.pct); }
        if (msg.type === 'done')     { showOutput(msg.markdown, msg.stats); }
        if (msg.type === 'error')    { showError(msg.error); }
    };
}
```

Documents get a direct JSON response; audio/video get `{ async: true, job_id }` and switch to SSE.

### Markdown renderer

A lightweight client-side renderer handles the preview tab. Supports: headings, bold/italic, tables, code blocks, blockquotes, ordered/unordered lists, horizontal rules, links.

### Settings panel

A floating panel anchored to the top-right. Opens/closes with the ⚙ gear icon. Closes on outside click. Calls `/api/settings` GET on open and POST on save.

---

## .env file

```env
ANTHROPIC_API_KEY=sk-ant-your-key-here
```

Created by the UI settings panel or manually. Git-ignored (add `.env` to your `.gitignore`). The `.env.example` file is committed as a template.

---

## Adding a new file format

1. Add the extension to `ALLOWED_EXTENSIONS` in `app.py`
2. If it needs special handling, add a branch in `convert_document()` or `convert_file()`
3. Add the extension to the `accept` attribute of `#fileInput` in `index.html`
4. Add a badge in the filetypes section of `index.html`
5. Add a file icon in the `FILE_ICONS` object in the JavaScript

---

## Adding a new processing backend

To add an alternative transcription backend (e.g. OpenAI Whisper API, AssemblyAI):

1. Add a new function `transcribe_with_X(audio_path, api_key) -> tuple[bool, str]` in `app.py`
2. Modify `transcribe_audio_file()` to try the new backend first or as a fallback
3. Add a toggle in the settings panel if appropriate

---

## Windows PATH notes

After running `winget install ffmpeg`, you must open a **new terminal** for the PATH change to take effect. Flask inherits the PATH of the terminal it was started from, so if `ffmpeg` is not in that terminal's PATH, `check_ffmpeg()` returns `False` even if ffmpeg was installed.

To verify:
```powershell
ffmpeg -version    # should print version info
where ffmpeg       # should print the path
```

---

## Security notes

This application is designed for **local use only**. It:
- Binds to `127.0.0.1` only (not accessible from other machines)
- Stores no user data beyond the current session's temp files
- Deletes uploaded files immediately after processing
- Stores the API key in a local `.env` file (never sent anywhere except Anthropic's API)

Do not expose port 5000 to the internet.
