"""Environment-driven configuration."""
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: str = "development"
    cors_origins: str = "*"
    temp_dir: Path = PROJECT_ROOT / "temp"
    image_ttl_minutes: int = Field(120, ge=1)

    max_upload_mb: int = Field(25, ge=1)
    max_image_dimension: int = Field(12000, ge=64)
    max_image_pixels: int = Field(60_000_000, ge=1024)
    min_image_dimension: int = Field(16, ge=1)

    preview_max_size: int = Field(1024, ge=128)
    preview_base_size: int = Field(2048, ge=128)
    max_concurrent_renders: int = Field(2, ge=1)

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]
