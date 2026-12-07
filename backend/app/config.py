from pydantic import AliasChoices, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="NEERIKKHA_", extra="ignore")

    database_url: SecretStr = SecretStr(
        "postgresql://neerikkha:local-development-only@127.0.0.1:5432/neerikkha"
    )
    redis_url: SecretStr = SecretStr("redis://127.0.0.1:6379/0")
    storage_url: str = "http://127.0.0.1:8333"
    storage_access_key: SecretStr = SecretStr("neerikkha")
    storage_secret_key: SecretStr = SecretStr("local-storage-only")
    storage_bucket: str = "neerikkha-documents"
    encryption_key_file: str = "/run/neerikkha-keys/documents.key"
    vector_url: str = "http://127.0.0.1:8001"
    ocr_engine: str = "gemini"
    enable_gcv: bool = Field(False, validation_alias=AliasChoices("ENABLE_GCV", "enable_gcv"))
    ocr_confidence_threshold: float = Field(0.8, ge=0, le=1)
    ocr_timeout: int = Field(1800, ge=1, le=3600)
    ocr_retries: int = Field(2, ge=0, le=3)
    ocr_cache_dir: str = ""
    gemini_api_key: SecretStr = Field(
        SecretStr(""),
        validation_alias=AliasChoices(
            "GEMINI_API_KEY", "gemini_api_key", "NEERIKKHA_GEMINI_API_KEY"
        ),
    )
    gemini_key_file: str = "/run/neerikkha-secrets/gemini-vision-key.txt"
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_timeout: int = Field(120, ge=10, le=600)
    gemini_passes: int = 2
    tesseract_fallback: bool = True
    rag_key_file: str = "/run/neerikkha-secrets/gemini-rag-key.txt"
    rag_model: str = "gemini-3.5-flash-lite"
    rag_supabase_url: str = "https://rjvubuqevuhftarfhpdp.supabase.co"
    rag_supabase_key_file: str = "/run/neerikkha-secrets/supabase-rag-key.txt"
    rag_collection: str = "titlewise-v1-94e590903ece"
    rag_min_similarity: float = Field(0.55, ge=0, le=1)
    admin_email: str = "oddbenchers@gmail.com"
    admin_password: SecretStr = SecretStr("")
    admin_password_file: str = ""
    cors_origins: list[str] = ["http://127.0.0.1:5174", "http://localhost:5174"]
