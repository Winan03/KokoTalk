"""Evalúa modelos de Ollama Cloud para el rol de tutor de inglés.

Prueba cada modelo con 3 tareas reales y mide latencia.
La API key se lee de la variable de entorno OLLAMA_API_KEY (o del .env),
NUNCA se escribe en el código.

Uso:  OLLAMA_API_KEY=<key> python tests/eval_cloud_models.py
"""
import json
import os
import time
import urllib.request

from dotenv import load_dotenv

load_dotenv()  # backend/.env si se ejecuta desde backend/
KEY = os.getenv("OLLAMA_API_KEY", "")
if not KEY:
    raise SystemExit("Falta OLLAMA_API_KEY en el entorno o en backend/.env")
URL = "https://ollama.com/api/chat"

MODELS = [
    "gpt-oss:20b",
    "deepseek-v4-flash",
    "gemma4:31b",
    "nemotron-3-nano:30b",
    "qwen3.5:397b",
    "minimax-m3",
]

TASKS = {
    "tutor_rol": [
        {"role": "system", "content": "You are an English tutor roleplaying as a hiring manager in a job interview. Ask one question, keep it short (2-3 sentences)."},
        {"role": "user", "content": "Hello, my name is Juan and I am looking for a job."},
    ],
    "code_switch": [
        {"role": "system", "content": "You are a friendly English tutor. If the student answers in Spanish, gently rephrase in English and suggest the phrase. Do not scold."},
        {"role": "user", "content": "Yo quiero work en una empresa grande porque me gusta el dinero."},
    ],
    "detectar_error": [
        {"role": "user", "content": "Analyze this English: 'I live in this city since 2019 and yesterday I go to the store.' Return JSON array with category, description, example_quote, correction. Only grammar/vocabulary errors."},
    ],
}


def call(model, messages, timeout=120):
    body = json.dumps({"model": model, "messages": messages, "stream": False, "options": {"num_predict": 200}}).encode()
    req = urllib.request.Request(URL, data=body, method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("Authorization", f"Bearer {KEY}")
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode())
        dt = time.time() - t0
        content = data.get("message", {}).get("content", "")
        thinking = data.get("message", {}).get("thinking", "")
        return dt, content, thinking
    except Exception as e:
        return time.time() - t0, f"ERROR: {e}", ""


def main():
    for model in MODELS:
        print(f"\n{'='*60}\nMODELO: {model}\n{'='*60}")
        for task_name, messages in TASKS.items():
            dt, content, thinking = call(model, messages)
            snippet = content[:160].replace("\n", " ")
            if thinking:
                snippet += f"   [thinking:{len(thinking)} chars]"
            print(f"  [{task_name}] {dt:.1f}s -> {snippet}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
