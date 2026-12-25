"""Frames the local model could not read well get a second reading from free cloud models.

Order: free OpenRouter list, then Gemini. Claude is left out here so this step never adds cost
on a paid Claude key. The local text is kept; the cloud reading is added under it, because a
cloud model can also misread.
"""
import re
import sys
import time
from pathlib import Path

MIN_UNCLEAR = 3          # one [unclear] is often just a timeframe the slide never shows
_failures: dict[str, int] = {}
_resting: dict[str, float] = {}


def needed(text: str) -> bool:
    return text.count("[unclear]") >= MIN_UNCLEAR


def read(image_path: str, prompt: str) -> tuple[str, str]:
    """(text, source) from the first free cloud model that answers, else ("", "")."""
    import app
    from video_analyzer import image_to_base64
    providers = []
    if app._openrouter_api_key:
        providers += [(m, lambda b, m=m: app._call_openrouter_vision(b, 0, app._openrouter_api_key, prompt=prompt, model=m))
                      for m in app._OPENROUTER_FREE_MODELS]
    if app._gemini_api_key:
        providers.append(("gemini", lambda b: app._call_gemini_vision(b, 0, app._gemini_api_key, prompt=prompt)))
    img = image_to_base64(image_path)
    for name, call in providers:
        if time.time() < _resting.get(name, 0):
            continue
        try:
            out = call(img)
        except Exception:
            out = ""
        if out:
            _failures[name] = 0
            return out.strip(), name
        _failures[name] = _failures.get(name, 0) + 1
        if _failures[name] >= 3:                 # rate limited or down: skip it for 10 minutes
            _resting[name], _failures[name] = time.time() + 600, 0
    return "", ""


def block(image_path: str, prompt: str) -> str:
    out, source = read(image_path, prompt)
    return f"\n\n**Second reading ({source}, not verified):**\n\n{out}" if out else ""


PROMPT = ("Transcribe the slide or chart: title, bullets, tables, every label and number, exactly. "
          "Write [unclear] for anything you cannot read. No guessing.")


def backfill(md_path: Path) -> tuple[int, int]:
    """Add second readings to a finished video file. Safe to run again."""
    head, sep, tail = md_path.read_text(encoding="utf-8").partition("## Full Transcript")
    parts = re.split(r"(?m)^(?=### )", head)
    wanted = done = 0
    for i, part in enumerate(parts):
        image = re.search(r"!\[Frame[^\]]*\]\(<(.+?)>\)", part)
        mark = re.search(r"_\(read by [^)]*\)_", part)
        if not image or not mark or "**Second reading" in part or not needed(part):
            continue
        wanted += 1
        extra = block(str(md_path.parent / image.group(1)), PROMPT)
        if extra:
            done += 1
            parts[i] = part[:mark.end()] + extra + part[mark.end():]
            md_path.write_text("".join(parts) + sep + tail, encoding="utf-8")
    return wanted, done


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    for md in sorted(Path(sys.argv[1]).rglob("*.md")):
        wanted, done = backfill(md)
        print(f"{md.name}: {done} of {wanted} unclear frames got a second reading", flush=True)
