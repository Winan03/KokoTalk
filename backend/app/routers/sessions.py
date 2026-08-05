"""Router de sesiones: historial, perfil de errores y resumen."""
from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from app.deps import CurrentUser, DbSession
from app.models import ErrorEntry, Session, Turn
from app.schemas import ErrorEntryOut, SessionOut, SessionSummary, TurnOut

router = APIRouter(tags=["sessions"])


@router.get("/users/me/sessions", response_model=list[SessionOut])
def my_sessions(user: CurrentUser, db: DbSession):
    stmt = (
        select(Session)
        .where(Session.user_id == user.id)
        .order_by(Session.started_at.desc())
    )
    return db.execute(stmt).scalars().all()


@router.get("/users/me/errors", response_model=list[ErrorEntryOut])
def my_errors(user: CurrentUser, db: DbSession):
    stmt = (
        select(ErrorEntry)
        .where(ErrorEntry.user_id == user.id)
        .order_by(ErrorEntry.frequency_count.desc())
    )
    return db.execute(stmt).scalars().all()


@router.get("/sessions/{session_id}/summary", response_model=SessionSummary)
def session_summary(session_id: str, user: CurrentUser, db: DbSession):
    session = db.get(Session, session_id)
    if session is None or session.user_id != user.id:
        raise HTTPException(status_code=404, detail="Sesión no encontrada")
    turns = db.execute(
        select(Turn).where(Turn.session_id == session.id).order_by(Turn.timestamp)
    ).scalars().all()
    errors = db.execute(
        select(ErrorEntry).where(ErrorEntry.session_id == session.id)
    ).scalars().all()
    return SessionSummary(
        transcript=[TurnOut.model_validate(t) for t in turns],
        errors_detected=[ErrorEntryOut.model_validate(e) for e in errors],
        wpm_avg=session.wpm_avg,
    )
