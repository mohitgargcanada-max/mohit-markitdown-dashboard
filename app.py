"""
MarkItDown Dashboard - Local Flask Backend
Run: python app.py  ->  open http://localhost:5000

All video/audio processing runs in background threads and streams
progress via SSE so the browser never times out.
"""

import os
import sys
import re
import inspect
import tempfile
import subprocess
import threading
import queue
import json
import time
from pathlib import Path
from flask import Flask, request, jsonify, send_from_directory, Response, stream_with_context

app = Flask(__name__, static_folder=".", static_url_path="")

# ── API key store (loaded from .env or set via UI) ────────────────────────────
_api_key = ""

def _load_env():
    """Load ANTHROPIC_API_KEY from .env file if present."""
    global _api_key
    env_path = os.path.join(os.path.dirname(__file__), ".env")
    if os.path.exists(env_path):
        with open(env_path) as f:
            for line in f:
                line = line.strip()
                if line.startswith("ANTHROPIC_API_KEY"):
                    parts = line.split("=", 1)
                    if len(parts) == 2:
                        key = parts[1].strip().strip('"').strip("'")
                        if key and key != "your-api-key-here":
                            _api_key = key
    # Also check environment variable
    if not _api_key:
        _api_key = os.environ.get("ANTHROPIC_API_KEY", "")

_load_env()
app.config['MAX_CONTENT_LENGTH'] = None   # No upload size limit
app.config['MAX_FORM_PARTS']     = 10000  # Allow large multipart uploads

# ── Config ────────────────────────────────────────────────────────────────────
UPLOAD_FOLDER = tempfile.mkdtemp(prefix="markitdown_")

ALLOWED_EXTENSIONS = {
    ".pdf", ".docx", ".doc", ".pptx", ".ppt",
    ".xlsx", ".xls", ".odt", ".rtf",
    ".html", ".htm", ".csv", ".json", ".xml", ".yaml", ".yml",
    ".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".tiff",
    ".zip", ".epub", ".txt", ".md",
    ".mp3", ".wav", ".m4a", ".ogg", ".flac", ".aac", ".wma", ".opus",
    ".mp4", ".mkv", ".mov", ".avi", ".webm", ".flv", ".wmv", ".m4v",
}
AUDIO_EXTS = {".mp3", ".wav", ".m4a", ".ogg", ".flac", ".aac", ".wma", ".opus"}
VIDEO_EXTS = {".mp4", ".mkv", ".mov", ".avi", ".webm", ".flv", ".wmv", ".m4v"}


# ── Dependency checks ─────────────────────────────────────────────────────────
_dep_cache = {}
_dep_lock  = threading.Lock()

def check_markitdown():
    try:
        from markitdown import MarkItDown  # noqa
        return {"installed": True}
    except ImportError:
        return {"installed": False}

def check_whisper():
    try:
        import faster_whisper; return {"available": True, "backend": "faster-whisper"}
    except ImportError: pass
    try:
        import whisper; return {"available": True, "backend": "openai-whisper"}
    except ImportError: pass
    return {"available": False, "backend": None}

def check_ffmpeg():
    with _dep_lock:
        if "ffmpeg" in _dep_cache:
            return _dep_cache["ffmpeg"]
    try:
        r = subprocess.run(["ffmpeg", "-version"], capture_output=True, timeout=5)
        result = r.returncode == 0
    except Exception:
        result = False
    with _dep_lock:
        _dep_cache["ffmpeg"] = result
    return result

def check_ocr():
    try:
        import pytesseract  # noqa
        return {"available": True}
    except ImportError:
        return {"available": False}

def _check_ytdlp():
    with _dep_lock:
        if "ytdlp" in _dep_cache:
            return _dep_cache["ytdlp"]
    try:
        r = subprocess.run(
            [sys.executable, "-m", "yt_dlp", "--version"],
            capture_output=True, timeout=10
        )
        result = r.returncode == 0
    except Exception:
        result = False
    with _dep_lock:
        _dep_cache["ytdlp"] = result
    return result

def _warm_dep_cache():
    check_ffmpeg()
    _check_ytdlp()

threading.Thread(target=_warm_dep_cache, daemon=True).start()


# ── MarkItDown factory ────────────────────────────────────────────────────────
def make_markitdown():
    from markitdown import MarkItDown
    try:
        sig    = inspect.signature(MarkItDown.__init__)
        params = set(sig.parameters.keys())
    except Exception:
        params = set()
    return MarkItDown(enable_plugins=False) if "enable_plugins" in params else MarkItDown()


# ── Audio transcription ───────────────────────────────────────────────────────
def transcribe_audio_file(audio_path: str) -> tuple[bool, str]:
    try:
        from faster_whisper import WhisperModel
        model = WhisperModel("base", device="cpu", compute_type="int8")
        segments, info = model.transcribe(audio_path, beam_size=5)
        lines = ["# Transcript\n",
                 f"**Language:** {info.language}  ",
                 f"**Duration:** {info.duration:.1f}s\n", "---\n"]
        for seg in segments:
            lines.append(f"[{seg.start:.1f}s -> {seg.end:.1f}s] {seg.text.strip()}\n")
        return True, "\n".join(lines)
    except ImportError: pass
    except Exception as e:
        return False, f"faster-whisper failed: {e}"
    try:
        import whisper
        model  = whisper.load_model("base")
        result = model.transcribe(audio_path)
        text   = result.get("text", "").strip()
        return (True, f"# Transcript\n\n{text}\n") if text else (False, "Whisper produced no output.")
    except ImportError: pass
    except Exception as e:
        return False, f"whisper failed: {e}"
    return False, "Whisper not installed.\nRun: pip install faster-whisper"


# ── Document conversion (non-AV) ─────────────────────────────────────────────
def convert_document(filepath: str) -> tuple[bool, str]:
    try:
        md      = make_markitdown()
        result  = md.convert(filepath)
        content = result.text_content
        if content and content.strip():
            return True, content
        return False, "Conversion produced no text output. File may be image-only or empty."
    except ImportError:
        pass
    except Exception as e:
        return False, f"Conversion error: {str(e) or type(e).__name__}"
    try:
        r = subprocess.run(
            [sys.executable, "-m", "markitdown", filepath],
            capture_output=True, text=True, timeout=None
        )
        if r.returncode == 0 and r.stdout.strip():
            return True, r.stdout
        return False, r.stderr.strip() or "Conversion failed with no output."
    except Exception as e:
        return False, f"markitdown failed: {e}"


# ── Background job store ──────────────────────────────────────────────────────
_jobs      = {}
_jobs_lock = threading.Lock()


def _make_job(label=""):
    job_id = f"job_{int(time.time()*1000)}_{label}"
    with _jobs_lock:
        _jobs[job_id] = {"queue": queue.Queue(), "done": False}
    return job_id


def _finish_job(job_id, success, markdown=None, error=None, stats=None):
    q = _jobs[job_id]["queue"]
    if success:
        q.put({"type": "done", "markdown": markdown, "stats": stats})
    else:
        q.put({"type": "error", "error": error or "Unknown error."})
    with _jobs_lock:
        _jobs[job_id]["done"] = True


def _cleanup_job(job_id, delay=60):
    def _do():
        time.sleep(delay)
        with _jobs_lock:
            _jobs.pop(job_id, None)
    threading.Thread(target=_do, daemon=True).start()


# ── Background: audio transcription ──────────────────────────────────────────
def _run_audio_job(job_id: str, audio_path: str):
    q = _jobs[job_id]["queue"]

    def progress(msg, pct=0):
        q.put({"type": "progress", "msg": msg, "pct": pct})

    try:
        w = check_whisper()
        if not w["available"]:
            _finish_job(job_id, False, error="Whisper not installed.\nRun: pip install faster-whisper")
            return

        progress("Transcribing audio with Whisper...", 20)
        success, content = transcribe_audio_file(audio_path)

        if success:
            stats = {
                "words":   len(content.split()),
                "lines":   content.count("\n"),
                "chars":   len(content),
                "size_kb": round(len(content.encode()) / 1024, 1),
            }
            progress("Done!", 100)
            _finish_job(job_id, True, markdown=content, stats=stats)
        else:
            _finish_job(job_id, False, error=content)
    except Exception as e:
        _finish_job(job_id, False, error=str(e))
    finally:
        try: os.remove(audio_path)
        except: pass


# ── Background: video transcription (audio-only, no frame analysis) ───────────
def _run_video_audio_job(job_id: str, video_path: str, filename: str):
    q = _jobs[job_id]["queue"]

    def progress(msg, pct=0):
        q.put({"type": "progress", "msg": msg, "pct": pct})

    try:
        if not check_ffmpeg():
            _finish_job(job_id, False, error=(
                "ffmpeg not found.\nInstall: winget install ffmpeg\nThen restart app.py."
            ))
            return

        w = check_whisper()
        if not w["available"]:
            _finish_job(job_id, False, error="Whisper not installed.\nRun: pip install faster-whisper")
            return

        progress("Extracting audio track...", 15)
        audio_path = video_path + "_audio.wav"
        try:
            subprocess.run(
                ["ffmpeg", "-y", "-i", video_path, "-vn",
                 "-acodec", "pcm_s16le", "-ar", "16000", "-ac", "1", audio_path],
                capture_output=True, timeout=None
            )
        except FileNotFoundError:
            _finish_job(job_id, False, error="ffmpeg not found on PATH.")
            return

        if not os.path.exists(audio_path) or os.path.getsize(audio_path) == 0:
            _finish_job(job_id, False, error="ffmpeg failed to extract audio track.")
            return

        progress("Transcribing with Whisper (this may take a few minutes)...", 40)
        try:
            success, content = transcribe_audio_file(audio_path)
        finally:
            try: os.remove(audio_path)
            except: pass

        if success:
            stats = {
                "words":   len(content.split()),
                "lines":   content.count("\n"),
                "chars":   len(content),
                "size_kb": round(len(content.encode()) / 1024, 1),
            }
            progress("Done!", 100)
            _finish_job(job_id, True, markdown=content, stats=stats)
        else:
            _finish_job(job_id, False, error=content)

    except Exception as e:
        _finish_job(job_id, False, error=str(e))
    finally:
        try: os.remove(video_path)
        except: pass


# ── Background: deep video analysis ──────────────────────────────────────────
def _run_deep_analysis_job(job_id: str, video_path: str, filename: str):
    from video_analyzer import analyze_video
    q = _jobs[job_id]["queue"]

    def progress(msg, pct=None):
        q.put({"type": "progress", "msg": msg, "pct": pct or 0})

    try:
        result = analyze_video(video_path, filename, progress_callback=progress, api_key=_api_key)
        if result.success:
            stats = {
                "words":        len(result.markdown.split()),
                "lines":        result.markdown.count("\n"),
                "chars":        len(result.markdown),
                "size_kb":      round(len(result.markdown.encode()) / 1024, 1),
                "frames":       result.frame_count,
                "dedup_removed": result.dedup_removed,
                "vision_calls": result.vision_calls,
                "duration":     result.duration_sec,
                "language":     result.language,
            }
            _finish_job(job_id, True, markdown=result.markdown, stats=stats)
        else:
            _finish_job(job_id, False, error=result.error or "Analysis failed.")
    except Exception as e:
        _finish_job(job_id, False, error=str(e))
    finally:
        try: os.remove(video_path)
        except: pass


# ── Background: YouTube download + analyse ───────────────────────────────────
def _run_youtube_job(job_id: str, url: str):
    from video_analyzer import analyze_video
    q = _jobs[job_id]["queue"]

    def progress(msg, pct=None):
        q.put({"type": "progress", "msg": msg, "pct": pct or 0})

    tmp_dir  = tempfile.mkdtemp(prefix="yt_dl_")
    out_tmpl = os.path.join(tmp_dir, "%(title)s.%(ext)s")

    try:
        progress("Fetching video info...", 3)
        title_r = subprocess.run(
            [sys.executable, "-m", "yt_dlp", "--print", "%(title)s", "--no-playlist", url],
            capture_output=True, text=True, timeout=30
        )
        raw_title  = title_r.stdout.strip() or "YouTube Video"
        safe_title = re.sub(r'[\\/*?:"<>|]', "_", raw_title)[:80]
        filename   = safe_title + ".mp4"

        progress(f"Downloading: {raw_title[:60]}...", 5)
        dl = subprocess.run(
            [sys.executable, "-m", "yt_dlp",
             "--format", "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best",
             "--merge-output-format", "mp4",
             "--no-playlist", "--output", out_tmpl, url],
            capture_output=True, text=True, timeout=None
        )

        if dl.returncode != 0:
            err = (dl.stderr.strip().splitlines() or ["yt-dlp failed."])[-1]
            _finish_job(job_id, False, error=f"Download failed: {err}")
            return

        mp4s = sorted(Path(tmp_dir).glob("*.mp4"), key=os.path.getsize, reverse=True)
        if not mp4s:
            all_files = list(Path(tmp_dir).iterdir())
            if not all_files:
                _finish_job(job_id, False, error="Download produced no file.")
                return
            mp4s = sorted(all_files, key=os.path.getsize, reverse=True)

        video_path = str(mp4s[0])
        size_mb    = os.path.getsize(video_path) / (1024 * 1024)
        progress(f"Downloaded {size_mb:.1f} MB. Starting analysis...", 8)

        result = analyze_video(video_path, filename, progress_callback=progress, api_key=_api_key)
        if result.success:
            stats = {
                "words":        len(result.markdown.split()),
                "lines":        result.markdown.count("\n"),
                "chars":        len(result.markdown),
                "size_kb":      round(len(result.markdown.encode()) / 1024, 1),
                "frames":       result.frame_count,
                "dedup_removed": result.dedup_removed,
                "vision_calls": result.vision_calls,
                "duration":     result.duration_sec,
                "language":     result.language,
            }
            _finish_job(job_id, True, markdown=result.markdown, stats=stats)
        else:
            _finish_job(job_id, False, error=result.error or "Analysis failed.")

    except Exception as e:
        _finish_job(job_id, False, error=str(e))
    finally:
        try:
            import shutil
            shutil.rmtree(tmp_dir, ignore_errors=True)
        except: pass


# ── Shared SSE stream ─────────────────────────────────────────────────────────
def _stream_job(job_id: str):
    with _jobs_lock:
        job = _jobs.get(job_id)
    if not job:
        return jsonify({"error": "Job not found"}), 404

    def event_stream():
        q = job["queue"]
        while True:
            try:
                msg = q.get(timeout=120)
                yield f"data: {json.dumps(msg)}\n\n"
                if msg["type"] in ("done", "error"):
                    _cleanup_job(job_id)
                    break
            except queue.Empty:
                yield f"data: {json.dumps({'type': 'ping'})}\n\n"

    return Response(
        stream_with_context(event_stream()),
        mimetype="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    )


# ── Helpers ───────────────────────────────────────────────────────────────────
def _save_upload(file) -> str:
    uid       = int(time.time() * 1000)
    safe_name = re.sub(r'[^\w.\-]', '_', Path(file.filename).name)
    tmp_path  = os.path.join(UPLOAD_FOLDER, f"{uid}_{safe_name}")
    file.save(tmp_path)
    return tmp_path


# ── Routes ────────────────────────────────────────────────────────────────────
@app.route("/")
def index():
    return send_from_directory(".", "index.html")


@app.route("/api/status")
def status():
    return jsonify({
        **check_markitdown(),
        "whisper": check_whisper(),
        "ffmpeg":  check_ffmpeg(),
        "ocr":     check_ocr(),
    })


@app.route("/api/check-ytdlp")
def check_ytdlp_route():
    return jsonify({"available": _check_ytdlp()})


@app.route("/api/convert", methods=["POST"])
def convert():
    """
    Documents/images: converted synchronously (fast).
    Audio/video: converted in background job, returns job_id for SSE streaming.
    """
    if "file" not in request.files:
        return jsonify({"success": False, "error": "No file provided."}), 400
    file = request.files["file"]
    if not file.filename:
        return jsonify({"success": False, "error": "Empty filename."}), 400

    ext = Path(file.filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        return jsonify({"success": False, "error": f"File type '{ext}' not supported."}), 400

    tmp_path = _save_upload(file)

    # Audio — background job
    if ext in AUDIO_EXTS:
        job_id = _make_job("audio")
        threading.Thread(
            target=_run_audio_job,
            args=(job_id, tmp_path),
            daemon=True
        ).start()
        return jsonify({"success": True, "job_id": job_id, "async": True})

    # Video (audio-only mode) — background job
    if ext in VIDEO_EXTS:
        job_id = _make_job("video")
        threading.Thread(
            target=_run_video_audio_job,
            args=(job_id, tmp_path, file.filename),
            daemon=True
        ).start()
        return jsonify({"success": True, "job_id": job_id, "async": True})

    # Documents / images — synchronous (usually fast)
    success, content = convert_document(tmp_path)
    try: os.remove(tmp_path)
    except: pass

    if success:
        return jsonify({
            "success": True,
            "markdown": content,
            "stats": {
                "words":   len(content.split()),
                "lines":   content.count("\n"),
                "chars":   len(content),
                "size_kb": round(len(content.encode()) / 1024, 1),
            }
        })
    return jsonify({"success": False, "error": content}), 500


@app.route("/api/convert/stream/<job_id>")
def convert_stream(job_id: str):
    return _stream_job(job_id)


@app.route("/api/analyze-video", methods=["POST"])
def analyze_video_route():
    if "file" not in request.files:
        return jsonify({"success": False, "error": "No file provided."}), 400
    file = request.files["file"]
    if not file.filename:
        return jsonify({"success": False, "error": "Empty filename."}), 400

    ext = Path(file.filename).suffix.lower()
    if ext not in VIDEO_EXTS:
        return jsonify({"success": False, "error": f"'{ext}' is not a video file."}), 400

    tmp_path = _save_upload(file)
    job_id   = _make_job("deep")
    threading.Thread(
        target=_run_deep_analysis_job,
        args=(job_id, tmp_path, file.filename),
        daemon=True
    ).start()
    return jsonify({"success": True, "job_id": job_id})


@app.route("/api/analyze-video/stream/<job_id>")
def stream_analysis(job_id: str):
    return _stream_job(job_id)


@app.route("/api/youtube", methods=["POST"])
def youtube_analyze():
    data = request.get_json(silent=True) or {}
    url  = (data.get("url") or "").strip()

    if not url:
        return jsonify({"success": False, "error": "No URL provided."}), 400
    if not re.search(r"(youtube\.com|youtu\.be)", url):
        return jsonify({"success": False, "error": "URL doesn't look like a YouTube link."}), 400
    if not _check_ytdlp():
        return jsonify({"success": False, "error": "yt-dlp not installed.\nRun: pip install yt-dlp"}), 500

    job_id = _make_job("yt")
    with _jobs_lock:
        _jobs[job_id]["url"] = url
    threading.Thread(target=_run_youtube_job, args=(job_id, url), daemon=True).start()
    return jsonify({"success": True, "job_id": job_id})


# ── Settings routes ──────────────────────────────────────────────────────────
@app.route("/api/settings", methods=["GET"])
def get_settings():
    return jsonify({
        "has_api_key": bool(_api_key),
        "api_key_preview": (_api_key[:8] + "..." + _api_key[-4:]) if len(_api_key) > 12 else ("set" if _api_key else "")
    })


@app.route("/api/settings", methods=["POST"])
def save_settings():
    global _api_key
    data    = request.get_json(silent=True) or {}
    new_key = data.get("api_key", "").strip()

    if new_key:
        _api_key = new_key
        # Persist to .env file
        env_path = os.path.join(os.path.dirname(__file__), ".env")
        try:
            # Read existing content
            existing = ""
            if os.path.exists(env_path):
                with open(env_path) as f:
                    existing = f.read()

            # Replace or append the key
            if "ANTHROPIC_API_KEY" in existing:
                existing = re.sub(
                    r"ANTHROPIC_API_KEY=.*",
                    f"ANTHROPIC_API_KEY={new_key}",
                    existing
                )
            else:
                existing += f"\nANTHROPIC_API_KEY={new_key}\n"

            with open(env_path, "w") as f:
                f.write(existing)
        except Exception as e:
            return jsonify({"success": False, "error": f"Could not save .env: {e}"}), 500

        return jsonify({"success": True, "message": "API key saved to .env"})
    else:
        # Clear key
        _api_key = ""
        return jsonify({"success": True, "message": "API key cleared"})


# ── Startup ───────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    print("\n" + "=" * 55)
    print("  MarkItDown Dashboard  *  http://localhost:5000")
    print("=" * 55)
    md  = check_markitdown()
    w   = check_whisper()
    ocr = check_ocr()
    print(f"  {'OK' if md['installed']  else 'XX'} markitdown")
    print(f"  {'OK' if w['available']   else '--'} whisper   ({w['backend'] or 'pip install faster-whisper'})")
    print(f"  {'OK' if ocr['available'] else '--'} tesseract (optional)")
    print(f"  -- ffmpeg / yt-dlp  (checking in background...)")
    print("=" * 55 + "\n")
    app.run(debug=False, port=5000, host="127.0.0.1", threaded=True)
