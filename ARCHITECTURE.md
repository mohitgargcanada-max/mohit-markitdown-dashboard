# MarkItDown Dashboard Architecture

CPU-first local dashboard for converting documents, audio, video, and YouTube
sources into Markdown.

## Design Rules

- Keep all tested conversion options available.
- Do not add artificial upload or file-size limits.
- Default to CPU-friendly paths for laptop use.
- Treat GPU-heavy tooling as optional only.
- Port useful orchestration ideas from MinerU without replacing this app.

## Conversion Backends

The PDF router keeps separate options because different files perform better with
different tools:

- `auto` / `3tier-pymupdf`: PyMuPDF4LLM first, then local Tesseract OCR on any
  still-image-only pages, then Gemini/Claude vision fallback on whatever OCR
  couldn't read (2026-08-22: added the Tesseract tier — see below).
- `3tier-local-consensus`: PyMuPDF4LLM, OpenDataLoader, and MinerU local
  extraction are compared page by page; Gemini/Claude Vision is used only for
  pages still unresolved after local parsing.
- `3tier-opendataloader`: OpenDataLoader first, then image-page vision fallback.
  This path uses the installed `opendataloader_pdf` API directly.
- `3tier-mineru`: MinerU local parser first, then image-page vision fallback.
  This explicit option reports an install message when MinerU is unavailable;
  it does not silently change the original default pipeline.
- `markitdown`: direct MarkItDown conversion.
- `marker`: direct Marker OCR path.
- `vision`: direct per-page vision path.

Non-PDF documents continue through MarkItDown. Image files (`.jpg/.png/...`)
that MarkItDown can't extract text from (no LLM client wired into that call)
now fall back to local Tesseract OCR before giving up (`_ocr_image_file()`).

### Local OCR tier (Tesseract, 2026-08-22)

`convert_pdf_3tier()` previously went straight from Tier 1 (CPU text
extraction) to Tier 3 (paid Gemini/Claude vision) — with no API key set,
image-only pages were left as blank placeholders, and standalone scanned
images produced nothing at all. `check_ocr()` already detected that
`pytesseract` + the Tesseract binary are installed, but nothing in the main
conversion path actually called it (it was only wired into the separate
video-frame-OCR pipeline in `video_analyzer.py`).

Added a Tier 2 between them: `_ocr_pdf_page()` renders each still-empty page
at 2x zoom and runs local Tesseract OCR (free, no API key, no network) before
any page is handed to the paid vision cascade — cutting API spend on pages
that are just clean scanned/printed text, and giving keyless users real
extracted text instead of empty placeholders. Falls back cleanly (skips the
tier, logs it) if Tesseract isn't installed. Same idea applied to standalone
image uploads via `_ocr_image_file()`.

## MinerU-Inspired Hardening

MinerU has strong production orchestration patterns. The parts worth carrying
into this app are:

- explicit backend routing instead of hidden fallthroughs;
- unique task names and job IDs;
- per-task temporary workspace cleanup;
- clear task status and progress streaming;
- optional process timeouts through configuration, not hard file limits;
- safe output rendering in the browser preview.

Implemented here:

- Browser preview escapes converted Markdown before rendering HTML.
- Preview links allow only `http`, `https`, `mailto`, and relative URLs.
- Job IDs use random tokens instead of timestamps.
- Each upload gets a private temporary directory and cleanup removes that
  directory after the job completes.
- MinerU can be selected as an optional local PDF parser when installed in the
  app virtual environment.
- Standard file conversions, audio/video jobs, and direct PDF engines all stream
  progress through the shared job/SSE path so the UI does not leave users
  guessing during long local CPU steps.
- Multiple PDF uploads are accepted as one batch job and return one combined
  Markdown output with source-file headings.
- Non-PDF document-like files expose a Document Engine selector. Auto keeps
  MarkItDown as the preferred formatter and falls back to a stdlib text-only
  extractor for DOCX/PPTX/XLSX/text/web formats when useful.
- Job progress is replayable by event id, and the frontend stores the active
  job id locally so browser refreshes or transient SSE disconnects reconnect to
  the same running job instead of starting over.
- YouTube jobs persist metadata, events, downloaded media, and final `output.md`
  under `.markitdown_jobs/<job_id>` so the app can resume after a Flask/laptop
  restart. Successful jobs delete the downloaded media folder after Markdown is
  saved. This is stage-level resume, not a mid-Whisper or mid-Vision checkpoint.
- PDF jobs also persist their uploaded input files under `.markitdown_jobs/<job_id>`
  until success, allowing restart resume from the saved PDF upload. Current PDF
  resume is job-level, not mid-page OCR/layout checkpointing.
- On Windows, a lightweight watchdog calls `SetThreadExecutionState` while any
  job is active so lock-screen idle sleep does not suspend long CPU conversions.
  It does not override lid-close sleep, hibernate, battery saver, or device
  management policy.
- Long processing commands default to no timeout. Set
  `MARKITDOWN_PROCESS_TIMEOUT_SEC=<seconds>` only if you want an operational
  safety cutoff.

## Local Security Notes

This app is intended for trusted local use on `127.0.0.1`. API keys can be saved
to `.env` for convenience. Prefer environment variables if the app is ever used
in a shared machine or networked setting.

## Future Backlog

- `baidu/Unlimited-OCR`: promising long-horizon OCR research for scanned or
  image-heavy PDFs, but keep it out of the local laptop workflow for now. Current
  setup expects NVIDIA GPU/CUDA or an SGLang GPU server. Revisit only as an
  optional remote/GPU backend, not as a default or CPU-local parser.

## Video Analysis Notes

Video and YouTube analysis stay inside the local dashboard pipeline. Useful ideas
borrowed from focused video-analysis tools:

- YouTube jobs try source captions first and fall back to local Whisper only
  when captions are unavailable.
- YouTube has a transcript-only fast lane that skips frames, OCR, and Vision.
  It uses captions first and falls back to audio-only Whisper.
- Uploaded/pasted transcripts are formatted locally into Markdown without media
  processing.
- Audio, video, and YouTube jobs support an English output mode via Whisper
  `task="translate"` for non-English speech.
- Deep analysis accepts optional start/end seconds for focused windows.
- Frame interval, max frame budget, and frame width are user-controlled.
- Vision mode can be `smart`, `always`, or `never`.
- An optional focus question is passed into the report and Vision prompt.
- Future Chrome extension: capture the transcript visible in the browser
  (YouTube or other video pages) and send it to `/api/transcript`. This is useful
  but should remain an optional helper around the local dashboard, not a required
  dependency.
