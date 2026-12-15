import hashlib
import os
from collections.abc import Callable, Generator

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker

import app.models  # noqa: F401
from app.api.auth import auth_rate_limiter, refresh_rate_limiter
from app.api.conversations import ask_rate_limiter
from app.api.deps import get_embedder, get_llm_client, get_session_factory
from app.api.documents import upload_rate_limiter
from app.api.runs import run_rate_limiter
from app.api.tickets import triage_rate_limiter
from app.core.config import Settings, get_settings
from app.core.security import create_access_token, hash_password
from app.db.base import Base
from app.db.session import get_db
from app.llm.base import LLMResult, LLMUnavailableError, Message
from app.llm.embeddings import EmbedderError
from app.main import create_app
from app.models.chunk import EMBEDDING_DIMENSION
from app.models.user import User, UserRole
from app.schemas.qa import LLMAnswerPayload
from app.services.langgraph_workflow import reset_memory_checkpointer

TEST_DATABASE_URL = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://postgres:postgres@localhost:5437/ai_ops_copilot_test",
)


class FakeEmbedder:
    """Deterministic in-memory embedder used in automated tests (no network calls)."""

    def __init__(
        self,
        *,
        model_name: str = "text-embedding-3-small",
        dimension: int = EMBEDDING_DIMENSION,
        fail_with: str | None = None,
    ) -> None:
        self._model_name = model_name
        self._dimension = dimension
        self.fail_with = fail_with
        self.calls: list[list[str]] = []

    @property
    def model_name(self) -> str:
        return self._model_name

    @property
    def dimension(self) -> int:
        return self._dimension

    def embed_texts(self, texts: list[str], *, timeout_s: float = 30.0) -> list[list[float]]:
        _ = timeout_s
        self.calls.append(list(texts))
        if self.fail_with is not None:
            raise EmbedderError(self.fail_with)
        return [self._vector_for(item) for item in texts]

    def _vector_for(self, value: str) -> list[float]:
        digest = hashlib.sha256(value.encode("utf-8")).digest()
        vec = [0.0] * self._dimension
        for idx in range(8):
            vec[idx] = (digest[idx] + 1) / 256.0
        norm = sum(v * v for v in vec) ** 0.5
        return [v / norm for v in vec]


class FakeLLMClient:
    """Deterministic in-memory LLM client used in automated tests (no network calls)."""

    def __init__(
        self,
        *,
        canned_payload: BaseModel | None = None,
        responses: list[BaseModel | Exception] | None = None,
        fail_with: str | None = None,
    ) -> None:
        self.canned_payload: BaseModel = canned_payload or LLMAnswerPayload(
            answer="Employees receive 20 paid vacation days per year [1].",
            used_sources=[1],
            can_answer=True,
        )
        self._responses = list(responses) if responses is not None else []
        self.fail_with = fail_with
        self.calls: list[dict[str, object]] = []

    def queue_responses(self, *items: BaseModel | Exception) -> None:
        self._responses.extend(items)

    def generate(
        self,
        *,
        system: str,
        messages: list[Message],
        response_schema: type[BaseModel] | None = None,
        timeout_s: float = 30,
    ) -> LLMResult:
        self.calls.append(
            {
                "system": system,
                "messages": list(messages),
                "response_schema": response_schema,
                "timeout_s": timeout_s,
            }
        )
        if self._responses:
            nxt = self._responses.pop(0)
            if isinstance(nxt, Exception):
                raise nxt
            payload_obj = nxt
        elif self.fail_with is not None:
            raise LLMUnavailableError(self.fail_with)
        else:
            payload_obj = self.canned_payload

        content = payload_obj.model_dump_json()
        parsed = (
            response_schema.model_validate(payload_obj.model_dump())
            if response_schema is not None
            else None
        )
        return LLMResult(
            content=content,
            model="fake-llm",
            input_tokens=50,
            output_tokens=20,
            latency_ms=5.0,
            parsed=parsed,
        )


@pytest.fixture(scope="session")
def test_settings(tmp_path_factory: pytest.TempPathFactory) -> Settings:
    upload_dir = tmp_path_factory.mktemp("uploads")
    return Settings(
        app_env="test",
        langgraph_checkpointer="memory",
        debug=False,
        database_url=TEST_DATABASE_URL,
        jwt_secret="test-only-jwt-secret-minimum-32-bytes-long",
        jwt_algorithm="HS256",
        access_token_expire_minutes=30,
        upload_dir=str(upload_dir),
    )


@pytest.fixture(scope="session")
def test_engine() -> Generator[Engine, None, None]:
    engine = create_engine(TEST_DATABASE_URL, pool_pre_ping=True)
    with engine.begin() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield engine
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


@pytest.fixture(autouse=True)
def reset_rate_limiters() -> Generator[None, None, None]:
    reset_memory_checkpointer()
    limiters = (
        auth_rate_limiter,
        refresh_rate_limiter,
        ask_rate_limiter,
        upload_rate_limiter,
        triage_rate_limiter,
        run_rate_limiter,
    )
    for limiter in limiters:
        limiter.reset()
    yield
    reset_memory_checkpointer()
    for limiter in limiters:
        limiter.reset()


@pytest.fixture
def db_session(test_engine: Engine) -> Generator[Session, None, None]:
    connection = test_engine.connect()
    transaction = connection.begin()
    # create_savepoint lets service code call db.commit() without ending the outer test transaction.
    testing_session_local = sessionmaker(
        bind=connection,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
        join_transaction_mode="create_savepoint",
    )
    session = testing_session_local()
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


@pytest.fixture
def fake_embedder() -> FakeEmbedder:
    return FakeEmbedder()


@pytest.fixture
def fake_llm_client() -> FakeLLMClient:
    return FakeLLMClient()


@pytest.fixture
def client(
    db_session: Session,
    test_settings: Settings,
    fake_embedder: FakeEmbedder,
    fake_llm_client: FakeLLMClient,
) -> Generator[TestClient, None, None]:
    application = create_app(test_settings)

    def override_get_db() -> Generator[Session, None, None]:
        yield db_session

    def override_get_session_factory() -> Callable[[], Session]:
        # BackgroundTasks run in-process during TestClient requests and share the test connection.
        return sessionmaker(
            bind=db_session.connection(),
            autocommit=False,
            autoflush=False,
            expire_on_commit=False,
            join_transaction_mode="create_savepoint",
        )

    application.dependency_overrides[get_db] = override_get_db
    application.dependency_overrides[get_settings] = lambda: test_settings
    application.dependency_overrides[get_embedder] = lambda: fake_embedder
    application.dependency_overrides[get_llm_client] = lambda: fake_llm_client
    application.dependency_overrides[get_session_factory] = override_get_session_factory

    with TestClient(application) as test_client:
        yield test_client


def create_user(
    db_session: Session,
    *,
    email: str,
    full_name: str,
    role: UserRole = UserRole.USER,
    password: str = "Password123!",
    is_active: bool = True,
) -> User:
    user = User(
        email=email.strip().lower(),
        full_name=full_name,
        password_hash=hash_password(password),
        role=role.value,
        is_active=is_active,
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


@pytest.fixture
def standard_user(db_session: Session) -> User:
    return create_user(
        db_session,
        email="user@example.com",
        full_name="Standard User",
        role=UserRole.USER,
    )


@pytest.fixture
def second_user(db_session: Session) -> User:
    return create_user(
        db_session,
        email="second@example.com",
        full_name="Second User",
        role=UserRole.USER,
    )


@pytest.fixture
def reviewer_user(db_session: Session) -> User:
    return create_user(
        db_session,
        email="reviewer@example.com",
        full_name="Ops Reviewer",
        role=UserRole.REVIEWER,
    )


@pytest.fixture
def admin_user(db_session: Session) -> User:
    return create_user(
        db_session,
        email="admin@example.com",
        full_name="Platform Admin",
        role=UserRole.ADMIN,
    )


@pytest.fixture
def auth_headers_for(test_settings: Settings) -> Callable[[User], dict[str, str]]:
    def _build(user: User) -> dict[str, str]:
        token = create_access_token(subject=str(user.id), role=user.role, settings=test_settings)
        return {"Authorization": f"Bearer {token}"}

    return _build
