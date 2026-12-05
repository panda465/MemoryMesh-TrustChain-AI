import requests

OLLAMA_URL = "http://localhost:11434"

def available():
    try:
        return requests.get(f"{OLLAMA_URL}/api/tags", timeout=3).ok
    except requests.RequestException:
        return False

def generate(prompt, model="qwen2.5:3b", format_json=False):
    payload = {"model": model, "prompt": prompt, "stream": False}
    if format_json:
        payload["format"] = "json"
    r = requests.post(f"{OLLAMA_URL}/api/generate", json=payload, timeout=180)
    r.raise_for_status()
    return r.json().get("response", "").strip()
