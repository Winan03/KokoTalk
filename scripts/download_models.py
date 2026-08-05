"""Descarga los modelos locales requeridos por el pipeline (Fase 1)."""
from pathlib import Path

import requests

MODELS_DIR = Path(__file__).resolve().parent.parent / "backend" / "models"

FILES = {
    "ggml-small.bin": "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-small.bin",
    "kokoro-v1.0.onnx": "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.onnx",
    "voices-v1.0.bin": "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin",
}


def download(name: str, url: str) -> None:
    dest = MODELS_DIR / name
    if dest.exists() and dest.stat().st_size > 0:
        print(f"[skip] {name} ya existe ({dest.stat().st_size / 1e6:.1f} MB)")
        return
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    print(f"[download] {name} <- {url}")
    with requests.get(url, stream=True, timeout=120) as r:
        r.raise_for_status()
        total = int(r.headers.get("content-length", 0))
        done = 0
        with open(dest, "wb") as f:
            for chunk in r.iter_content(chunk_size=1 << 20):
                f.write(chunk)
                done += len(chunk)
                if total:
                    print(f"  {name}: {done / 1e6:.1f}/{total / 1e6:.1f} MB", end="\r")
    print(f"\n[done] {name} -> {dest}")


if __name__ == "__main__":
    for name, url in FILES.items():
        download(name, url)
