"""Schemas Pydantic para la API (contratos de SPEC sección 5)."""
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr

from app.models.enums import CEFRLevel, ErrorCategory, FileType, Speaker


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    token: str


class RegisterResponse(TokenResponse):
    user_id: str


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str
    cefr_level: CEFRLevel | None


class ScenarioOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    cefr_target: CEFRLevel


class TurnOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    speaker: Speaker
    text: str
    audio_duration_ms: int
    timestamp: datetime


class ErrorEntryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    category: ErrorCategory
    description: str
    example_quote: str
    correction: str
    frequency_count: int


class SessionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    scenario_id: str
    started_at: datetime
    ended_at: datetime | None
    wpm_avg: float | None
    filler_word_count: int | None


class SessionSummary(BaseModel):
    transcript: list[TurnOut]
    errors_detected: list[ErrorEntryOut]
    wpm_avg: float | None


class MaterialOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    filename: str
    file_type: FileType
    created_at: datetime


class MaterialUploadResponse(BaseModel):
    id: str
    filename: str
    chunks: int
