from dataclasses import dataclass
import os

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Settings:
    """Application settings loaded from environment variables."""

    database_url: str
    s3_endpoint_url: str
    s3_public_endpoint_url: str
    s3_access_key: str
    s3_secret_key: str
    s3_bucket: str
    s3_region: str
    s3_url_expiry_seconds: int
    cors_origins: tuple[str, ...]
    max_upload_bytes: int


def get_settings() -> Settings:
    """Read configuration from environment variables with safe local defaults."""
    raw_origins = os.environ.get("CORS_ORIGINS", "http://localhost:5173")
    origins = tuple(origin.strip() for origin in raw_origins.split(",") if origin.strip())
    return Settings(
        database_url=os.environ.get(
            "DATABASE_URL",
            "postgresql+psycopg2://dischargeready:dischargeready_dev_only@localhost:5432/dischargeready",
        ),
        s3_endpoint_url=os.environ.get("S3_ENDPOINT_URL", "http://localhost:9000"),
        s3_public_endpoint_url=os.environ.get("S3_PUBLIC_ENDPOINT_URL", "http://localhost:9000"),
        s3_access_key=os.environ.get("S3_ACCESS_KEY", "minioadmin"),
        s3_secret_key=os.environ.get("S3_SECRET_KEY", "minioadmin_dev_only"),
        s3_bucket=os.environ.get("S3_BUCKET", "dischargeready-docs"),
        s3_region=os.environ.get("S3_REGION", "us-east-1"),
        s3_url_expiry_seconds=int(os.environ.get("S3_URL_EXPIRY_SECONDS", "300")),
        cors_origins=origins,
        max_upload_bytes=int(os.environ.get("MAX_UPLOAD_BYTES", str(20 * 1024 * 1024))),
    )
