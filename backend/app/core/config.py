from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    PROJECT_NAME: str = "ICT BMC Café & F&B POS (CFMS-BMC)"
    VERSION: str = "1.0.0"
    API_V1_PREFIX: str = "/api/v1"

    DATABASE_URL: str = "postgresql+asyncpg://cfms:cfms_secret@localhost:5432/cfms_bmc"
    SYNC_DATABASE_URL: str = "postgresql+psycopg2://cfms:cfms_secret@localhost:5432/cfms_bmc"

    # Signs every sign-in. ops/setup.ps1 makes a random one; the server does not start with one that was published.
    JWT_SECRET_KEY: str = ""
    # true = development, tests and demos only: the published demo password and a weak JWT_SECRET_KEY are accepted.
    ALLOW_DEMO_LOGINS: bool = False
    # true = testing only: buttons that sign in without a password, on the computer that runs the system and nowhere else.
    QUICK_LOGIN: bool = False
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 120
    REFRESH_TOKEN_EXPIRE_DAYS: int = 14
    MAX_FAILED_LOGIN_ATTEMPTS: int = 5
    LOCKOUT_MINUTES: int = 15

    DEFAULT_ZONE: str = "Asia/Phnom_Penh"
    TRADING_CUTOFF: str = "04:00"
    STATION_ACK_SECONDS: int = 30
    PENDING_TENDER_MINUTES: int = 5
    DEFAULT_USD_TO_KHR: float = 4000.0
    CASHIER_DISCOUNT_CEILING_USD: float = 1.00

    MINIO_ENDPOINT: str = "localhost:9000"
    MINIO_PUBLIC_ENDPOINT: str = "localhost:9000"
    MINIO_ACCESS_KEY: str = "minioadmin"
    MINIO_SECRET_KEY: str = "minioadmin123"
    MINIO_BUCKET: str = "cfms-artifacts"
    MINIO_SECURE: bool = False
    LOCAL_STORAGE_DIR: str = "./storage_artifacts"
    BACKUP_DIR: str = "/backups"

    CORS_ORIGINS: str = "http://localhost:3000,http://localhost:8080,http://127.0.0.1:3000,http://127.0.0.1:8080"
    AUTO_SEED: bool = True

    # Shared secret of the payment provider's signed confirmations; empty means no provider is connected.
    PAYMENT_WEBHOOK_SECRET: str = ""
    # Lets staff press "Simulate provider confirmation" for demos and training. Never enable at a trading outlet.
    PAYMENT_TEST_MODE: bool = False

    # false = no Telegram, webhook, SMS or email leaves this system. Use it for restore drills and test copies (SEC-30).
    MESSAGING_ENABLED: bool = True
    # Encrypts the saved bot token, SMTP password and so on; empty = derived from JWT_SECRET_KEY.
    MESSAGING_SECRET_KEY: str = ""

    @model_validator(mode="after")
    def _needs_own_secret(self):
        published = ("cfms-bmc-enterprise-jwt-secret-key", "replace-with-")
        if not self.ALLOW_DEMO_LOGINS and (len(self.JWT_SECRET_KEY) < 32 or self.JWT_SECRET_KEY.startswith(published)):
            raise ValueError("JWT_SECRET_KEY must be your own random text of 32 characters or more. Run ops/setup.ps1, or set ALLOW_DEMO_LOGINS=true for development.")
        self.JWT_SECRET_KEY = self.JWT_SECRET_KEY or "development-only-key-never-used-by-a-real-system"
        return self

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
