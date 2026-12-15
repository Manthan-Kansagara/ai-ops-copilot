import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.llm.base import LLMClient
from app.llm.embeddings import Embedder
from app.models.ticket import (
    ServiceTicket,
    TicketCategory,
    TicketComment,
    TicketPriority,
)
from app.models.user import User
from app.schemas.ticket import TicketCommentCreate, TicketCreate
from app.services import qa_service, ticket_service
from app.services.sla_service import compute_due_at, compute_is_overdue
from app.tools.mock_data import MOCK_CUSTOMERS, MOCK_KB_ARTICLES, MOCK_ORDERS
from app.tools.schemas import (
    ActionToolName,
    CheckOrderStatusInput,
    CreateTicketInput,
    GetTicketContextInput,
    IssueCreditInput,
    LookupCustomerInput,
    ReadOnlyToolName,
    SearchKnowledgeBaseInput,
    SendReplyDraftInput,
    ToolCategory,
    ToolExecutionResult,
    ValidatedAction,
)


class TransientToolError(Exception):
    """Raised when a tool experiences a temporary failure eligible for retry."""


class ActionDeniedError(AppError):
    """Raised when a proposed or edited action violates the allowlist or policy limits."""

    def __init__(self, *, code: str, message: str, details: Any = None) -> None:
        super().__init__(
            status_code=422,
            code=code,
            message=message,
            details=details,
        )


@dataclass(frozen=True)
class ToolSpec:
    name: str
    category: ToolCategory
    description: str
    input_model: type[BaseModel]
    handler: Callable[[Any], dict[str, Any]]


def _lookup_customer(args: LookupCustomerInput) -> dict[str, Any]:
    customer = MOCK_CUSTOMERS.get(args.customer_id)
    if customer is None:
        return {"found": False, "customer_id": args.customer_id, "mock": True}
    return {"found": True, **customer}


def _check_order_status(args: CheckOrderStatusInput) -> dict[str, Any]:
    order = MOCK_ORDERS.get(args.order_id)
    if order is None:
        return {"found": False, "order_id": args.order_id, "mock": True}
    return {"found": True, **order}


def _search_mock_kb(query: str) -> dict[str, Any]:
    terms = [term.lower() for term in query.split() if len(term) >= 2]
    matches: list[dict[str, Any]] = []
    for article in MOCK_KB_ARTICLES:
        haystack = " ".join(
            [article["title"], article["summary"], " ".join(article["tags"])]
        ).lower()
        score = sum(1 for term in terms if term in haystack)
        if score > 0:
            matches.append(
                {
                    "article_id": article["article_id"],
                    "title": article["title"],
                    "summary": article["summary"],
                    "score": score,
                }
            )
    matches.sort(key=lambda item: int(item["score"]), reverse=True)
    return {"query": query, "matches": matches[:3], "source": "mock_kb", "mock": True}


class ToolRegistry:
    """Allowlisted registry separating read-only context tools from approval-gated actions."""

    def __init__(
        self,
        *,
        max_credit_amount: float = 500.0,
        credit_admin_threshold: float = 100.0,
        db: Session | None = None,
        actor: User | None = None,
        embedder: Embedder | None = None,
        llm_client: LLMClient | None = None,
        settings: Settings | None = None,
    ) -> None:
        self._max_credit_amount = max_credit_amount
        self._credit_admin_threshold = credit_admin_threshold
        self._db = db
        self._actor = actor
        self._embedder = embedder
        self._llm_client = llm_client
        self._settings = settings or get_settings()
        self._tools: dict[str, ToolSpec] = {
            ReadOnlyToolName.LOOKUP_CUSTOMER.value: ToolSpec(
                name=ReadOnlyToolName.LOOKUP_CUSTOMER.value,
                category=ToolCategory.READ_ONLY,
                description="Fetch simulated customer tier and status by customer_id.",
                input_model=LookupCustomerInput,
                handler=_lookup_customer,
            ),
            ReadOnlyToolName.SEARCH_KNOWLEDGE_BASE.value: ToolSpec(
                name=ReadOnlyToolName.SEARCH_KNOWLEDGE_BASE.value,
                category=ToolCategory.READ_ONLY,
                description="Search shared RAG Knowledge Base articles for runbooks and policies.",
                input_model=SearchKnowledgeBaseInput,
                handler=self._search_knowledge_base,
            ),
            ReadOnlyToolName.CHECK_ORDER_STATUS.value: ToolSpec(
                name=ReadOnlyToolName.CHECK_ORDER_STATUS.value,
                category=ToolCategory.READ_ONLY,
                description="Inspect simulated order delivery and carrier details by order_id.",
                input_model=CheckOrderStatusInput,
                handler=_check_order_status,
            ),
            ReadOnlyToolName.GET_TICKET_CONTEXT.value: ToolSpec(
                name=ReadOnlyToolName.GET_TICKET_CONTEXT.value,
                category=ToolCategory.READ_ONLY,
                description="Fetch live Ticket SLA state and public comments by ticket UUID.",
                input_model=GetTicketContextInput,
                handler=self._get_ticket_context,
            ),
            ActionToolName.SEND_REPLY_DRAFT.value: ToolSpec(
                name=ActionToolName.SEND_REPLY_DRAFT.value,
                category=ToolCategory.SIDE_EFFECT,
                description="Post an approved public reply to a service ticket (or draft preview).",
                input_model=SendReplyDraftInput,
                handler=self._send_reply_draft,
            ),
            ActionToolName.CREATE_TICKET.value: ToolSpec(
                name=ActionToolName.CREATE_TICKET.value,
                category=ToolCategory.SIDE_EFFECT,
                description="Create a new tracked Service Ticket (approval gated).",
                input_model=CreateTicketInput,
                handler=self._create_ticket,
            ),
            ActionToolName.ISSUE_CREDIT.value: ToolSpec(
                name=ActionToolName.ISSUE_CREDIT.value,
                category=ToolCategory.SIDE_EFFECT,
                description="Issue a simulated customer billing credit (approval gated).",
                input_model=IssueCreditInput,
                handler=self._issue_credit,
            ),
        }

    def _search_knowledge_base(self, args: SearchKnowledgeBaseInput) -> dict[str, Any]:
        if (
            self._db is not None
            and self._actor is not None
            and self._embedder is not None
            and self._llm_client is not None
        ):
            try:
                rag_result = qa_service.search_shared_knowledge(
                    db=self._db,
                    query=args.query,
                    current_user=self._actor,
                    embedder=self._embedder,
                    llm_client=self._llm_client,
                    settings=self._settings,
                    top_k=3,
                    include_answer=True,
                )
                return {
                    "query": args.query,
                    "source": "live_shared_rag",
                    "abstained": rag_result.abstained,
                    "answer": rag_result.answer,
                    "citations": [
                        {
                            "document_title": c.document_title,
                            "snippet": c.snippet,
                            "score": c.score,
                        }
                        for c in rag_result.citations
                    ],
                    "mock": False,
                }
            except AppError:
                pass
        return _search_mock_kb(args.query)

    def _get_ticket_context(self, args: GetTicketContextInput) -> dict[str, Any]:
        if self._db is None:
            return {"found": False, "ticket_id": args.ticket_id, "mock": True}
        try:
            ticket_uuid = uuid.UUID(args.ticket_id)
        except ValueError:
            return {"found": False, "ticket_id": args.ticket_id, "reason": "invalid_uuid"}

        ticket = self._db.get(ServiceTicket, ticket_uuid)
        if ticket is None:
            return {"found": False, "ticket_id": args.ticket_id}

        public_comments = list(
            self._db.scalars(
                select(TicketComment)
                .where(
                    TicketComment.ticket_id == ticket.id,
                    TicketComment.is_internal.is_(False),
                )
                .order_by(TicketComment.created_at.asc())
                .limit(10)
            )
        )
        return {
            "found": True,
            "ticket_id": str(ticket.id),
            "title": ticket.title,
            "description": ticket.description,
            "category": ticket.category,
            "priority": ticket.priority,
            "status": ticket.status,
            "is_overdue": compute_is_overdue(ticket.priority, ticket.status, ticket.created_at),
            "due_at": compute_due_at(ticket.priority, ticket.created_at).isoformat(),
            "public_comments": [c.body for c in public_comments],
            "mock": False,
        }

    def _send_reply_draft(self, args: SendReplyDraftInput) -> dict[str, Any]:
        if self._db is not None and self._actor is not None:
            try:
                ticket_uuid = uuid.UUID(args.request_id)
            except ValueError:
                ticket_uuid = None
            if ticket_uuid is not None:
                ticket = self._db.get(ServiceTicket, ticket_uuid)
                if ticket is not None:
                    comment = ticket_service.add_comment(
                        self._db,
                        ticket_id=ticket.id,
                        payload=TicketCommentCreate(body=args.text, is_internal=False),
                        current_user=self._actor,
                    )
                    return {
                        "executed": True,
                        "action": "send_reply_draft",
                        "target": "live_service_ticket",
                        "ticket_id": str(ticket.id),
                        "comment_id": str(comment.id),
                        "mock": False,
                    }

        return {
            "executed": True,
            "action": "send_reply_draft",
            "request_id": args.request_id,
            "message_preview": args.text[:160],
            "status": "simulated_reply_logged",
            "mock": True,
        }

    def _create_ticket(self, args: CreateTicketInput) -> dict[str, Any]:
        if self._db is not None and self._actor is not None:
            created = ticket_service.create_ticket(
                self._db,
                payload=TicketCreate(
                    title=args.summary[:120],
                    description=args.summary,
                    category=TicketCategory.OTHER,
                    priority=TicketPriority(args.priority),
                ),
                current_user=self._actor,
            )
            return {
                "executed": True,
                "action": "create_ticket",
                "target": "live_service_ticket",
                "ticket_id": str(created.id),
                "priority": created.priority,
                "mock": False,
            }
        return {
            "executed": True,
            "action": "create_ticket",
            "ticket_ref": f"TKT-{args.priority.upper()}",
            "summary": args.summary,
            "priority": args.priority,
            "mock": True,
        }

    def _issue_credit(self, args: IssueCreditInput) -> dict[str, Any]:
        return {
            "executed": True,
            "action": "issue_credit",
            "customer_id": args.customer_id,
            "amount_usd": args.amount,
            "status": "simulated_credit_applied",
            "mock": True,
        }

    def execute_read_only(
        self,
        tool_name: str,
        raw_arguments: dict[str, Any],
        *,
        max_attempts: int = 2,
    ) -> ToolExecutionResult:
        """Validate and execute one allowlisted read-only tool with bounded retry."""
        spec = self._tools.get(tool_name)
        if spec is None or spec.category != ToolCategory.READ_ONLY:
            return ToolExecutionResult(
                tool_name=tool_name,
                status="denied",
                error_message=f"Tool '{tool_name}' is not an allowed read-only tool.",
                duration_ms=0,
                attempt=1,
            )

        try:
            validated_args = spec.input_model.model_validate(raw_arguments)
        except ValidationError as exc:
            return ToolExecutionResult(
                tool_name=tool_name,
                status="error",
                error_message=f"Invalid tool arguments: {exc.errors()[0].get('msg', 'invalid')}",
                duration_ms=0,
                attempt=1,
            )

        start = time.perf_counter()
        last_error = "Tool execution failed."
        for attempt in range(1, max_attempts + 1):
            try:
                output = spec.handler(validated_args)
                return ToolExecutionResult(
                    tool_name=tool_name,
                    status="success",
                    output=output,
                    duration_ms=round((time.perf_counter() - start) * 1000),
                    attempt=attempt,
                )
            except TransientToolError as exc:
                last_error = str(exc)
                if attempt < max_attempts:
                    continue
            except Exception as exc:
                return ToolExecutionResult(
                    tool_name=tool_name,
                    status="error",
                    error_message=f"Tool failed ({type(exc).__name__}).",
                    duration_ms=round((time.perf_counter() - start) * 1000),
                    attempt=attempt,
                )

        return ToolExecutionResult(
            tool_name=tool_name,
            status="error",
            error_message=last_error,
            duration_ms=round((time.perf_counter() - start) * 1000),
            attempt=max_attempts,
        )

    def validate_action(
        self,
        action_type: str,
        raw_arguments: dict[str, Any],
    ) -> ValidatedAction:
        """Validate an approval-gated side-effect action against allowlist and policy limits."""
        spec = self._tools.get(action_type)
        if spec is None or spec.category != ToolCategory.SIDE_EFFECT:
            raise ActionDeniedError(
                code="UNSUPPORTED_ACTION",
                message=f"Action '{action_type}' is not allowed.",
            )

        try:
            validated_args = spec.input_model.model_validate(raw_arguments)
        except ValidationError as exc:
            raise ActionDeniedError(
                code="INVALID_ACTION_ARGUMENTS",
                message="Proposed or edited action arguments failed schema validation.",
                details=[
                    {
                        "loc": [str(part) for part in err.get("loc", ())],
                        "msg": str(err.get("msg", "")),
                    }
                    for err in exc.errors()
                ],
            ) from exc

        requires_admin = False
        if isinstance(validated_args, IssueCreditInput):
            if validated_args.amount > self._max_credit_amount:
                raise ActionDeniedError(
                    code="CREDIT_LIMIT_EXCEEDED",
                    message=(
                        f"Requested credit ${validated_args.amount:.2f} exceeds platform maximum "
                        f"of ${self._max_credit_amount:.2f}."
                    ),
                )
            requires_admin = validated_args.amount > self._credit_admin_threshold

        return ValidatedAction(
            action_type=ActionToolName(spec.name),
            arguments=validated_args.model_dump(mode="json"),
            requires_admin_approval=requires_admin,
        )

    def execute_approved_action(
        self,
        action_type: str,
        raw_arguments: dict[str, Any],
    ) -> ToolExecutionResult:
        """Execute an already-approved side-effect action after re-validating schema & limits."""
        validated = self.validate_action(action_type, raw_arguments)
        spec = self._tools[validated.action_type.value]
        parsed_input = spec.input_model.model_validate(validated.arguments)

        start = time.perf_counter()
        try:
            output = spec.handler(parsed_input)
            return ToolExecutionResult(
                tool_name=spec.name,
                status="success",
                output=output,
                duration_ms=round((time.perf_counter() - start) * 1000),
                attempt=1,
            )
        except Exception as exc:
            return ToolExecutionResult(
                tool_name=spec.name,
                status="error",
                error_message=f"Action execution failed ({type(exc).__name__}).",
                duration_ms=round((time.perf_counter() - start) * 1000),
                attempt=1,
            )


def build_default_registry(
    settings: Settings | None = None,
    *,
    db: Session | None = None,
    actor: User | None = None,
    embedder: Embedder | None = None,
    llm_client: LLMClient | None = None,
) -> ToolRegistry:
    """Create the default ToolRegistry using configured policy caps and live RAG/Ticket bridges."""
    cfg = settings or get_settings()
    return ToolRegistry(
        max_credit_amount=cfg.max_credit_amount,
        credit_admin_threshold=cfg.credit_approval_admin_threshold,
        db=db,
        actor=actor,
        embedder=embedder,
        llm_client=llm_client,
        settings=cfg,
    )
