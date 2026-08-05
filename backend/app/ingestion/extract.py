"""Extracción de texto desde PDF/PPTX para el RAG de material propio (SPEC 11.3)."""
import logging

logger = logging.getLogger(__name__)

CHUNK_SIZE = 500


def _chunk_text(text: str, size: int = CHUNK_SIZE) -> list[str]:
    """Divide el texto en chunks por párrafos u oraciones, de ~size caracteres."""
    text = text.strip()
    if not text:
        return []
    paragraphs = [p.strip() for p in text.split("\n") if p.strip()]
    chunks: list[str] = []
    current = ""
    for para in paragraphs:
        if len(current) + len(para) + 1 > size and current:
            chunks.append(current.strip())
            current = para
        else:
            current = f"{current}\n{para}".strip()
    if current:
        chunks.append(current.strip())
    # Si un chunk quedó muy grande, partirlo por oraciones.
    final: list[str] = []
    for chunk in chunks:
        if len(chunk) <= size:
            final.append(chunk)
            continue
        sentences = chunk.replace(". ", ".\n").split("\n")
        buf = ""
        for sent in sentences:
            if len(buf) + len(sent) + 1 > size and buf:
                final.append(buf.strip())
                buf = sent
            else:
                buf = f"{buf} {sent}".strip()
        if buf:
            final.append(buf.strip())
    # División dura por tamaño si aún quedan chunks demasiado grandes
    # (p.ej. una frase muy larga sin puntuación).
    hard_split: list[str] = []
    for c in final:
        if len(c) <= size:
            hard_split.append(c)
            continue
        for i in range(0, len(c), size):
            hard_split.append(c[i : i + size])
    return [c for c in hard_split if c]


def extract_text(filename: str, data: bytes) -> tuple[str, list[str]]:
    """Extrae el texto y los chunks de un archivo PDF o PPTX.

    Devuelve (texto_completo, chunks). Levanta ValueError si el formato no se
    soporta o el contenido está vacío.
    """
    name_lower = filename.lower()
    if name_lower.endswith(".pdf"):
        text = _extract_pdf(data)
    elif name_lower.endswith(".pptx"):
        text = _extract_pptx(data)
    else:
        raise ValueError("Formato no soportado (solo .pdf o .pptx)")

    if not text.strip():
        raise ValueError("No se pudo extraer texto del archivo")

    return text, _chunk_text(text)


def _extract_pdf(data: bytes) -> str:
    from pypdf import PdfReader

    import io

    reader = PdfReader(io.BytesIO(data))
    pages = []
    for page in reader.pages:
        pages.append(page.extract_text() or "")
    return "\n".join(pages)


def _extract_pptx(data: bytes) -> str:
    from pptx import Presentation

    import io

    prs = Presentation(io.BytesIO(data))
    parts: list[str] = []
    for slide in prs.slides:
        for shape in slide.shapes:
            if hasattr(shape, "text") and shape.text:
                parts.append(shape.text)
    return "\n".join(parts)
