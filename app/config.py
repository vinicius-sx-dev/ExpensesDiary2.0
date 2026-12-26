import hashlib
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# SHA-256 of a value once present in .env.example. It can never protect a real server.
PUBLISHED_SECRET = "d81030ad6d408ad6097b02e90bf0b9791c626073065e7ebcf8462f0772bba01a"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=Path(__file__).resolve().parents[1] / ".env", extra="ignore", hide_input_in_errors=True)
    environment: Literal["development", "test", "production"] = "development"
    registration_enabled: bool | None = None
    metrics_token: str = Field(default="", pattern="^$|^[a-zA-Z0-9_-]{32,128}$")
    trace_sample_percent: int = Field(default=5,ge=0,le=100)
    rate_backend: Literal["sql","redis"] = "sql"
    redis_url: str = ""
    pool_size: int = Field(5, ge=1, le=100)
    pool_overflow: int = Field(5, ge=0, le=100)
    pool_timeout: int = Field(10, ge=1, le=60)
    pool_recycle: int = Field(1800, ge=30, le=86400)
    db_connect_timeout: int = Field(10, ge=1, le=60)
    db_read_timeout: int = Field(30, ge=1, le=120)
    db_write_timeout: int = Field(30, ge=1, le=120)
    admission_timeout: float = Field(1, gt=0, le=5)
    api_max_inflight: int = Field(default=8, ge=2, le=8)
    ai_global_hourly_limit: int = Field(default=100, ge=1, le=10000)
    advisor_price_feed_url: str = ""
    advisor_price_feed_token: str = ""
    expo_access_token: str = ""
    advisor_push_enabled: bool = False
    pluggy_mock_enabled: bool = False
    pluggy_client_id: str = ""
    pluggy_client_secret: str = ""
    # Comma-separated during a rotation. Copy it from the Pluggy Dashboard.
    pluggy_webhook_secret: str = ""
    pluggy_webhook_url: str = ""
    pluggy_sandbox: bool = True
    statement_encryption_key: str = ""
    statement_key_id: str = Field(default="v1",pattern="^[a-zA-Z0-9_-]{1,32}$")
    statement_previous_keys: list[str] = Field(default_factory=list,max_length=4)
    statement_identity_key: str = ""
    database_ssl_ca: str = ""
    statement_ocr_enabled: bool = False
    # Only when the OCR program is not in the usual folder.
    tesseract_path: str = ""
    import_global_hourly_limit: int = Field(default=300, ge=1, le=10000)
    database_url: str
    jwt_secret: str = Field(min_length=32)
    jwt_issuer: str = "expenses-diary"
    jwt_audience: str = "expenses-diary-mobile"
    allowed_hosts: list[str] = ["localhost", "127.0.0.1", "testserver"]
    cors_origins: list[str] = ["http://localhost:8081"]
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    # Receives one daily e-mail when the app fails in a new place. Empty disables it.
    error_alert_email: str = ""
    # Suspicious access, failed backups and stopped jobs. Uses error_alert_email when empty.
    security_alert_email: str = ""
    # Accounts from 12 to 17 years old. Needs both keys and the legal texts reviewed.
    minors_enabled: bool = False
    serpro_consumer_key: str = ""
    serpro_consumer_secret: str = ""
    # Where the bank sends the person back. A deep link of the app; web builds use HTTPS.
    pluggy_redirect_uri: str = Field(default="caderneta://banco", pattern=r"^$|^(caderneta|https)://[A-Za-z0-9./_-]{1,200}$")
    news_enabled: bool = True
    backup_dir: str = ""
    backup_key: str = ""
    backup_s3_endpoint: str = ""
    backup_s3_bucket: str = ""
    backup_s3_region: str = "auto"
    backup_s3_access_key: str = ""
    backup_s3_secret_key: str = ""
    # Gemini answers first. Groq is the optional reserve.
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"
    allow_windows_import_dev: bool = True

    @model_validator(mode="after")
    def production(self):
        if self.rate_backend == "redis":
            endpoint = urlsplit(self.redis_url)
            if endpoint.scheme not in ("redis","rediss") or not endpoint.hostname or endpoint.query:
                raise ValueError("Invalid Redis endpoint")
            if self.environment == "production" and (endpoint.scheme != "rediss" or not endpoint.password):
                raise ValueError("Redis production requires TLS and authentication")
        if self.advisor_price_feed_url:
            u = urlsplit(self.advisor_price_feed_url)
            if u.scheme != "https" or not u.hostname or u.username or u.password or u.fragment or u.query:
                raise ValueError("Price feed must be a fixed HTTPS endpoint")
        if self.statement_previous_keys and not (self.statement_identity_key and self.statement_encryption_key):
            raise ValueError("Rotation requires an explicit stable statement identity key")
        if self.pluggy_webhook_url:
            u = urlsplit(self.pluggy_webhook_url)
            if u.scheme != "https" or not u.hostname or u.username or u.password or u.query or u.fragment:
                raise ValueError("Pluggy webhook must be a fixed HTTPS endpoint")
        if self.backup_s3_endpoint:
            u = urlsplit(self.backup_s3_endpoint)
            if u.scheme != "https" or not u.hostname or u.username or u.password or u.query or u.path.strip("/"):
                raise ValueError("Backup storage must be a fixed HTTPS endpoint")
        if self.statement_encryption_key:
            from cryptography.fernet import Fernet
            try:
                Fernet(self.statement_encryption_key.encode())
                for previous in self.statement_previous_keys:
                    Fernet(previous.encode())
                if self.statement_identity_key:
                    Fernet(self.statement_identity_key.encode())
            except (ValueError, TypeError):
                raise ValueError("Invalid statement encryption key") from None
        if self.environment == "production" and not self.database_ssl_ca:
            raise ValueError("Production requires DATABASE_SSL_CA for verified MySQL TLS")
        if self.registration_enabled is None:
            self.registration_enabled = self.environment != "production"
        if self.environment == "production":
            if hashlib.sha256(self.jwt_secret.encode()).hexdigest() == PUBLISHED_SECRET:
                raise ValueError("This JWT secret was published in the repository history. Generate another one")
            if self.jwt_secret.upper().startswith(("REPLACE_", "CHANGE_", "TESTING-", "CI-")) or len(set(self.jwt_secret)) < 12:
                raise ValueError("Generate a random JWT secret for production")
            if not self.database_url.startswith("mysql+pymysql://"):
                raise ValueError("Production requires MySQL")
            if not all([self.smtp_host, self.smtp_from, self.smtp_user, self.smtp_password]):
                raise ValueError("Production requires SMTP configuration")
            if not self.allowed_hosts or any(
                not host or any(c in host for c in "*/:@ ")
                or host in {"localhost", "127.0.0.1", "testserver"}
                for host in self.allowed_hosts
            ) or any(
                urlsplit(origin).scheme != "https" or not urlsplit(origin).hostname
                or urlsplit(origin).username is not None or urlsplit(origin).password is not None
                or urlsplit(origin).path or urlsplit(origin).query or urlsplit(origin).fragment
                or "*" in origin
                for origin in self.cors_origins
            ):
                raise ValueError("Production requires explicit hosts and HTTPS origins")
        return self

settings = Settings()
