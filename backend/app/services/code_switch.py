"""Detección ligera de code-switching: ¿el turno del usuario es (mayormente) español?

El STT transcribe español de forma fonética como "inglés" (ej. "yo quiero
practicar" -> "yo Quiro Pacticar"), así que el LLM no puede detectarlo. Esta
heurística marca el texto como español si contiene suficientes tokens/palabras
comunes del español, y el backend lo comunica al system_prompt (SPEC 11.2).
"""
import re

# Palabras españolas muy frecuentes (funcionan aunque la transcripción sea fonética).
_SPANISH_WORDS = {
    "yo", "quiero", "quieres", "quier", "practicar", "practic", "practico",
    "comprendo", "comprender", "entiendo", "entender", "no", "sí", "si",
    "por", "favor", "gracias", "hola", "ola", "alo", "aller", "alli",
    "gusto", "gustos", "me", "te", "mi", "con", "para", "una", "un",
    "el", "la", "los", "las", "es", "estoy", "puedes", "puedo", "decir",
    "dime", "hablar", "ingles", "inglés", "español", "espanol",
    "entrevista", "trabajo", "restaurante", "comida", "imagen",
    "describir", "cual", "cuál", "como", "cómo", "así", "aqui", "aquí",
    "tengo", "tienes", "necesito", "saber", "aprender",
    "dilo", "dila", "dime", "digo", "dices", "repite", "repita", "repetir",
    "intenta", "inténtalo", "intenta", "prueba", "vamos", "veamos", "empecemos",
}

_TOKEN_RE = re.compile(r"[a-záéíóúñü]+", re.IGNORECASE)


def looks_spanish(text: str, threshold: float = 0.35) -> bool:
    """Devuelve True si una fracción ≥ threshold de los tokens parece español.

    Da peso extra al INICIO de la frase: en code-switching el comando suele ir
    primero ("Dilo en inglés...", "Por favor repite...") y define cómo debe
    sonar la frase completa en el TTS.
    """
    if not text.strip():
        return False
    tokens = [t.lower() for t in _TOKEN_RE.findall(text)]
    if not tokens:
        return False

    spanish = sum(1 for t in tokens if t in _SPANISH_WORDS)
    ratio = spanish / len(tokens)

    # Las primeras 2 palabras pesan el doble (indican el idioma del enunciado).
    head = tokens[:2]
    head_es = sum(1 for t in head if t in _SPANISH_WORDS)
    if head and head_es / len(head) >= 0.5:
        return True

    return ratio >= threshold
