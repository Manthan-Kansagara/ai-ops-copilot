from pydantic import BaseModel


class PaginatedResponse[T](BaseModel):
    """Standard paginated list wrapper for API list endpoints."""

    items: list[T]
    total: int
    limit: int
    offset: int
