from typing import Any

from redis import Redis
from redis.exceptions import RedisError

from app.core.config import Settings
from app.core.logging import get_logger
from app.schemas.ticket import TicketDashboardStatsResponse

logger = get_logger("app.dashboard_cache")
DASHBOARD_STATS_CACHE_KEY = "copilot:dashboard:stats"


class DashboardStatsCache:
    """Short-TTL Redis cache for aggregate ticket stats with safe Postgres fallback."""

    def __init__(self, *, redis_client: Any | None = None, ttl_seconds: int = 30) -> None:
        self._redis = redis_client
        self._ttl_seconds = max(ttl_seconds, 1)

    @classmethod
    def from_settings(cls, settings: Settings) -> "DashboardStatsCache":
        if not settings.redis_url.strip() or settings.dashboard_cache_ttl_seconds <= 0:
            return cls(redis_client=None, ttl_seconds=settings.dashboard_cache_ttl_seconds)
        client = Redis.from_url(settings.redis_url.strip(), decode_responses=True)
        return cls(redis_client=client, ttl_seconds=settings.dashboard_cache_ttl_seconds)

    def get(self) -> TicketDashboardStatsResponse | None:
        if self._redis is None:
            return None
        try:
            raw = self._redis.get(DASHBOARD_STATS_CACHE_KEY)
            if not isinstance(raw, str) or not raw:
                return None
            return TicketDashboardStatsResponse.model_validate_json(raw)
        except Exception as exc:
            logger.warning("dashboard_cache_get_fallback err=%s", type(exc).__name__)
            return None

    def set(self, stats: TicketDashboardStatsResponse) -> None:
        if self._redis is None:
            return
        try:
            self._redis.setex(
                DASHBOARD_STATS_CACHE_KEY,
                self._ttl_seconds,
                stats.model_dump_json(),
            )
        except (RedisError, OSError) as exc:
            logger.warning("dashboard_cache_set_skipped err=%s", type(exc).__name__)

    def invalidate(self) -> None:
        if self._redis is None:
            return
        try:
            self._redis.delete(DASHBOARD_STATS_CACHE_KEY)
        except (RedisError, OSError) as exc:
            logger.warning("dashboard_cache_invalidate_skipped err=%s", type(exc).__name__)
