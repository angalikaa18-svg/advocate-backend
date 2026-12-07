from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    DATABASE_URL: str
    SECRET_KEY: str
    ENCRYPTION_KEY: str = ""
    ENVIRONMENT: str = "development"
    DEBUG: bool = False
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 480
    CORS_ORIGINS: str = "http://localhost:5173"
    FRONTEND_URL: str = "http://localhost:5173"
    LOGIN_RATE_LIMIT: int = 5
    LOGIN_RATE_WINDOW_SECONDS: int = 60
    RATE_LIMIT_BACKEND: str = "memory"
    REDIS_URL: str = "redis://localhost:6379/0"
    FORWARDED_ALLOW_IPS: str = "127.0.0.1"
    ECOURTS_MIN_INTERVAL_MINUTES: int = 360
    ECOURTS_MAX_CALLS_PER_RUN: int = 20
    ECOURTS_MAX_CALLS_PER_DAY: int = 50
    GOOGLE_CLIENT_ID: str = ""
    GOOGLE_CLIENT_SECRET: str = ""
    GOOGLE_REDIRECT_URI: str = "http://localhost:5173/connections"
    INVITE_EXPIRE_DAYS: int = 7
    UPLOAD_DIR: str = "uploads"
    MAX_UPLOAD_MB: int = 15
    SEED_ADMIN_EMAIL: str = "admin@lexandmarx.in"
    SEED_ADMIN_PASSWORD: str = "ChangeMe@123"

    @property
    def cors_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]


settings = Settings()
