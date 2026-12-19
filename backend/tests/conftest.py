from collections.abc import Generator
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.database import build_engine, get_db
from app.core.storage import InMemoryStorageBackend
from app.main import create_app, get_storage
from app.seeds.synthetic_data import SYNTHETIC_DEMO_PASSWORD, seed_synthetic_data


@pytest.fixture()
def test_db_url(tmp_path: Path) -> str:
    db_file = tmp_path / "test_dischargeready.db"
    return f"sqlite:///{db_file.as_posix()}"


@pytest.fixture()
def migrated_session_factory(test_db_url: str, monkeypatch: pytest.MonkeyPatch) -> sessionmaker[Session]:
    monkeypatch.setenv("DATABASE_URL", test_db_url)
    alembic_ini = Path(__file__).resolve().parents[1] / "alembic.ini"
    alembic_cfg = Config(str(alembic_ini))
    alembic_cfg.set_main_option("sqlalchemy.url", test_db_url)
    command.upgrade(alembic_cfg, "head")

    engine = build_engine(test_db_url)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    with factory() as db:
        seed_synthetic_data(db)
    return factory


@pytest.fixture()
def memory_storage() -> InMemoryStorageBackend:
    return InMemoryStorageBackend()


@pytest.fixture()
def client(
    migrated_session_factory: sessionmaker[Session],
    memory_storage: InMemoryStorageBackend,
    test_db_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[TestClient, None, None]:
    # Keep automated API tests hermetic and never leak real .env AI credentials.
    monkeypatch.setenv("AI_PROVIDER", "mock")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    settings = Settings(
        database_url=test_db_url,
        s3_endpoint_url="http://localhost:9000",
        s3_public_endpoint_url="http://localhost:9000",
        s3_access_key="test",
        s3_secret_key="test",
        s3_bucket="test-bucket",
        s3_region="us-east-1",
        s3_url_expiry_seconds=300,
        cors_origins=("http://localhost:5173",),
        max_upload_bytes=1024 * 1024,
    )
    app = create_app(settings=settings)

    def _override_db() -> Generator[Session, None, None]:
        with migrated_session_factory() as db:
            yield db

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_storage] = lambda: memory_storage

    with TestClient(app) as test_client:
        yield test_client


def auth_headers(client: TestClient, email: str, password: str = SYNTHETIC_DEMO_PASSWORD) -> dict[str, str]:
    """Authenticate via /auth/login and return Bearer authorization headers."""
    resp = client.post("/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def auth_client(client: TestClient) -> TestClient:
    """TestClient pre-configured with a valid synthetic desk_executive bearer token."""
    client.headers.update(auth_headers(client, "riya.kapoor@synthetic-hospital.local"))
    return client
