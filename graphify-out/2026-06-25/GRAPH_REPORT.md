# Graph Report - C:\Users\mohit\tools\markitdown-dashboard  (2026-06-25)

## Corpus Check
- cluster-only mode — file stats not available

## Summary
- 113 nodes · 175 edges · 22 communities (15 shown, 7 thin omitted)
- Extraction: 100% EXTRACTED · 0% INFERRED · 0% AMBIGUOUS
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `64501b69`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- [[_COMMUNITY_Community 0|Community 0]]
- [[_COMMUNITY_Community 1|Community 1]]
- [[_COMMUNITY_Community 2|Community 2]]
- [[_COMMUNITY_Community 3|Community 3]]
- [[_COMMUNITY_Community 4|Community 4]]
- [[_COMMUNITY_Community 5|Community 5]]
- [[_COMMUNITY_Community 6|Community 6]]
- [[_COMMUNITY_Community 7|Community 7]]
- [[_COMMUNITY_Community 8|Community 8]]
- [[_COMMUNITY_Community 9|Community 9]]
- [[_COMMUNITY_Community 10|Community 10]]
- [[_COMMUNITY_Community 11|Community 11]]
- [[_COMMUNITY_Community 12|Community 12]]
- [[_COMMUNITY_Community 13|Community 13]]
- [[_COMMUNITY_Community 14|Community 14]]
- [[_COMMUNITY_Community 15|Community 15]]
- [[_COMMUNITY_Community 16|Community 16]]
- [[_COMMUNITY_Community 17|Community 17]]
- [[_COMMUNITY_Community 18|Community 18]]
- [[_COMMUNITY_Community 19|Community 19]]
- [[_COMMUNITY_Community 20|Community 20]]
- [[_COMMUNITY_Community 21|Community 21]]

## God Nodes (most connected - your core abstractions)
1. `analyze_video()` - 16 edges
2. `convert_pdf_3tier()` - 14 edges
3. `status()` - 7 edges
4. `convert()` - 7 edges
5. `transcribe_and_get_segments()` - 7 edges
6. `_vision_describe_page()` - 6 edges
7. `convert_document()` - 5 edges
8. `_convert_with_markitdown()` - 5 edges
9. `_finish_job()` - 5 edges
10. `_run_video_audio_job()` - 5 edges

## Surprising Connections (you probably didn't know these)
- `transcribe_and_get_segments()` --calls--> `Faster Whisper`  [EXTRACTED]
  video_analyzer.py → requirements.txt
- `extract_keyframes_fast()` --calls--> `FFmpeg`  [EXTRACTED]
  video_analyzer.py → DOCS.md
- `vision_frames_parallel()` --calls--> `Claude Vision API`  [EXTRACTED]
  video_analyzer.py → DOCS.md
- `/api/analyze-video` --calls--> `analyze_video()`  [EXTRACTED]
  app.py → video_analyzer.py
- `Frontend UI` --calls--> `/api/analyze-video`  [EXTRACTED]
  index.html → app.py

## Import Cycles
- None detected.

## Hyperedges (group relationships)
- **Deep Video Analysis Pipeline** — video_analyzer_transcribe_and_get_segments, video_analyzer_extract_keyframes_fast, video_analyzer_ocr_frames_parallel, video_analyzer_vision_frames_parallel [EXTRACTED 1.00]
- **SSE Async Job System** — app_api_convert, app_api_analyze_video, app_api_youtube, index_html [INFERRED 0.90]

## Communities (22 total, 7 thin omitted)

### Community 0 - "Community 0"
Cohesion: 0.12
Nodes (17): convert_pdf_3tier(), convert_with_opendataloader(), convert_with_pymupdf4llm(), _get_pdf_page_count(), _is_page_empty(), _marker_ocr_pages(), True if a section has no meaningful body content.     Catches: blank, image-only, Split PDF markdown output into per-page sections using PyMuPDF.     Uses actual (+9 more)

### Community 1 - "Community 1"
Cohesion: 0.28
Nodes (4): convert_stream(), MarkItDown Dashboard - Local Flask Backend Run: python app.py  ->  open http://l, stream_analysis(), _stream_job()

### Community 2 - "Community 2"
Cohesion: 0.28
Nodes (7): deduplicate_frames(), FrameResult, image_to_base64(), video_analyzer.py — Fast Deep Video Analysis Engine v2  Speed improvements:   1., Ultra-fast similarity using tiny 80x45 thumbnail pixel diff., _similarity_fast(), _vision_one()

### Community 3 - "Community 3"
Cohesion: 0.25
Nodes (8): _call_claude_vision(), _call_gemini_vision(), _needs_claude_review(), Quality gate: decides if Gemini output needs Claude review.     Returns True if, Call Gemini Flash — cheap primary extraction., Claude vision — quality reviewer.     With gemini_draft: uses Haiku (correction, Cascade vision: Gemini first → quality check → Claude review if needed.     Retu, _vision_describe_page()

### Community 4 - "Community 4"
Cohesion: 0.32
Nodes (8): convert(), convert_document(), _convert_with_markitdown(), make_markitdown(), _pdf_is_image_heavy(), Documents/images: converted synchronously (fast).     Audio/video: converted in, Heuristic: if markitdown extracts very little text from a PDF     relative to it, Smart conversion router:     auto / 3tier-pymupdf   → pymupdf4llm → Gemini → Cla

### Community 5 - "Community 5"
Cohesion: 0.32
Nodes (8): analyze_video(), build_markdown_report(), fmt_ts(), get_video_duration(), ocr_frames_parallel(), Run OCR on all frames in parallel. Returns list of (text, word_count)., Fast parallel pipeline:     - Whisper transcription + frame extraction run concu, VideoAnalysisResult

### Community 6 - "Community 6"
Cohesion: 0.29
Nodes (7): /api/analyze-video, /api/convert, /api/settings, /api/youtube, Frontend UI, MarkItDown Library, yt-dlp

### Community 7 - "Community 7"
Cohesion: 0.38
Nodes (7): check_whisper(), _finish_job(), _run_audio_job(), _run_deep_analysis_job(), _run_video_audio_job(), _run_youtube_job(), transcribe_audio_file()

### Community 8 - "Community 8"
Cohesion: 0.29
Nodes (7): Faster Whisper, _choose_whisper_model(), _detect_gpu(), Returns (has_gpu, device_string) for faster-whisper., Auto-select Whisper model:     - GPU available → large-v3 (best quality)     - C, Extract audio + transcribe. Returns (segments, language, duration).     Runs in, transcribe_and_get_segments()

### Community 9 - "Community 9"
Cohesion: 0.40
Nodes (5): check_docling(), check_marker(), check_markitdown(), check_ocr(), status()

### Community 10 - "Community 10"
Cohesion: 0.50
Nodes (4): analyze_video_route(), _make_job(), _save_upload(), youtube_analyze()

### Community 11 - "Community 11"
Cohesion: 0.50
Nodes (4): check_ffmpeg(), _check_ytdlp(), check_ytdlp_route(), _warm_dep_cache()

### Community 12 - "Community 12"
Cohesion: 0.50
Nodes (4): get_srt_frame_timestamps(), get_transcript_window(), Pick frame timestamps at sentence boundaries from Whisper segments.     Only sel, TranscriptSegment

### Community 13 - "Community 13"
Cohesion: 0.67
Nodes (3): Claude Vision API, Run Claude Vision on all frames in parallel using ThreadPoolExecutor.     Return, vision_frames_parallel()

### Community 14 - "Community 14"
Cohesion: 0.67
Nodes (3): FFmpeg, extract_keyframes_fast(), Fast single-pass frame extraction combining:     1. SRT-guided timestamps (sente

## Knowledge Gaps
- **13 isolated node(s):** `FrameResult`, `Technical Documentation`, `MarkItDown Dashboard README`, `Dependencies`, `Flask Backend` (+8 more)
  These have ≤1 connection - possible missing edges or undocumented components.
- **7 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `analyze_video()` connect `Community 5` to `Community 1`, `Community 2`, `Community 6`, `Community 7`, `Community 8`, `Community 12`, `Community 13`, `Community 14`?**
  _High betweenness centrality (0.478) - this node is a cross-community bridge._
- **Why does `/api/analyze-video` connect `Community 6` to `Community 5`?**
  _High betweenness centrality (0.097) - this node is a cross-community bridge._
- **What connects `MarkItDown Dashboard - Local Flask Backend Run: python app.py  ->  open http://l`, `Load API keys from .env file and environment variables.`, `Heuristic: if markitdown extracts very little text from a PDF     relative to it` to the rest of the system?**
  _42 weakly-connected nodes found - possible documentation gaps or missing edges._
- **Should `Community 0` be split into smaller, more focused modules?**
  _Cohesion score 0.11764705882352941 - nodes in this community are weakly interconnected._