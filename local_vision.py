"""Chart reading on this machine, through Ollama. First tier of the vision cascade."""
import json
import os
import threading
import urllib.request

MODEL = os.environ.get("LOCAL_VISION_MODEL", "muse-glimmer-1.5")
URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
_one_at_a_time = threading.Lock()      # one GPU: queued calls must not eat the timeout


def available() -> bool:
    try:
        with urllib.request.urlopen(f"{URL}/api/tags", timeout=2) as resp:
            return any(m["name"].split(":")[0] == MODEL.split(":")[0]
                       for m in json.load(resp)["models"])
    except Exception:
        return False


def describe(img_b64: str, prompt: str) -> str:
    body = {"model": MODEL, "prompt": prompt, "images": [img_b64], "stream": False,
            "think": False, "keep_alive": "5m",
            "options": {"num_ctx": 8192, "num_predict": 1800, "temperature": 0.1}}
    request = urllib.request.Request(f"{URL}/api/generate", json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
    with _one_at_a_time:
        import gpu_whisper
        gpu_whisper.release()          # both models do not fit the card together
        with urllib.request.urlopen(request, timeout=600) as resp:
            return json.load(resp).get("response", "").strip()
