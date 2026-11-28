from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Настройки сервиса. Берутся из переменных окружения и файла .env."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # ключи провайдеров: все необязательные, сервис стартует с любым набором
    openai_api_key: str = ""
    gemini_api_key: str = ""
    nvidia_api_key: str = ""
    groq_api_key: str = ""
    hf_token: str = ""

    models_file: Path = Path("models.toml")
    suites_dir: Path = Path("data/suites")
    runs_dir: Path = Path("runs")

    max_concurrency: int = Field(default=4, ge=1)          # потолок параллельных вызовов на провайдера
    request_timeout: float = Field(default=180.0, gt=0)    # секунд на один вызов модели
    max_retries: int = Field(default=3, ge=0)              # повторы SDK при 429 и 5xx, с паузой
    max_output_tokens: int = Field(default=8000, ge=1)     # с запасом на рассуждение
    live_calls: bool = True    # LIVE_CALLS=0: только записи; для общей арены на проекторе
    log_level: str = "INFO"

    def key_for(self, key_env: str) -> str:
        """Ключ по имени переменной из models.toml: OPENAI_API_KEY → openai_api_key."""
        return getattr(self, key_env.lower(), "") if key_env else ""
