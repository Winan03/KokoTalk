"""Conexión SQLite + SQLAlchemy 2.0 (Fase 2)."""
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import settings

# sqlite:///./data/app.db -> ruta relativa a backend/
_db_url = settings.DATABASE_URL
if _db_url.startswith("sqlite:///"):
    db_path = _db_url.replace("sqlite:///", "", 1)
    if db_path.startswith("./"):
        db_path = db_path[2:]
        base = Path(__file__).resolve().parent.parent  # /backend
        db_path = (base / db_path).resolve()
    _db_url = f"sqlite:///{db_path}"

engine = create_engine(
    _db_url,
    connect_args={"check_same_thread": False},
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


def get_db():
    """Dependencia FastAPI que provee una sesión de BD por request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    """Crea las tablas y siembra los escenarios base."""
    # Importar modelos registra sus tablas en Base.metadata (noqa: F401).
    from app import models  # noqa: F401
    from app.seed import seed_scenarios

    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        seed_scenarios(db)
