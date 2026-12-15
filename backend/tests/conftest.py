import os
from collections.abc import Callable, Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker

import app.models  # noqa: F401
from app.api.auth import auth_rate_limiter, refresh_rate_limiter
from app.core.config import Settings, get_settings
from app.core.security import create_access_token, hash_password
from app.db.base import Base
from app.db.session import get_db
from app.main import create_app
from app.models.user import User, UserRole

TEST_DATABASE_URL = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://postgres:postgres@localhost:5437/ai_ops_copilot_test",
)


@pytest.fixture(scope="session")
def test_settings() -> Settings:
    return Settings(
        app_env="test",
        langgraph_checkpointer="memory",
        debug=False,
        database_url=TEST_DATABASE_URL,
        jwt_secret="test-only-jwt-secret-minimum-32-bytes-long",
        jwt_algorithm="HS256",
        access_token_expire_minutes=30,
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
    for limiter in (auth_rate_limiter, refresh_rate_limiter):
        limiter.reset()
    yield
    for limiter in (auth_rate_limiter, refresh_rate_limiter):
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
def client(
    db_session: Session,
    test_settings: Settings,
) -> Generator[TestClient, None, None]:
    application = create_app(test_settings)

    def override_get_db() -> Generator[Session, None, None]:
        yield db_session

    application.dependency_overrides[get_db] = override_get_db
    application.dependency_overrides[get_settings] = lambda: test_settings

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
