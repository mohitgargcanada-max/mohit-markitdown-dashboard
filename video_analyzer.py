"""
video_analyzer.py — Fast Deep Video Analysis Engine v2

Speed improvements:
  1. Whisper runs FIRST (parallel with frame extraction via threads)
  2. SRT-guided frame extraction — frames at sentence boundaries (keyframe-blogger approach)
  3. Single-pass ffmpeg with combined scene+interval filter
  4. Parallel Vision + OCR via ThreadPoolExecutor
  5. Auto Whisper model selection: tiny/base/large based on GPU availability
  6. Aggressive SSIM downsampling (80x45px) — 10x faster dedup

Pipeline (concurrent):
  Thread A: ffmpeg frame extraction → SSIM dedup
  Thread B: ffmpeg audio extract → Whisper transcribe (produces SRT timestamps)
  Join: use Whisper timestamps to enrich/replace frame selection
  Then: parallel OCR + Vision on final frame set
"""

import crop
import gpu_whisper
import os
import re
import sys
import base64
import subprocess
import tempfile
import json
import time
import shutil
from pathlib import Path
from dataclasses import dataclass, field
from concurrent.futures import ThreadPoolExecutor, as_completed
import threading

# ── Constants ─────────────────────────────────────────────────────────────────
FRAME_INTERVAL_SEC  = 30     # fallback interval if Whisper produces no segments
SCENE_THRESHOLD     = 0.35   # scene change sensitivity
SSIM_THRESHOLD      = 0.98   # higher keeps more; charts on white look alike
SSIM_SIZE           = (80, 45)  # tiny thumbnail for fast comparison
OCR_MIN_WORDS       = 20     # frames with fewer OCR words also get Vision
CLAUDE_MODEL        = "claude-sonnet-4-6"
CLAUDE_MAX_TOKENS   = 400    # shorter = faster per frame
VISION_WORKERS      = 6      # parallel Claude Vision calls
OCR_WORKERS         = 4      # parallel Tesseract calls
MIN_SRT_GAP_SEC     = 4.0    # minimum gap between SRT-guided frames


def _optional_timeout_env(name: str):
    value = os.environ.get(name, "").strip()
    if not value:
        return None
    try:
        seconds = float(value)
    except ValueError:
        return None
    return seconds if seconds > 0 else None


PROCESS_TIMEOUT = _optional_timeout_env("MARKITDOWN_PROCESS_TIMEOUT_SEC")


# ── Data structures ───────────────────────────────────────────────────────────
@dataclass
class FrameResult:
    timestamp_sec:  float
    timestamp_str:  str
    frame_path:     str
    ocr_text:       str  = ""
    ocr_word_count: int  = 0
    vision_desc:    str  = ""
    used_vision:    bool = False
    source:         str  = "interval"   # "srt", "scene", "interval"
    error:          str  = ""


@dataclass
class TranscriptSegment:
    start: float
    end:   float
    text:  str


@dataclass
class VideoAnalysisResult:
    success:       bool
    error:         str   = ""
    duration_sec:  float = 0
    language:      str   = ""
    frames:        list  = field(default_factory=list)
    transcript:    list  = field(default_factory=list)
    frame_count:   int   = 0
    dedup_removed: int   = 0
    vision_calls:  int   = 0
    markdown:      str   = ""


# ── Utilities ─────────────────────────────────────────────────────────────────
def fmt_ts(seconds: float) -> str:
    s = int(seconds)
    h, r = divmod(s, 3600)
    m, s = divmod(r, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def image_to_base64(path: str) -> str:
    with open(path, "rb") as f:
        return base64.b64encode(f.read()).decode()


def get_video_duration(video_path: str) -> float:
    try:
        r = subprocess.run(
            ["ffprobe", "-v", "quiet", "-print_format", "json",
             "-show_format", video_path],
            capture_output=True, text=True, timeout=15
        )
        return float(json.loads(r.stdout)["format"].get("duration", 0))
    except Exception:
        return 0.0


def _detect_gpu() -> tuple[bool, str]:
    """Returns (has_gpu, device_string) for faster-whisper."""
    try:
        if gpu_whisper.has_gpu():
            return True, "cuda"
    except ImportError:
        pass
    return False, "cpu"


def _choose_whisper_model(has_gpu: bool, duration_sec: float) -> tuple[str, str]:
    """
    Auto-select Whisper model:
    - GPU available → large-v3 (best quality)
    - CPU + short video (<10 min) → base (balanced)
    - CPU + long video (>10 min) → tiny (fast)
    Returns (model_size, compute_type)
    """
    if has_gpu:
        return "large-v3", "float16"
    if duration_sec < 600:
        return "base", "int8"
    return "tiny", "int8"


# ── Step A (parallel): Whisper transcription ──────────────────────────────────
def transcribe_and_get_segments(
    video_path: str,
    work_dir: str,
    duration_sec: float,
    progress_cb=None,
    translate_to_english: bool = False
) -> tuple[list[TranscriptSegment], str, float]:
    """
    Extract audio + transcribe. Returns (segments, language, duration).
    Runs in a background thread concurrently with frame extraction.
    """
    def p(msg): 
        if progress_cb: progress_cb(msg)

    audio_path = os.path.join(work_dir, "audio.wav")
    p("Extracting audio track...")
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-i", video_path, "-vn",
             "-acodec", "pcm_s16le", "-ar", "16000", "-ac", "1", audio_path],
            capture_output=True, timeout=PROCESS_TIMEOUT
        )
    except Exception as e:
        p(f"Audio extraction failed: {e}")
        return [], "unknown", 0.0

    if not os.path.exists(audio_path) or os.path.getsize(audio_path) == 0:
        p("Audio extraction produced no output.")
        return [], "unknown", 0.0

    has_gpu, device = _detect_gpu()
    model_size, compute_type = _choose_whisper_model(has_gpu, duration_sec)
    task_label = "translating to English" if translate_to_english else "transcribing"
    p(f"Whisper {task_label} with {model_size} on {device} (compute={compute_type})...")

    # faster-whisper
    try:
        raw_segs, info = gpu_whisper.transcribe(
            audio_path,
            task="translate" if translate_to_english else "transcribe",
            cpu_size=model_size,
            beam_size=3 if model_size == "tiny" else 5,
            vad_filter=True,           # skip silent sections — faster
            vad_parameters={"min_silence_duration_ms": 500}
        )
        segs = [TranscriptSegment(s.start, s.end, s.text.strip()) for s in raw_segs]
        lang = f"{info.language}->en" if translate_to_english else info.language
        p(f"Whisper done: {len(segs)} segments, language={lang}")
        return segs, lang, info.duration
    except ImportError:
        pass
    except Exception as e:
        p(f"faster-whisper error: {e}")

    # openai-whisper fallback
    try:
        import whisper
        model = whisper.load_model("base")
        result = model.transcribe(audio_path, task="translate" if translate_to_english else "transcribe")
        segs = [TranscriptSegment(s["start"], s["end"], s["text"].strip())
                for s in result.get("segments", [])]
        p(f"Whisper done: {len(segs)} segments")
        lang = result.get("language", "unknown")
        return segs, f"{lang}->en" if translate_to_english else lang, 0.0
    except Exception as e:
        p(f"whisper error: {e}")

    return [], "unknown", 0.0


# ── SRT-guided frame timestamps (keyframe-blogger approach) ───────────────────
def get_srt_frame_timestamps(
    segments: list[TranscriptSegment],
    min_gap_sec: float = MIN_SRT_GAP_SEC
) -> list[tuple[float, str]]:
    """
    Pick frame timestamps at sentence boundaries from Whisper segments.
    Only selects at end of complete thoughts (sentences ending in . ? !)
    with minimum gap enforced to avoid redundant frames.
    Inspired by keyframe-blogger's extract_frames.py approach.
    """
    timestamps = []
    last_ts    = -min_gap_sec

    for seg in segments:
        text = seg.text.strip()
        if not text:
            continue

        # Complete thought: ends with sentence-ending punctuation
        is_complete = text[-1] in ".?!:" or len(text) > 60

        # Important/long content threshold (keyframe-blogger: >50 chars)
        is_important = len(text) > 50

        ts = seg.end

        if (is_complete or is_important) and (ts - last_ts) >= min_gap_sec:
            timestamps.append((ts, "srt"))
            last_ts = ts

    return timestamps


# ── Step B (parallel): Single-pass frame extraction ──────────────────────────
def extract_keyframes_fast(
    video_path: str,
    output_dir: str,
    srt_timestamps: list[tuple[float, str]] = None,
    duration_sec: float = 0,
    frame_interval_sec: int | None = None,
    frame_width: int | None = None
) -> list[tuple[float, str, str]]:
    """
    Fast single-pass frame extraction combining:
    1. SRT-guided timestamps (sentence boundaries from Whisper)
    2. Scene change detection
    3. Fixed interval fallback for gaps

    Returns list of (timestamp_sec, frame_path, source) tuples.
    """
    frames = {}  # int(ts) -> (ts, path, source)

    # ── Strategy 1: SRT-guided (most semantically meaningful) ──
    if srt_timestamps:
        srt_dir = os.path.join(output_dir, "srt")
        os.makedirs(srt_dir, exist_ok=True)
        for ts, source in srt_timestamps:
            out_path = os.path.join(srt_dir, f"frame_{int(ts*100):010d}.jpg")
            try:
                subprocess.run(
                    ["ffmpeg", "-y", "-ss", str(ts), "-i", video_path,
                     "-frames:v", "1", "-q:v", "3", out_path],
                    capture_output=True, timeout=PROCESS_TIMEOUT
                )
                if os.path.exists(out_path) and os.path.getsize(out_path) > 0:
                    key = int(ts)
                    if key not in frames:
                        frames[key] = (ts, out_path, "srt")
            except Exception:
                continue

    # ── Strategy 2: Single-pass scene change + interval combined ──
    # Use ffmpeg select filter: scene changes OR every N seconds
    combined_dir = os.path.join(output_dir, "combined")
    os.makedirs(combined_dir, exist_ok=True)

    interval = int(frame_interval_sec or FRAME_INTERVAL_SEC)
    # Adaptive interval: shorter for short videos
    if duration_sec > 0:
        if duration_sec < 300:    interval = 15
        elif duration_sec < 1800: interval = 30
        else:                     interval = 60

    vf_filter = (
        f"select='gt(scene,{SCENE_THRESHOLD})+isnan(prev_selected_t)+"
        f"gte(t-prev_selected_t\\,{interval})',showinfo"
    )
    if frame_width:
        vf_filter += f",scale={int(frame_width)}:-2"

    try:
        r = subprocess.run(
            ["ffmpeg", "-y", "-i", video_path,
             "-vf", vf_filter,
             "-fps_mode", "vfr",
             "-q:v", "3",
             os.path.join(combined_dir, "frame_%08d.jpg")],
            capture_output=True, text=True, timeout=PROCESS_TIMEOUT
        )
        pts_times = re.findall(r"pts_time:([\d.]+)", r.stderr)
        ffiles    = sorted(Path(combined_dir).glob("frame_*.jpg"))
        for i, fpath in enumerate(ffiles):
            ts  = float(pts_times[i]) if i < len(pts_times) else i * interval
            key = int(ts)
            src = "scene" if i < len(pts_times) else "interval"
            if key not in frames:
                frames[key] = (ts, str(fpath), src)
    except Exception:
        # Fallback: pure interval if combined filter fails
        try:
            subprocess.run(
                ["ffmpeg", "-y", "-i", video_path,
                 "-vf", f"fps=1/{interval}",
                 "-q:v", "3",
                 os.path.join(combined_dir, "fb_%08d.jpg")],
                capture_output=True, timeout=PROCESS_TIMEOUT
            )
            for i, fpath in enumerate(sorted(Path(combined_dir).glob("fb_*.jpg"))):
                ts  = i * interval
                key = int(ts)
                if key not in frames:
                    frames[key] = (ts, str(fpath), "interval")
        except Exception:
            pass

    result = sorted(frames.values(), key=lambda x: x[0])
    return result


# ── SSIM deduplication (fast tiny-thumbnail version) ─────────────────────────
def _similarity_fast(path_a: str, path_b: str) -> float:
    """Ultra-fast similarity using tiny 80x45 thumbnail pixel diff."""
    try:
        from PIL import Image
        import numpy as np
        a = np.array(Image.open(path_a).convert("L").resize(SSIM_SIZE), dtype=float)
        b = np.array(Image.open(path_b).convert("L").resize(SSIM_SIZE), dtype=float)
        return 1.0 - (np.mean(np.abs(a - b)) / 255.0)
    except Exception:
        return 0.0


def deduplicate_frames(
    frames: list[tuple[float, str, str]]
) -> tuple[list[tuple[float, str, str]], int]:
    if not frames:
        return [], 0
    kept    = [frames[0]]
    removed = 0
    for item in frames[1:]:
        if _similarity_fast(kept[-1][1], item[1]) >= SSIM_THRESHOLD:
            # Prefer SRT frames over interval frames if similar
            if item[2] == "srt" and kept[-1][2] != "srt":
                kept[-1] = item   # replace with SRT version
            else:
                removed += 1
        else:
            kept.append(item)
    return kept, removed


def limit_frame_budget(frames: list[tuple[float, str, str]], max_frames: int | None) -> tuple[list[tuple[float, str, str]], int]:
    if not max_frames or max_frames <= 0 or len(frames) <= max_frames:
        return frames, 0
    keep = {0, len(frames) - 1}
    srt_indices = [i for i, item in enumerate(frames) if item[2] == "srt"]
    for i in srt_indices:
        keep.add(i)
        if len(keep) >= max_frames:
            break
    remaining = max_frames - len(keep)
    if remaining > 0:
        candidates = [i for i in range(len(frames)) if i not in keep]
        if candidates:
            step = max(1, len(candidates) / remaining)
            for n in range(remaining):
                keep.add(candidates[min(int(n * step), len(candidates) - 1)])
    limited = [frames[i] for i in sorted(keep)]
    return limited, len(frames) - len(limited)


# ── Parallel OCR ─────────────────────────────────────────────────────────────
def _ocr_one(frame_path: str) -> tuple[str, int]:
    try:
        import pytesseract
        from PIL import Image
        text = pytesseract.image_to_string(Image.open(frame_path), config="--psm 6").strip()
        return text, len(text.split()) if text else 0
    except Exception:
        return "", 0


def ocr_frames_parallel(frames: list[tuple]) -> list[tuple[str, int]]:
    """Run OCR on all frames in parallel. Returns list of (text, word_count)."""
    results = [None] * len(frames)
    with ThreadPoolExecutor(max_workers=OCR_WORKERS) as ex:
        futs = {ex.submit(_ocr_one, f[1]): i for i, f in enumerate(frames)}
        for fut in as_completed(futs):
            results[futs[fut]] = fut.result()
    return results


# ── Parallel Claude Vision ────────────────────────────────────────────────────
def _vision_one(
    frame_path: str,
    timestamp_str: str,
    ocr_text: str,
    video_context: str,
    api_key: str = "",
    focus_prompt: str = ""
) -> str:
    if not api_key:
        return ""   # no key — skip silently

    try:
        import urllib.request as urlreq
        import urllib.error

        ocr_hint = ""
        if ocr_text and len(ocr_text.split()) >= OCR_MIN_WORDS:
            ocr_hint = f"\n\nOCR found this text:\n```\n{ocr_text[:600]}\n```"

        focus = f"\n\nUser focus: {focus_prompt}" if focus_prompt else ""
        prompt = (
            f"Frame at {timestamp_str}. {video_context}\n{ocr_hint}\n\n"
            "Describe briefly (max 100 words): what is shown, key text/titles, "
            "charts/diagrams, or actions. Be specific and factual."
            f"{focus}"
        )

        payload = {
            "model": CLAUDE_MODEL,
            "max_tokens": CLAUDE_MAX_TOKENS,
            "messages": [{
                "role": "user",
                "content": [
                    {"type": "image", "source": {
                        "type": "base64",
                        "media_type": "image/jpeg",
                        "data": image_to_base64(frame_path)
                    }},
                    {"type": "text", "text": prompt}
                ]
            }]
        }

        req = urlreq.Request(
            "https://api.anthropic.com/v1/messages",
            data=json.dumps(payload).encode(),
            headers={
                "Content-Type": "application/json",
                "anthropic-version": "2023-06-01",
                "x-api-key": api_key
            },
            method="POST"
        )
        with urlreq.urlopen(req, timeout=45) as resp:
            data = json.loads(resp.read())
            for block in data.get("content", []):
                if block.get("type") == "text":
                    return block["text"].strip()
        return ""
    except Exception as e:
        return f"[Vision failed: {e}]"


def vision_frames_parallel(
    frames: list[tuple],
    ocr_results: list[tuple[str, int]],
    video_context: str,
    progress_cb=None,
    api_key: str = "",
    vision_mode: str = "smart",
    focus_prompt: str = "",
    describe=None
) -> list[str]:
    """
    Run Claude Vision on all frames in parallel using ThreadPoolExecutor.
    Returns list of description strings. Skips all calls if no api_key.
    """
    if not (api_key or describe) or vision_mode == "never":
        return [""] * len(frames)   # no key — skip all Vision calls

    descriptions = [""] * len(frames)
    completed    = [0]
    lock         = threading.Lock()
    total        = len(frames)

    def _task(i, frame_item, ocr_text):
        ts_str = fmt_ts(frame_item[0])
        if describe:
            prompt = (f"Frame at {ts_str}. {video_context}\nOn-screen text: {ocr_text[:600]}\n"
                      "Write concise study notes on the shared content only: title, bullet text, tables. "
                      "For a price chart give ticker, timeframe, price range, key levels, moving averages, "
                      "bar type (price bars or candlesticks), pattern, volume and every annotation with its "
                      "numbers copied exactly. Write [unclear] for any digit you cannot read. "
                      "Do not describe the meeting app, taskbar, chat, webcam or page layout. " + focus_prompt)
            try:
                desc = describe(frame_item[1], prompt)
            except Exception as e:
                desc = f"[Vision failed: {e}]"
        else:
            desc = _vision_one(frame_item[1], ts_str, ocr_text, video_context, api_key, focus_prompt)
        with lock:
            completed[0] += 1
            if progress_cb and completed[0] % 5 == 0:
                progress_cb(
                    f"Vision: {completed[0]}/{total} frames analysed...",
                    40 + int((completed[0] / total) * 25)
                )
        return i, desc

    with ThreadPoolExecutor(max_workers=VISION_WORKERS) as ex:
        frame_indices = range(total)
        if vision_mode == "smart" and ocr_results:
            frame_indices = [
                i for i, item in enumerate(frames)
                if item[2] == "srt" or ocr_results[i][1] < OCR_MIN_WORDS
            ]
        futs = {
            ex.submit(_task, i, frames[i], ocr_results[i][0] if ocr_results else "")
            : i for i in frame_indices
        }
        for fut in as_completed(futs):
            i, desc = fut.result()
            descriptions[i] = desc

    return descriptions


# ── Transcript alignment ──────────────────────────────────────────────────────
def get_transcript_window(
    segments: list[TranscriptSegment],
    start_sec: float, end_sec: float
) -> str:
    return " ".join(
        seg.text for seg in segments
        if seg.start <= end_sec and seg.end >= start_sec
    ).strip()


# ── Report generation ─────────────────────────────────────────────────────────
def build_markdown_report(
    result: VideoAnalysisResult,
    filename: str,
    frame_data: list[tuple]  = None,
    descriptions: list[str]  = None,
    ocr_results: list[tuple] = None,
    focus_prompt: str = "",
    image_refs: list[str] = None
) -> str:
    lines = []
    lines.append(f"# Video Analysis: {filename}\n")
    lines.append("| Property | Value |")
    lines.append("|---|---|")
    if result.duration_sec:
        lines.append(f"| Duration | {fmt_ts(result.duration_sec)} ({result.duration_sec:.0f}s) |")
    if result.language and result.language != "unknown":
        lines.append(f"| Language | {result.language.upper()} |")
    if focus_prompt:
        lines.append(f"| Focus | {focus_prompt} |")
    lines.append(f"| Frames Analysed | {result.frame_count} |")
    if result.dedup_removed:
        lines.append(f"| Duplicates Removed | {result.dedup_removed} |")
    lines.append(f"| Vision Calls | {result.vision_calls} |")
    lines.append(f"| Transcript Segments | {len(result.transcript)} |")

    src_counts = {}
    if frame_data:
        for _, _, src in frame_data:
            src_counts[src] = src_counts.get(src, 0) + 1
    if src_counts:
        lines.append(f"| Frame Sources | " +
                     ", ".join(f"{v} {k}" for k, v in sorted(src_counts.items())) + " |")
    lines.append("")

    if frame_data:
        lines.append("---\n")
        lines.append("## Visual Timeline\n")
        for i, (ts, fpath, src) in enumerate(frame_data):
            ts_str   = fmt_ts(ts)
            src_tag  = {"srt": "📝", "scene": "🎬", "interval": "⏱"}.get(src, "⏱")
            ocr_text = ocr_results[i][0] if ocr_results else ""
            ocr_wc   = ocr_results[i][1] if ocr_results else 0
            desc     = descriptions[i] if descriptions else ""

            lines.append(f"### {src_tag} [{ts_str}]")
            if image_refs:
                lines.append(f"![Frame at {ts_str}](<{image_refs[i]}>)\n")

            if ocr_text and ocr_wc >= OCR_MIN_WORDS:
                trimmed = ocr_text[:1000] + ("\n...[truncated]" if len(ocr_text) > 1000 else "")
                lines.append(f"**On-screen text:**\n```\n{trimmed}\n```")

            if desc:
                lines.append(f"**Visual:** {desc}")

            if result.transcript:
                t_start = max(0, ts - 15)
                t_end   = ts + 30
                spoken  = get_transcript_window(result.transcript, t_start, t_end)
                if spoken:
                    lines.append(f"**Spoken ({fmt_ts(t_start)}-{fmt_ts(t_end)}):** {spoken}")

            lines.append("")

    if result.transcript:
        lines.append("---\n")
        lines.append("## Full Transcript\n")
        if result.language and result.language != "unknown":
            lines.append(f"*Language: {result.language.upper()}*\n")
        for seg in result.transcript:
            lines.append(f"[{fmt_ts(seg.start)} -> {fmt_ts(seg.end)}] {seg.text}")
        lines.append("")

    return "\n".join(lines)


# ── Main entry point ──────────────────────────────────────────────────────────
def analyze_video(
    video_path: str,
    filename: str,
    progress_callback=None,
    api_key: str = "",
    frame_interval_sec: int | None = None,
    vision_mode: str = "smart",
    max_frames: int | None = None,
    frame_width: int | None = None,
    focus_prompt: str = "",
    start_sec: float | None = None,
    end_sec: float | None = None,
    transcript_segments: list[TranscriptSegment] | None = None,
    transcript_language: str = "",
    translate_to_english: bool = False,
    describe=None,
    asset_dir: str = "",
    asset_ref: str = ""
) -> VideoAnalysisResult:
    """
    Fast parallel pipeline:
    - Whisper transcription + frame extraction run concurrently
    - SRT timestamps guide semantic frame selection
    - Parallel OCR + Vision for maximum speed
    - api_key: Anthropic API key for Claude Vision (optional — skipped if empty)
    """
    def p(msg, pct=None):
        if progress_callback:
            progress_callback(msg, pct)

    result   = VideoAnalysisResult(success=False)
    work_dir = tempfile.mkdtemp(prefix="vidanalysis_")
    source_video_path = video_path

    try:
        if start_sec is not None or end_sec is not None:
            clip_path = os.path.join(work_dir, "clip_input.mp4")
            cmd = ["ffmpeg", "-y"]
            if start_sec is not None and start_sec > 0:
                cmd += ["-ss", str(start_sec)]
            cmd += ["-i", video_path]
            if end_sec is not None and start_sec is not None and end_sec > start_sec:
                cmd += ["-t", str(end_sec - start_sec)]
            elif end_sec is not None and end_sec > 0:
                cmd += ["-t", str(end_sec)]
            cmd += ["-c", "copy", clip_path]
            p("Creating focused analysis clip...", 2)
            subprocess.run(cmd, capture_output=True, timeout=PROCESS_TIMEOUT)
            if os.path.exists(clip_path) and os.path.getsize(clip_path) > 0:
                video_path = clip_path

        p("Getting video info...", 3)
        result.duration_sec = get_video_duration(video_path)
        dur = result.duration_sec
        p(f"Duration: {fmt_ts(dur)} — starting parallel extraction + transcription...", 5)

        # ── Run Whisper and frame extraction IN PARALLEL ──────────────────────
        whisper_result = [None]  # shared mutable container
        frames_result  = [None]

        def run_whisper():
            if transcript_segments is not None:
                whisper_result[0] = (transcript_segments, transcript_language or "captions", dur)
                p("[Audio] Using existing captions/transcript")
                return
            segs, lang, dur2 = transcribe_and_get_segments(
                video_path, work_dir, dur,
                progress_cb=lambda msg: p(f"[Audio] {msg}"),
                translate_to_english=translate_to_english
            )
            whisper_result[0] = (segs, lang, dur2)

        def run_frames():
            # Wait a moment — Whisper starts audio extraction first,
            # frame extraction can proceed fully in parallel
            frame_dir = os.path.join(work_dir, "frames")
            os.makedirs(frame_dir, exist_ok=True)
            raw = extract_keyframes_fast(
                video_path, frame_dir, srt_timestamps=None, duration_sec=dur,
                frame_interval_sec=frame_interval_sec, frame_width=frame_width
            )
            frames_result[0] = raw
            p(f"[Frames] Extracted {len(raw)} raw frames", 25)

        t_whisper = threading.Thread(target=run_whisper, daemon=True)
        t_frames  = threading.Thread(target=run_frames,  daemon=True)

        t_whisper.start()
        t_frames.start()

        # Show progress while waiting
        wait_start = time.time()
        while t_whisper.is_alive() or t_frames.is_alive():
            time.sleep(2)
            elapsed = int(time.time() - wait_start)
            w_done  = not t_whisper.is_alive()
            f_done  = not t_frames.is_alive()
            p(f"Parallel processing: transcription={'done' if w_done else 'running'}, "
              f"frames={'done' if f_done else 'running'} ({elapsed}s)...", 15)

        t_whisper.join()
        t_frames.join()

        segs, language, dur2 = whisper_result[0] or ([], "unknown", 0.0)
        raw_frames            = frames_result[0] or []

        result.transcript = segs
        result.language   = language
        if dur2: result.duration_sec = dur2

        p(f"Parallel done: {len(segs)} transcript segments, {len(raw_frames)} raw frames", 30)

        # ── SRT-guided frame enrichment ───────────────────────────────────────
        if segs:
            p("Applying SRT-guided frame selection (sentence boundaries)...", 32)
            srt_ts    = get_srt_frame_timestamps(segs)
            frame_dir = os.path.join(work_dir, "frames")

            # Extract frames at SRT timestamps
            srt_dir = os.path.join(frame_dir, "srt")
            os.makedirs(srt_dir, exist_ok=True)
            with ThreadPoolExecutor(max_workers=8) as ex:
                def extract_srt_frame(args):
                    ts, _ = args
                    out   = os.path.join(srt_dir, f"srt_{int(ts*100):012d}.jpg")
                    try:
                        subprocess.run(
                            ["ffmpeg", "-y", "-ss", str(ts), "-i", video_path,
                             "-frames:v", "1", "-q:v", "3",
                             *(["-vf", f"scale={int(frame_width)}:-2"] if frame_width else []),
                             out],
                            capture_output=True, timeout=PROCESS_TIMEOUT
                        )
                        if os.path.exists(out) and os.path.getsize(out) > 0:
                            return (ts, out, "srt")
                    except Exception:
                        pass
                    return None
                srt_frame_results = list(ex.map(extract_srt_frame, srt_ts))

            srt_frames = [r for r in srt_frame_results if r is not None]
            p(f"SRT extraction: {len(srt_frames)} semantic frames from {len(srt_ts)} sentence boundaries", 35)

            # Merge SRT frames with scene/interval frames
            all_frames_dict = {}
            for item in raw_frames:
                key = int(item[0])
                all_frames_dict[key] = item
            for item in srt_frames:
                key = int(item[0])
                all_frames_dict[key] = item  # SRT overrides if same second

            raw_frames = sorted(all_frames_dict.values(), key=lambda x: x[0])
            p(f"Combined frame set: {len(raw_frames)} frames", 37)

        if not raw_frames:
            result.error = "No frames could be extracted. Is ffmpeg installed?"
            return result

        # ── SSIM deduplication ────────────────────────────────────────────────
        p("Cropping frames to the shared screen...", 37)
        with ThreadPoolExecutor(max_workers=8) as ex:   # before dedup: chat scrolling is not a new screen
            cropped = sum(1 for box in ex.map(crop.crop_to_shared_screen, [f[1] for f in raw_frames]) if box)
        p(f"Cropped {cropped}/{len(raw_frames)} frames", 38)
        p(f"Deduplicating {len(raw_frames)} frames...", 38)
        deduped, removed = deduplicate_frames(raw_frames)
        limited, budget_removed = limit_frame_budget(deduped, max_frames)
        if budget_removed:
            p(f"Frame budget: kept {len(limited)}, skipped {budget_removed}", 40)
            deduped = limited
        result.dedup_removed = removed
        result.frame_count   = len(deduped)
        p(f"Dedup: {removed} removed, {len(deduped)} unique frames remain", 40)

        # ── Parallel OCR ──────────────────────────────────────────────────────
        p(f"Running OCR on {len(deduped)} frames in parallel...", 41)
        ocr_results = ocr_frames_parallel(deduped)
        ocr_hits    = sum(1 for _, wc in ocr_results if wc >= OCR_MIN_WORDS)
        p(f"OCR done: {ocr_hits}/{len(deduped)} frames have significant text", 44)

        # ── Parallel Vision ───────────────────────────────────────────────────
        p(f"Reading {len(deduped)} frames in {vision_mode} mode...", 45)
        video_context = f"Video: {filename}"
        if focus_prompt:
            video_context += f" | Focus: {focus_prompt}"
        descriptions  = vision_frames_parallel(
            deduped, ocr_results, video_context,
            progress_cb=lambda msg, pct: p(msg, pct),
            api_key=api_key,
            vision_mode=vision_mode,
            focus_prompt=focus_prompt,
            describe=describe
        )
        result.vision_calls = sum(1 for d in descriptions if d and not d.startswith("[Vision failed"))
        p(f"Vision done: {result.vision_calls} frames analysed", 68)

        # ── Build report ──────────────────────────────────────────────────────
        p("Assembling Markdown report...", 90)
        image_refs = None
        if asset_dir:                      # keep the pictures; work_dir is deleted below
            os.makedirs(asset_dir, exist_ok=True)
            image_refs = []
            for ts, fpath, _ in deduped:
                name = f"frame_{int(ts * 100):010d}.jpg"
                shutil.copy2(fpath, os.path.join(asset_dir, name))
                image_refs.append(f"{asset_ref}/{name}")
        result.markdown = build_markdown_report(
            result, filename,
            frame_data=deduped,
            descriptions=descriptions,
            ocr_results=ocr_results,
            focus_prompt=focus_prompt,
            image_refs=image_refs
        )
        result.success = True
        p("Done!", 100)

    except Exception as e:
        import traceback
        result.error = f"Analysis failed: {e}\n{traceback.format_exc()}"

    finally:
        try:
            shutil.rmtree(work_dir, ignore_errors=True)
        except Exception:
            pass

    return result
