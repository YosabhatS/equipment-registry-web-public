import logging

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)

_DEV_SECRET = "dev-secret-key-change-in-production"
_DEV_DB_URL  = "postgresql+asyncpg://postgres:postgres@localhost:5432/equipment_db"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    database_url: str = _DEV_DB_URL
    secret_key: str = _DEV_SECRET
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 7
    allowed_origins: list[str] = []

    # Auth security
    secure_cookies: bool = False          # Set True behind HTTPS in production
    environment: str = "development"      # "production" to enforce secure defaults

    # Rate limits (override per-env; tests set these to high values via env vars)
    login_rate_limit: str = "5/minute"
    change_password_rate_limit: str = "10/hour"
    reset_password_rate_limit: str = "5/hour"
    import_rate_limit: str = "10/hour"
    import_preview_rate_limit: str = "20/hour"
    export_rate_limit: str = "30/hour"

    # DB / Proxy hardening
    statement_timeout_ms: int = 30000          # PostgreSQL statement_timeout — kill slow queries
    trusted_proxies: list[str] = []            # IPs of reverse proxies (nginx, CloudFlare); empty = trust no proxy
    allowed_hosts: list[str] = ["*"]           # Host header validation for TrustedHostMiddleware

    # Export safety
    export_max_rows: int = 50000               # Reject export if matching rows exceed this

    # Reset-DB security — destructive admin operation; defense-in-depth
    allow_reset_db: bool = True                                              # production: ตั้ง false หรือเปิดแบบ explicit
    reset_db_request_rate_limit: str = "3/hour"
    reset_db_execute_rate_limit: str = "2/hour"
    reset_db_token_ttl_seconds: int = 300                                    # token ใช้ได้นาน 5 นาที
    reset_db_cooldown_seconds: int = 10                                      # ต้องรอก่อน execute หลัง request
    reset_db_backup_dir: str = "/app/backups"                                # snapshot dir (bind-mounted)
    reset_db_required_phrase: str = "ลบฐานข้อมูลครุภัณฑ์ทั้งหมด"
    reset_db_bind_ip: bool = True                                            # execute ต้องมาจาก IP เดียวกับ request

    @model_validator(mode="after")
    def check_settings(self) -> "Settings":
        if self.secret_key == _DEV_SECRET:
            if self.environment == "production":
                raise ValueError(
                    "SECRET_KEY must be changed from the default value in production. "
                    "Set SECRET_KEY in your .env file."
                )
            logger.warning(
                "SECRET_KEY is set to the insecure dev default. "
                "Set SECRET_KEY in .env before deploying to production."
            )
        if self.database_url == _DEV_DB_URL and self.environment == "production":
            logger.warning(
                "DATABASE_URL appears to use default dev credentials in production. "
                "Set DATABASE_URL in your .env file."
            )
        if not self.allowed_origins and self.environment == "production":
            logger.warning(
                "CORS allowed_origins is empty in production. "
                "Set ALLOWED_ORIGINS in your .env file."
            )
        if self.allow_reset_db and self.environment == "production":
            logger.warning(
                "ALLOW_RESET_DB=true in production — the destructive reset-database "
                "endpoint is enabled. Strongly recommended to set ALLOW_RESET_DB=false "
                "and only flip on temporarily when a reset is required."
            )
        return self


settings = Settings()
