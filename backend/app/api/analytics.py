from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_dashboard_cache, require_admin
from app.core.cache import DashboardStatsCache
from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.models.user import User
from app.schemas.analytics import AnalyticsOverviewResponse
from app.services import analytics_service

router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.get("/overview", response_model=AnalyticsOverviewResponse)
def read_analytics_overview(
    _admin_user: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
    cache: Annotated[DashboardStatsCache, Depends(get_dashboard_cache)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AnalyticsOverviewResponse:
    """Return SLA compliance, agent state breakdown, RAG benchmarks, and safe config flags."""
    return analytics_service.get_analytics_overview(db, cache=cache, settings=settings)
