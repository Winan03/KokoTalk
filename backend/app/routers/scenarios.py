"""Router de escenarios: GET /scenarios."""
from fastapi import APIRouter
from sqlalchemy import select

from app.deps import DbSession
from app.models import Scenario
from app.schemas import ScenarioOut

router = APIRouter(prefix="/scenarios", tags=["scenarios"])


@router.get("", response_model=list[ScenarioOut])
def list_scenarios(db: DbSession):
    return db.execute(select(Scenario).order_by(Scenario.title)).scalars().all()
