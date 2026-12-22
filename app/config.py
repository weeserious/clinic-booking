from functools import lru_cache
from zoneinfo import ZoneInfo

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="CLINIC_", env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./clinic.db"
    timezone: str = "Africa/Nairobi"
    slot_minutes: int = 30
    min_lead_minutes: int = 60
    version: str = "dev"
    secret_key: str = "dev-only-change-me"
    secure_cookies: bool = False

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)


@lru_cache
def get_settings() -> Settings:
    return Settings()
