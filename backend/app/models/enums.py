"""Enums del dominio según SPEC sección 4."""
import enum


class CEFRLevel(enum.Enum):
    A1 = "A1"
    A2 = "A2"
    B1 = "B1"
    B2 = "B2"
    C1 = "C1"
    C2 = "C2"


class Speaker(enum.Enum):
    user = "user"
    tutor = "tutor"


class ErrorCategory(enum.Enum):
    grammar = "grammar"
    pronunciation = "pronunciation"
    vocabulary = "vocabulary"
    fluency = "fluency"


class FileType(enum.Enum):
    pdf = "pdf"
    pptx = "pptx"
