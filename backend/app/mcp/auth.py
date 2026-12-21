"""Bearer-token authentication for the mounted MCP server."""

import uuid
from collections.abc import Callable

from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.config import Settings
from app.core.errors import AppError, error_payload
from app.core.security import decode_access_token
from app.services.auth_service import get_user_by_id
from app.services.ticket_service import is_ops_staff


class McpAuthMiddleware:
    """Admit only active reviewers and admins; MCP tools can read every ticket."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        settings: Settings,
        session_factory: Callable[[], Session],
    ) -> None:
        self._app = app
        self._settings = settings
        self._session_factory = session_factory

    def _authenticate(self, authorization: str) -> uuid.UUID:
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() != "bearer" or not token.strip():
            raise AppError(
                status_code=401,
                code="NOT_AUTHENTICATED",
                message="Authentication credentials were not provided.",
            )
        invalid = AppError(
            status_code=401,
            code="INVALID_TOKEN",
            message="Invalid or expired access token.",
        )
        payload = decode_access_token(token.strip(), self._settings)
        try:
            user_id = uuid.UUID(str(payload.get("sub")))
        except ValueError as exc:
            raise invalid from exc

        with self._session_factory() as db:
            user = get_user_by_id(db, user_id)
            if user is None:
                raise invalid
            if not user.is_active or not is_ops_staff(user):
                raise AppError(
                    status_code=403,
                    code="FORBIDDEN",
                    message="Reviewer privileges are required.",
                )
            return user.id

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return

        authorization = Headers(scope=scope).get("authorization", "")
        try:
            user_id = await run_in_threadpool(self._authenticate, authorization)
        except AppError as exc:
            response = JSONResponse(
                error_payload(exc.code, exc.message), status_code=exc.status_code
            )
            await response(scope, receive, send)
            return

        scope.setdefault("state", {})["mcp_user_id"] = user_id
        await self._app(scope, receive, send)
