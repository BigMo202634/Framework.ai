"""Application settings, read from environment variables (prefix FRAMEWORK_) or backend/.env."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="FRAMEWORK_", env_file=".env", extra="ignore")

    storage_dir: Path = Path("./storage")
    max_upload_mb: int = 2048
    ffprobe_path: str = "ffprobe"
    ffmpeg_path: str = "ffmpeg"
    # Speech-to-text model for the creative director: tiny, base, small (default), medium, large-v3.
    # Bigger catches more "um"s but is slower. Empty string turns transcription off.
    whisper_model: str = "small"
    # Make the small preview copy for the editor right after upload.
    make_proxies: bool = True
    cors_origins: list[str] = ["http://localhost:3000"]
    # Read from ANTHROPIC_API_KEY (environment or backend/.env). Optional.
    anthropic_api_key: str | None = Field(None, validation_alias="ANTHROPIC_API_KEY")

    # Reference videos (YouTube / Instagram links): longest video we'll fetch, and the
    # resolution we download at. Small is enough to measure cuts and pauses.
    reference_max_minutes: int = 15
    reference_max_height: int = 720

    # Containers we accept on import. Checked by extension first, then confirmed by ffprobe.
    allowed_extensions: set[str] = {".mp4", ".mov", ".m4v", ".mkv", ".webm", ".mxf"}

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()
