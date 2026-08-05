"""Router de material propio (PDF/PPTX) para el RAG (SPEC sección 11.3)."""
import hashlib

from fastapi import APIRouter, File, HTTPException, UploadFile, status
from sqlalchemy import select

from app.deps import CurrentUser, DbSession
from app.ingestion.extract import extract_text
from app.models import FileType, Material
from app.rag import chroma
from app.schemas import MaterialOut, MaterialUploadResponse

router = APIRouter(prefix="/users/me/materials", tags=["materials"])

_MAX_UPLOAD_BYTES = 20 * 1024 * 1024  # 20 MB


def _detect_file_type(filename: str) -> FileType:
    lower = filename.lower()
    if lower.endswith(".pdf"):
        return FileType.pdf
    if lower.endswith(".pptx"):
        return FileType.pptx
    raise HTTPException(
        status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
        detail="Formato no soportado (solo .pdf o .pptx)",
    )


@router.post("", response_model=MaterialUploadResponse, status_code=status.HTTP_201_CREATED)
async def upload_material(
    user: CurrentUser,
    db: DbSession,
    file: UploadFile = File(...),
):
    data = await file.read()
    if len(data) > _MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Archivo demasiado grande (máx 20 MB)",
        )

    file_type = _detect_file_type(file.filename or "")
    content_hash = hashlib.sha256(data).hexdigest()

    existing = db.execute(
        select(Material).where(
            Material.user_id == user.id, Material.content_hash == content_hash
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ya subiste este archivo anteriormente",
        )

    try:
        full_text, chunks = extract_text(file.filename or "", data)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        )

    material = Material(
        user_id=user.id,
        filename=file.filename or "material",
        file_type=file_type,
        content_hash=content_hash,
    )
    db.add(material)
    db.commit()
    db.refresh(material)

    chroma.upsert_material_chunks(material.id, user.id, chunks)
    return MaterialUploadResponse(id=material.id, filename=material.filename, chunks=len(chunks))


@router.get("", response_model=list[MaterialOut])
def list_materials(user: CurrentUser, db: DbSession):
    stmt = (
        select(Material)
        .where(Material.user_id == user.id)
        .order_by(Material.created_at.desc())
    )
    return db.execute(stmt).scalars().all()


@router.delete("/{material_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_material(material_id: str, user: CurrentUser, db: DbSession):
    material = db.get(Material, material_id)
    if material is None or material.user_id != user.id:
        raise HTTPException(status_code=404, detail="Material no encontrado")
    db.delete(material)
    db.commit()
    chroma.delete_material(material_id)
    return None
